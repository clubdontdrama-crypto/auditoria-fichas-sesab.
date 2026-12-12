"""Leitura da ficha por visão: Google Gemini ou Anthropic.

O modelo é instruído a devolver JSON estrito e a usar null quando não
conseguir ler. Esta camada descarta tipos inesperados em vez de completar
o campo com um palpite. A chave nunca entra na URL nem no log.
"""

from __future__ import annotations

import base64
import gc
import json
import logging
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import requests

from src.config import MODELO_GEMINI_FALLBACK, MODELO_VISAO_PADRAO, modelo_gemini_efetivo
from src.modelos import ficha_vazia
from src.pdf_imagens import EnvioDocumento, preparar_envio
from src.texto import parse_km, parse_minutos

logger = logging.getLogger("auditoria.visao")

URL_MESSAGES = "https://api.anthropic.com/v1/messages"
URL_GEMINI = "https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent"
# PDFs e fotos pesados no Gemini passam de 60s com folga. O piso pedido é 90s.
GEMINI_TIMEOUT = 120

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
  "endereco_origem": null,
  "endereco_destino": null,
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
- endereco_origem e endereco_destino são o endereço de rua como está escrito (logradouro, bairro, cidade). Se a ficha só trouxer o nome da unidade, repita esse nome. Não invente rua.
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

    def __init__(self, mensagem: str, status: int | None = None, *, fallback: bool = False) -> None:
        super().__init__(mensagem)
        self.status = status
        self.fallback = fallback


@dataclass(frozen=True)
class ProvedorLeitura:
    """Quem vai ler a ficha nesta sessão, sem a chave aparecer em log."""

    provedor: str
    nome: str
    modelo: str
    api_key: str
    mensagem: str
    erro: str


def _corpo_erro(corpo: str) -> str:
    return sanitizar_mensagem(corpo or "").lower()


def _sem_credito(texto: str) -> bool:
    return (
        "credit balance" in texto
        or "purchase credits" in texto
        or "plans & billing" in texto
        or ("credit" in texto and "low" in texto)
    )


def _chave_invalida(texto: str) -> bool:
    return any(
        trecho in texto
        for trecho in (
            "api key not valid",
            "invalid api key",
            "api_key_invalid",
            "invalid x-api-key",
            "unauthenticated",
            "permission_denied",
        )
    )


def interpretar_erro(provedor: str, status: int, corpo: str) -> tuple[str, bool]:
    """Mensagem em português e se vale tentar o PDF de novo como JPEG.

    O segundo valor só é verdadeiro para recusa de formato (400). Saldo,
    chave, cota e modelo não rasterizam a ficha.
    """

    texto = _corpo_erro(corpo)
    gemini = provedor == "gemini"
    nome = "Google Gemini" if gemini else "Anthropic"
    if not gemini and _sem_credito(texto):
        return "Conta da Anthropic sem créditos.", False
    if status == 401 or _chave_invalida(texto):
        return "Chave de API inválida.", False
    if status == 403:
        return f"A chave de API não tem permissão para ler a ficha no {nome}.", False
    if gemini and (status == 429 or "quota" in texto or "resource_exhausted" in texto or "rate limit" in texto):
        return "Limite gratuito temporário atingido, aguarde 1 minuto.", False
    if status in (429, 529):
        return f"Limite de pedidos da {nome} atingido ({status}). Aguarde um pouco e tente de novo.", False
    if status == 404:
        if gemini:
            return (
                "O modelo do Google Gemini não está disponível. "
                f"O substituto automático é {MODELO_GEMINI_FALLBACK}.",
                False,
            )
        return (
            "O modelo de visão configurado não existe ou foi aposentado (404). "
            f"Use um modelo Claude atual com visão, como {MODELO_VISAO_PADRAO}.",
            False,
        )
    if status == 400:
        return (
            f"A API {nome} recusou o arquivo ou o modelo (400). "
            "Verifique se o PDF ou a foto está íntegro.",
            True,
        )
    if status == 413:
        return "O arquivo é grande demais para a API. Envie um PDF menor ou uma foto da ficha.", False
    if status in (408, 504):
        return f"A {nome} demorou demais para responder. Tente de novo.", False
    if status >= 500:
        return f"A API {nome} está indisponível no momento. Tente de novo em alguns minutos.", False
    return (
        f"A API {nome} devolveu o erro {status}. Nada foi gravado. "
        "Tente de novo ou preencha a ficha à mão.",
        False,
    )


