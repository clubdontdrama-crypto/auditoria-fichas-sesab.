"""Leitura da ficha pela API Messages da Anthropic, com visão.

O modelo é instruído a devolver JSON estrito e a usar null quando não
conseguir ler. Esta camada descarta tipos inesperados em vez de completar
o campo com um palpite.
"""

from __future__ import annotations

import base64
import gc
import json
import logging
import re
from typing import Any

import requests

from src.config import MODELO_VISAO_PADRAO
from src.modelos import ficha_vazia
from src.pdf_imagens import EnvioDocumento, preparar_envio
from src.texto import parse_km, parse_minutos

logger = logging.getLogger("auditoria.visao")

URL_MESSAGES = "https://api.anthropic.com/v1/messages"

PROMPT_FICHA = """Você lê fichas de remoção / BDV de ambulância da SESAB (Bahia), Brasil.
Extraia somente o que estiver visível no PDF ou na imagem. NUNCA invente nome, idade, unidade, data, horário, KM, carimbo ou justificativa.
Quando o campo estiver ausente, rasurado ou ilegível, use null e inclua o caminho do campo em "campos_incertos".
Responda APENAS com um objeto JSON, sem markdown e sem texto fora do JSON.

Formato obrigatório:
{
  "paciente": null,
  "idade": null,
  "unidade_origem": null,
  "unidade_destino": null,
  "datas": [],
  "viatura": null,
  "equipe": null,
  "carimbo_medico_origem": {"legivel": null, "outro_profissional": null},
  "carimbo_medico_destino": {"legivel": null, "outro_profissional": null},
  "email_autorizacao_sesab": null,
  "bdv": {
    "saida_base": {"horario": null, "km": null},
    "chegada_origem": {"horario": null, "km": null},
    "saida_origem": {"horario": null, "km": null},
    "chegada_destino": {"horario": null, "km": null},
    "saida_destino": {"horario": null, "km": null},
    "chegada_base": {"horario": null, "km": null}
  },
  "justificativas": {
    "base_origem": {"rota_km": null, "tempo_intercorrencia": null, "km_rota_justificada": null, "minutos_rota_justificada": null},
    "origem_destino": {"rota_km": null, "tempo_intercorrencia": null, "km_rota_justificada": null, "minutos_rota_justificada": null},
    "destino_base": {"rota_km": null, "tempo_intercorrencia": null, "km_rota_justificada": null, "minutos_rota_justificada": null},
    "permanencia_origem": null,
    "permanencia_destino": null
  },
  "rasuras_sinalizadas": null,
  "campos_incertos": []
}

Regras:
- idade é texto, exatamente como escrita (não converta "67 anos" para 67 se a ficha trouxer as duas palavras).
- datas: liste cada data como está escrita na ficha, mesmo incompleta. Não complete o ano.
- horários do BDV: use "dd/mm/aaaa HH:MM" somente se cada dígito estiver legível. Se o ano tiver dois dígitos, NÃO expanda para quatro; deixe o horário null, coloque o texto cru em datas e cite o campo em campos_incertos.
- km é número, sem unidade. Se ilegível, null.
- carimbo legivel e outro_profissional são true, false ou null. true em outro_profissional significa carimbo de enfermeiro ou outro profissional no campo do médico.
- email_autorizacao_sesab é true somente se houver e-mail da SESAB autorizando, visível ou indicado como anexo.
- justificativa vazia e legível como "não há texto" deve ser null, e NÃO entra em campos_incertos.
- Leia apenas o que está na página. Não complete dados com conhecimento externo.
"""

PROMPT_REFERENCIA = """Extraia da ficha de referência da SESAB apenas estes campos, sem inventar.
Responda só com JSON:
{"paciente": null, "idade": null, "unidade_origem": null, "unidade_destino": null, "campos_incertos": []}
Use null quando ilegível ou ausente. Idade é texto, como escrita. Não complete dados.
"""


class VisaoError(RuntimeError):
    """Falha ao falar com a API ou ao interpretar a resposta, sem dados clínicos."""

    def __init__(self, mensagem: str, status: int | None = None) -> None:
        super().__init__(mensagem)
        self.status = status


def mensagem_falha_api(status: int) -> str:
    """Texto em português para o TARM. Não inclui o corpo cru da API."""

    if status in (401, 403):
        return (
            f"A chave da API Anthropic foi recusada ({status}). "
            "Confira se ANTHROPIC_API_KEY é válida e está autorizada."
        )
    if status == 400:
        return (
            "A API Anthropic recusou o arquivo ou o modelo (400). "
            "Verifique se o PDF ou a foto está íntegro e se o modelo de visão aceita PDF e imagem."
        )
    if status == 404:
        return (
            "O modelo de visão configurado não existe ou foi aposentado (404). "
            f"Use um modelo Claude atual com visão, como {MODELO_VISAO_PADRAO}."
        )
    if status == 413:
        return (
            "O arquivo é grande demais para a API (413). "
            "Envie um PDF menor ou uma foto da ficha."
        )
    if status in (429, 529):
        return (
            f"A API Anthropic atingiu o limite de pedidos ({status}). Aguarde um pouco e tente de novo."
        )
    if status in (408, 504):
        return "A API Anthropic demorou demais para responder. Tente de novo."
    if status >= 500:
        return "A API Anthropic está indisponível no momento. Tente de novo em alguns minutos."
    return (
        f"A API Anthropic devolveu o erro {status}. Nada foi gravado. "
        "Tente de novo ou preencha a ficha à mão."
    )


def sanitizar_mensagem(texto: str) -> str:
    """Remove chaves que porventura apareçam numa mensagem de erro."""

    limpo = re.sub(r"sk-ant-[A-Za-z0-9\-_]+", "***", texto or "")
    limpo = re.sub(r"AIza[0-9A-Za-z\-_]{10,}", "***", limpo)
    limpo = re.sub(
        r"(?i)(api[_-]?key|x-api-key|token)(['\"]?\s*[:=]\s*['\"]?)[^'\"&\s]+",
        r"\1\2***",
        limpo,
    )
    return limpo[:500]


def extrair_json(texto: str) -> Any:
    """Aceita JSON puro ou cercado por ```json."""

    bruto = (texto or "").strip()
    if bruto.startswith("```"):
        bruto = re.sub(r"^```(?:json)?\s*", "", bruto)
        bruto = re.sub(r"\s*```$", "", bruto)
    try:
        return json.loads(bruto)
    except json.JSONDecodeError:
        inicio = bruto.find("{")
        fim = bruto.rfind("}")
        if inicio >= 0 and fim > inicio:
            return json.loads(bruto[inicio : fim + 1])
        raise


def _lembrar(incertos: list[str], campo: str) -> None:
    if campo not in incertos:
        incertos.append(campo)


def _texto_ou_incerto(valor: Any, campo: str, incertos: list[str], *, idade: bool = False) -> str | None:
    if valor is None:
        return None
    if isinstance(valor, str):
        texto = valor.strip()
        return texto or None
    if idade and isinstance(valor, (int, float)) and not isinstance(valor, bool):
        if isinstance(valor, float) and valor.is_integer():
            return str(int(valor))
        if isinstance(valor, int):
            return str(valor)
        return str(valor)
    _lembrar(incertos, campo)
    return None