def resolver_provedor(config: dict[str, Any] | None, gemini_api_key: str, anthropic_api_key: str) -> ProvedorLeitura:
    """Gemini ganha no automático quando a chave dele existe, mesmo com a Anthropic ao lado."""

    dados = config or {}
    pedido = str(dados.get("provedor_visao") or "").strip().lower()
    chave_gemini = (gemini_api_key or "").strip()
    chave_anthropic = (anthropic_api_key or "").strip()
    if pedido and pedido not in ("gemini", "anthropic"):
        return ProvedorLeitura(
            "",
            "",
            "",
            "",
            "",
            "PROVEDOR_VISAO deve ser gemini ou anthropic.",
        )
    if pedido == "gemini":
        provedor = "gemini"
    elif pedido == "anthropic":
        provedor = "anthropic"
    elif chave_gemini:
        provedor = "gemini"
    elif chave_anthropic:
        provedor = "anthropic"
    else:
        return ProvedorLeitura(
            "",
            "",
            "",
            "",
            "Nenhuma chave de leitura automática está configurada (GEMINI_API_KEY ou ANTHROPIC_API_KEY). "
            "Use os exemplos ou preencha à mão.",
            "",
        )
    if provedor == "gemini":
        modelo = modelo_gemini_efetivo(str(dados.get("modelo_gemini") or ""))
        nome = "Google Gemini"
        chave = chave_gemini
        erro = "" if chave else "GEMINI_API_KEY não está configurada."
        mensagem = f"Leitura automática: Google Gemini ({modelo})."
    else:
        modelo = str(dados.get("modelo_visao") or MODELO_VISAO_PADRAO).strip() or MODELO_VISAO_PADRAO
        nome = "Anthropic"
        chave = chave_anthropic
        erro = "" if chave else "ANTHROPIC_API_KEY não está configurada."
        mensagem = f"Leitura automática: Anthropic ({modelo})."
    if erro:
        mensagem = erro
    return ProvedorLeitura(provedor, nome, modelo, chave, mensagem, erro)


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

    for chave in (
        "paciente",
        "unidade_origem",
        "unidade_destino",
        "endereco_origem",
        "endereco_destino",
        "viatura",
        "equipe",
    ):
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
        mensagem, fallback = interpretar_erro("anthropic", resposta.status_code, getattr(resposta, "text", "") or "")
        raise VisaoError(mensagem, status=resposta.status_code, fallback=fallback)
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


def montar_partes_gemini(envio: EnvioDocumento, prompt: str) -> list[dict[str, Any]]:
    """PDF nativo ou JPEG leve, no formato inline_data do Gemini."""

    partes: list[dict[str, Any]] = []
    if envio.modo == "pdf":
        if not envio.pdf:
            raise VisaoError("O PDF da ficha está vazio.")
        codificado = base64.standard_b64encode(envio.pdf)
        partes.append(
            {"inline_data": {"mime_type": "application/pdf", "data": codificado.decode("ascii")}}
        )
        del codificado
    else:
        if not envio.imagens:
            raise VisaoError("Nenhuma imagem da ficha para enviar.")
        for dados, media in envio.imagens:
            codificado = base64.standard_b64encode(dados)
            partes.append({"inline_data": {"mime_type": media, "data": codificado.decode("ascii")}})
            del codificado
    partes.append({"text": prompt})
    return partes


def _url_gemini(modelo: str) -> str:
    return URL_GEMINI.format(modelo=quote(modelo, safe=""))