def normalizar_ficha(bruto: Any) -> dict[str, Any]:
    """Encaixa a resposta do modelo no esquema. Valor de tipo errado vira null."""

    ficha = ficha_vazia()
    incertos: list[str] = []
    if not isinstance(bruto, dict):
        ficha["campos_incertos"] = ["resposta_modelo"]
        return ficha

    for chave in ("paciente", "unidade_origem", "unidade_destino", "viatura", "equipe"):
        if chave not in bruto:
            _lembrar(incertos, chave)
            continue
        ficha[chave] = _texto_ou_incerto(bruto.get(chave), chave, incertos)
    if "idade" not in bruto:
        _lembrar(incertos, "idade")
    else:
        ficha["idade"] = _texto_ou_incerto(bruto.get("idade"), "idade", incertos, idade=True)

    if "datas" not in bruto:
        _lembrar(incertos, "datas")
    elif isinstance(bruto.get("datas"), list):
        datas = []
        for item in bruto["datas"]:
            if isinstance(item, str) and item.strip():
                datas.append(item.strip())
            elif item is not None:
                _lembrar(incertos, "datas")
        ficha["datas"] = datas
    elif bruto.get("datas") is None:
        ficha["datas"] = []
    else:
        _lembrar(incertos, "datas")

    for chave in ("email_autorizacao_sesab", "rasuras_sinalizadas"):
        if chave not in bruto:
            _lembrar(incertos, chave)
            continue
        valor = bruto.get(chave)
        if isinstance(valor, bool) or valor is None:
            ficha[chave] = valor
        else:
            _lembrar(incertos, chave)

    for nome in ("carimbo_medico_origem", "carimbo_medico_destino"):
        bloco = bruto.get(nome)
        if nome not in bruto or not isinstance(bloco, dict):
            _lembrar(incertos, nome)
            continue
        for sub in ("legivel", "outro_profissional"):
            if sub not in bloco:
                _lembrar(incertos, f"{nome}.{sub}")
                continue
            valor = bloco.get(sub)
            if isinstance(valor, bool) or valor is None:
                ficha[nome][sub] = valor
            else:
                _lembrar(incertos, f"{nome}.{sub}")

    bdv = bruto.get("bdv")
    if "bdv" not in bruto or not isinstance(bdv, dict):
        _lembrar(incertos, "bdv")
    else:
        for ponto in ficha["bdv"]:
            origem = bdv.get(ponto)
            if not isinstance(origem, dict):
                _lembrar(incertos, f"bdv.{ponto}")
                continue
            if "horario" not in origem:
                _lembrar(incertos, f"bdv.{ponto}.horario")
            else:
                ficha["bdv"][ponto]["horario"] = _texto_ou_incerto(
                    origem.get("horario"), f"bdv.{ponto}.horario", incertos
                )
            if "km" not in origem:
                _lembrar(incertos, f"bdv.{ponto}.km")
            else:
                try:
                    ficha["bdv"][ponto]["km"] = parse_km(origem.get("km"))
                except ValueError:
                    _lembrar(incertos, f"bdv.{ponto}.km")

    justificativas = bruto.get("justificativas")
    if "justificativas" not in bruto or not isinstance(justificativas, dict):
        _lembrar(incertos, "justificativas")
    else:
        for trecho in ("base_origem", "origem_destino", "destino_base"):
            bloco = justificativas.get(trecho)
            if not isinstance(bloco, dict):
                _lembrar(incertos, f"justificativas.{trecho}")
                continue
            destino = ficha["justificativas"][trecho]
            for texto_chave in ("rota_km", "tempo_intercorrencia"):
                if texto_chave not in bloco:
                    _lembrar(incertos, f"justificativas.{trecho}.{texto_chave}")
                else:
                    destino[texto_chave] = _texto_ou_incerto(
                        bloco.get(texto_chave),
                        f"justificativas.{trecho}.{texto_chave}",
                        incertos,
                    )
            for numero_chave, parser in (
                ("km_rota_justificada", parse_km),
                ("minutos_rota_justificada", parse_minutos),
            ):
                if numero_chave not in bloco:
                    _lembrar(incertos, f"justificativas.{trecho}.{numero_chave}")
                    continue
                try:
                    destino[numero_chave] = parser(bloco.get(numero_chave))
                except ValueError:
                    _lembrar(incertos, f"justificativas.{trecho}.{numero_chave}")
        for campo in ("permanencia_origem", "permanencia_destino"):
            if campo not in justificativas:
                _lembrar(incertos, f"justificativas.{campo}")
            else:
                ficha["justificativas"][campo] = _texto_ou_incerto(
                    justificativas.get(campo), f"justificativas.{campo}", incertos
                )

    informados = bruto.get("campos_incertos")
    if isinstance(informados, list):
        for item in informados:
            if isinstance(item, str) and item.strip():
                _lembrar(incertos, item.strip())
    elif informados not in (None, []):
        _lembrar(incertos, "campos_incertos")
    elif "campos_incertos" not in bruto:
        _lembrar(incertos, "campos_incertos")

    ficha["campos_incertos"] = incertos
    return ficha