def _texto_gemini(resposta: Any) -> str:
    try:
        payload = resposta.json()
    except ValueError as exc:
        raise VisaoError("O Google Gemini não devolveu JSON.") from exc
    candidatos = payload.get("candidates") if isinstance(payload, dict) else None
    if not isinstance(candidatos, list) or not candidatos or not isinstance(candidatos[0], dict):
        raise VisaoError("O Google Gemini não devolveu a leitura da ficha.")
    conteudo = candidatos[0].get("content")
    partes = conteudo.get("parts") if isinstance(conteudo, dict) else None
    if not isinstance(partes, list):
        raise VisaoError("O Google Gemini não devolveu texto.")
    textos = [parte.get("text", "") for parte in partes if isinstance(parte, dict) and parte.get("text")]
    if not textos:
        raise VisaoError("O Google Gemini não devolveu texto.")
    return "\n".join(textos)


def _post_gemini(partes: list[dict[str, Any]], modelo: str, api_key: str, session: Any | None) -> str:
    if not api_key:
        raise VisaoError("A variável GEMINI_API_KEY não está configurada.")
    url = _url_gemini(modelo)
    if api_key in url or "key=" in url:
        raise VisaoError("A chave do Gemini não pode ir na URL.")
    sessao = session or requests
    try:
        resposta = sessao.post(
            url,
            headers={
                "x-goog-api-key": api_key,
                "content-type": "application/json",
            },
            json={
                "contents": [{"role": "user", "parts": partes}],
                "generationConfig": {
                    "temperature": 0,
                    "responseMimeType": "application/json",
                },
            },
            timeout=GEMINI_TIMEOUT,
        )
    except requests.Timeout as exc:
        raise VisaoError(
            "A leitura excedeu o tempo limite do Google Gemini. Tente de novo ou envie uma ficha menor.",
            status=408,
        ) from exc
    except requests.ConnectionError as exc:
        raise VisaoError(
            "Não foi possível conectar ao Google Gemini. Verifique a rede e tente de novo."
        ) from exc
    except requests.RequestException as exc:
        raise VisaoError("Erro de rede ao contactar o Google Gemini. Tente de novo.") from exc
    if resposta.status_code >= 400:
        logger.info("gemini status=%s modelo=%s", resposta.status_code, modelo)
        mensagem, fallback = interpretar_erro("gemini", resposta.status_code, getattr(resposta, "text", "") or "")
        raise VisaoError(mensagem, status=resposta.status_code, fallback=fallback)
    logger.info("gemini status=%s modelo=%s", resposta.status_code, modelo)
    return _texto_gemini(resposta)


def _chamar_gemini(
    partes: list[dict[str, Any]],
    modelo: str,
    api_key: str,
    session: Any | None,
) -> str:
    efetivo = modelo_gemini_efetivo(modelo)
    try:
        try:
            return _post_gemini(partes, efetivo, api_key, session)
        except VisaoError as exc:
            if exc.status == 404 and efetivo != MODELO_GEMINI_FALLBACK:
                logger.info("gemini 404 modelo=%s; tentando %s", efetivo, MODELO_GEMINI_FALLBACK)
                return _post_gemini(partes, MODELO_GEMINI_FALLBACK, api_key, session)
            raise
    finally:
        partes.clear()
        gc.collect()


def _disparar_leitura(
    envio: EnvioDocumento,
    prompt: str,
    provedor: str,
    modelo: str,
    api_key: str,
    max_tokens: int,
    session: Any | None,
) -> str:
    if provedor == "gemini":
        return _chamar_gemini(montar_partes_gemini(envio, prompt), modelo, api_key, session)
    return _chamar_modelo(montar_conteudo(envio, prompt), modelo, api_key, max_tokens, session)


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
    provedor: str = "anthropic",
) -> dict[str, Any]:
    """Lê a ficha ou a referência. PDF vai nativo; foto já vem redimensionada.

    Se a API recusar o formato do PDF (400), tenta uma vez o JPEG leve.
    Cota, chave, saldo e tempo esgotado não rasterizam. No Gemini, 404 troca
    o modelo por gemini-3.5-flash-lite uma vez.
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
        texto = _disparar_leitura(envio, prompt, provedor, modelo, api_key, max_tokens, session)
    except VisaoError as exc:
        if envio.modo != "pdf" or not exc.fallback:
            raise
        envio = preparar_envio(
            dados,
            nome,
            max_paginas,
            lado_max_imagem=lado_max_imagem,
            forcar_imagem=True,
        )
        texto = _disparar_leitura(envio, prompt, provedor, modelo, api_key, max_tokens, session)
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