def normalizar_referencia(bruto: Any) -> dict[str, Any]:
    """Guarda só os quatro campos da R4. O restante da resposta é descartado."""

    incertos: list[str] = []
    saida: dict[str, Any] = {
        "paciente": None,
        "idade": None,
        "unidade_origem": None,
        "unidade_destino": None,
        "campos_incertos": [],
    }
    if not isinstance(bruto, dict):
        saida["campos_incertos"] = ["resposta_modelo"]
        return saida
    for chave in ("paciente", "unidade_origem", "unidade_destino"):
        if chave not in bruto:
            _lembrar(incertos, chave)
            continue
        saida[chave] = _texto_ou_incerto(bruto.get(chave), chave, incertos)
    if "idade" not in bruto:
        _lembrar(incertos, "idade")
    else:
        saida["idade"] = _texto_ou_incerto(bruto.get("idade"), "idade", incertos, idade=True)
    informados = bruto.get("campos_incertos")
    if isinstance(informados, list):
        for item in informados:
            if isinstance(item, str) and item.strip():
                _lembrar(incertos, item.strip())
    saida["campos_incertos"] = incertos
    return saida


def _chamar_modelo(
    conteudo: list[dict[str, Any]],
    modelo: str,
    api_key: str,
    max_tokens: int,
    session: Any | None = None,
) -> str:
    if not api_key:
        raise VisaoError("A variável ANTHROPIC_API_KEY não está configurada.")
    sessao = session or requests
    try:
        resposta = sessao.post(
            URL_MESSAGES,
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": modelo,
                "max_tokens": max_tokens,
                "messages": [{"role": "user", "content": conteudo}],
            },
            timeout=120,
        )
    except requests.Timeout as exc:
        raise VisaoError(
            "A leitura excedeu o tempo limite da API. Tente de novo ou envie uma ficha menor.",
            status=408,
        ) from exc
    except requests.ConnectionError as exc:
        raise VisaoError(
            "Não foi possível conectar à API Anthropic. Verifique a rede e tente de novo."
        ) from exc
    except requests.RequestException as exc:
        raise VisaoError("Erro de rede ao contactar a API Anthropic. Tente de novo.") from exc
    finally:
        conteudo.clear()
        gc.collect()
    if resposta.status_code >= 400:
        logger.info("anthropic status=%s", resposta.status_code)
        raise VisaoError(mensagem_falha_api(resposta.status_code), status=resposta.status_code)
    logger.info("anthropic status=%s", resposta.status_code)
    try:
        payload = resposta.json()
    except ValueError as exc:
        raise VisaoError("A API de visão não devolveu JSON.") from exc
    blocos = payload.get("content") if isinstance(payload, dict) else None
    if not isinstance(blocos, list):
        raise VisaoError("Resposta da API de visão sem conteúdo de texto.")
    textos = [bloco.get("text", "") for bloco in blocos if isinstance(bloco, dict) and bloco.get("type") == "text"]
    if not textos:
        raise VisaoError("A API de visão não devolveu texto.")
    return "\n".join(textos)


def _conteudo_imagens(imagens: list[tuple[bytes, str]], texto_pdf: str, prompt: str) -> list[dict[str, Any]]:
    conteudo: list[dict[str, Any]] = []
    for dados, media in imagens:
        conteudo.append(
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": media,
                    "data": base64.b64encode(dados).decode("ascii"),
                },
            }
        )
    aviso = prompt
    if texto_pdf.strip():
        recorte = texto_pdf.strip()[:15000]
        aviso += (
            "\n\nTexto extraído localmente do PDF (pode estar incompleto; não invente a partir dele):\n"
            + recorte
        )
    conteudo.append({"type": "text", "text": aviso})
    return conteudo


def montar_conteudo(envio: EnvioDocumento, prompt: str) -> list[dict[str, Any]]:
    """PDF nativo vira bloco document. Foto ou fallback vira JPEG em base64."""

    conteudo: list[dict[str, Any]] = []
    if envio.modo == "pdf":
        if not envio.pdf:
            raise VisaoError("O PDF da ficha está vazio.")
        codificado = base64.standard_b64encode(envio.pdf)
        conteudo.append(
            {
                "type": "document",
                "source": {
                    "type": "base64",
                    "media_type": "application/pdf",
                    "data": codificado.decode("ascii"),
                },
            }
        )
        del codificado
    else:
        if not envio.imagens:
            raise VisaoError("Nenhuma imagem da ficha para enviar.")
        for dados, media in envio.imagens:
            codificado = base64.standard_b64encode(dados)
            conteudo.append(
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": media,
                        "data": codificado.decode("ascii"),
                    },
                }
            )
            del codificado
    conteudo.append({"type": "text", "text": prompt})
    return conteudo


def ler_arquivo_por_visao(
    dados: bytes,
    nome: str,
    modelo: str,
    api_key: str,
    max_tokens: int,
    *,
    max_paginas: int = 4,
    lado_max_imagem: int = 1568,
    session: Any | None = None,
    referencia: bool = False,
) -> dict[str, Any]:
    """Lê a ficha ou a referência. PDF vai nativo; foto já vem redimensionada.

    Se a API recusar o PDF (400), tenta uma vez o fallback em JPEG de baixa
    resolução. Outros erros (chave, limite, rede, tempo) não rasterizam.
    """

    prompt = PROMPT_REFERENCIA if referencia else PROMPT_FICHA
    normalizar = normalizar_referencia if referencia else normalizar_ficha
    envio = preparar_envio(
        dados,
        nome,
        max_paginas,
        lado_max_imagem=lado_max_imagem,
    )
    try:
        texto = _chamar_modelo(montar_conteudo(envio, prompt), modelo, api_key, max_tokens, session)
    except VisaoError as exc:
        if envio.modo != "pdf" or exc.status != 400:
            raise
        envio = preparar_envio(
            dados,
            nome,
            max_paginas,
            lado_max_imagem=lado_max_imagem,
            forcar_imagem=True,
        )
        texto = _chamar_modelo(montar_conteudo(envio, prompt), modelo, api_key, max_tokens, session)
    finally:
        envio.imagens.clear()
        envio.pdf = None
        gc.collect()
    try:
        return normalizar(extrair_json(texto))
    except (json.JSONDecodeError, ValueError) as exc:
        raise VisaoError("A resposta do modelo não era um JSON utilizável. Nada foi inventado.") from exc


def ler_ficha_por_visao(
    imagens: list[tuple[bytes, str]],
    texto_pdf: str,
    modelo: str,
    api_key: str,
    max_tokens: int,
    session: Any | None = None,
) -> dict[str, Any]:
    """Envia as imagens da ficha e devolve o JSON normalizado."""

    if not imagens:
        raise VisaoError("Nenhuma imagem da ficha para enviar.")
    texto = _chamar_modelo(
        _conteudo_imagens(imagens, texto_pdf, PROMPT_FICHA),
        modelo,
        api_key,
        max_tokens,
        session,
    )
    try:
        return normalizar_ficha(extrair_json(texto))
    except (json.JSONDecodeError, ValueError) as exc:
        raise VisaoError("A resposta do modelo não era um JSON utilizável. Nada foi inventado.") from exc


def ler_referencia_por_visao(
    imagens: list[tuple[bytes, str]],
    texto_pdf: str,
    modelo: str,
    api_key: str,
    max_tokens: int,
    session: Any | None = None,
) -> dict[str, Any]:
    """Lê só os quatro campos da referência SESAB."""

    if not imagens:
        raise VisaoError("Nenhuma imagem da referência para enviar.")
    texto = _chamar_modelo(
        _conteudo_imagens(imagens, texto_pdf, PROMPT_REFERENCIA),
        modelo,
        api_key,
        max_tokens,
        session,
    )
    try:
        return normalizar_referencia(extrair_json(texto))
    except (json.JSONDecodeError, ValueError) as exc:
        raise VisaoError("A resposta do modelo para a referência não era um JSON utilizável.") from exc
