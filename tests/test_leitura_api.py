"""Envio nativo de PDF, foto grande e erros da API, sem rede."""

from __future__ import annotations

import base64
import copy
import io

import requests
from fpdf import FPDF
from PIL import Image

from src.config import MODELO_VISAO_PADRAO, carregar_config
from src.pdf_imagens import LADO_MAX_IMAGEM, preparar_envio
from src.visao import VisaoError, ler_arquivo_por_visao


def _pdf() -> bytes:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=16)
    pdf.cell(text="Ficha de remocao")
    return bytes(pdf.output())


def _resposta_ok(ficha: dict) -> "_Resposta":
    import json

    return _Resposta(200, {"content": [{"type": "text", "text": json.dumps(ficha)}]})


class _Resposta:
    def __init__(self, status, payload=None, texto=""):
        self.status_code = status
        self._payload = payload or {}
        self.text = texto

    def json(self):
        if self.status_code >= 400:
            raise ValueError("sem json")
        return self._payload


class _Sessao:
    def __init__(self, respostas):
        if not isinstance(respostas, list):
            respostas = [respostas]
        self.respostas = list(respostas)
        self.chamadas = []

    def post(self, url, headers=None, json=None, timeout=None):
        # O cliente apaga o base64 depois do post. A cópia guarda o que foi enviado.
        self.chamadas.append(copy.deepcopy(json))
        if not self.respostas:
            raise AssertionError("post a mais")
        return self.respostas.pop(0)


class _SessaoTimeout:
    def post(self, url, headers=None, json=None, timeout=None):
        raise requests.Timeout("demorou")


def _bloco(chamada):
    return chamada["messages"][0]["content"][0]


def test_pdf_vai_nativo_sem_rasterizar(monkeypatch):
    def boom(*_args, **_kwargs):
        raise AssertionError("PDF nativo não deveria rasterizar")

    monkeypatch.setattr("src.pdf_imagens.pdf_para_jpegs", boom)
    dados = _pdf()
    sessao = _Sessao(_resposta_ok({"paciente": "Ana"}))
    ficha = ler_arquivo_por_visao(
        dados,
        "ficha.pdf",
        MODELO_VISAO_PADRAO,
        "sk-ant-teste",
        200,
        session=sessao,
    )
    assert ficha["paciente"] == "Ana"
    assert sessao.chamadas[0]["model"] == MODELO_VISAO_PADRAO
    bloco = _bloco(sessao.chamadas[0])
    assert bloco["type"] == "document"
    assert bloco["source"]["type"] == "base64"
    assert bloco["source"]["media_type"] == "application/pdf"
    assert base64.standard_b64decode(bloco["source"]["data"]) == dados
    tipos = [item["type"] for item in sessao.chamadas[0]["messages"][0]["content"]]
    assert "image" not in tipos


def test_pdf_grande_rasteriza_jpeg_baixo(monkeypatch):
    monkeypatch.setattr("src.pdf_imagens.PDF_NATIVO_MAX_BYTES", 1)
    sessao = _Sessao(_resposta_ok({"paciente": "Caio"}))
    ficha = ler_arquivo_por_visao(
        _pdf(),
        "ficha.pdf",
        MODELO_VISAO_PADRAO,
        "sk-ant-teste",
        100,
        max_paginas=1,
        session=sessao,
    )
    assert ficha["paciente"] == "Caio"
    bloco = _bloco(sessao.chamadas[0])
    assert bloco["type"] == "image"
    assert bloco["source"]["media_type"] == "image/jpeg"
    jpeg = base64.standard_b64decode(bloco["source"]["data"])
    with Image.open(io.BytesIO(jpeg)) as imagem:
        assert max(imagem.size) <= 1500


def test_pdf_recusado_400_tenta_jpeg_uma_vez():
    sessao = _Sessao([_Resposta(400, texto="pdf invalido"), _resposta_ok({"paciente": "Bia"})])
    ficha = ler_arquivo_por_visao(
        _pdf(),
        "ficha.PDF",
        MODELO_VISAO_PADRAO,
        "sk-ant-teste",
        200,
        max_paginas=1,
        session=sessao,
    )
    assert ficha["paciente"] == "Bia"
    assert len(sessao.chamadas) == 2
    assert _bloco(sessao.chamadas[0])["type"] == "document"
    segundo = _bloco(sessao.chamadas[1])
    assert segundo["type"] == "image"
    assert segundo["source"]["media_type"] == "image/jpeg"


def test_erro_401_429_e_timeout_nao_rasterizam(monkeypatch):
    def boom(*_args, **_kwargs):
        raise AssertionError("este erro não deveria rasterizar o PDF")

    monkeypatch.setattr("src.pdf_imagens.pdf_para_jpegs", boom)
    sessao_401 = _Sessao(_Resposta(401, texto="invalid x-api-key sk-ant-segredo"))
    try:
        ler_arquivo_por_visao(_pdf(), "ficha.pdf", MODELO_VISAO_PADRAO, "sk-ant-segredo", 50, session=sessao_401)
        raise AssertionError("401 deveria falhar")
    except VisaoError as exc:
        assert exc.status == 401
        assert exc.fallback is False
        texto = str(exc)
        assert texto == "Chave de API inválida."
        assert "sk-ant-segredo" not in texto

    sessao_429 = _Sessao(_Resposta(429, texto="rate limit"))
    try:
        ler_arquivo_por_visao(_pdf(), "ficha.pdf", MODELO_VISAO_PADRAO, "sk-ant-teste", 50, session=sessao_429)
        raise AssertionError("429 deveria falhar")
    except VisaoError as exc:
        assert exc.status == 429
        assert "429" in str(exc)
        assert "limite" in str(exc).lower()

    try:
        ler_arquivo_por_visao(_pdf(), "ficha.pdf", MODELO_VISAO_PADRAO, "sk-ant-teste", 50, session=_SessaoTimeout())
        raise AssertionError("timeout deveria falhar")
    except VisaoError as exc:
        assert "tempo" in str(exc).lower()
        assert exc.status == 408


def test_foto_grande_vira_jpeg_ate_1568():
    imagem = Image.new("RGB", (2400, 3200), (180, 40, 40))
    buffer = io.BytesIO()
    imagem.save(buffer, format="JPEG", quality=90)
    imagem.close()
    envio = preparar_envio(buffer.getvalue(), "foto_celular.jpg", max_paginas=1)
    assert envio.modo == "imagens"
    dados, media = envio.imagens[0]
    assert media == "image/jpeg"
    assert dados.startswith(b"\xff\xd8")
    with Image.open(io.BytesIO(dados)) as saida:
        assert saida.format == "JPEG"
        assert max(saida.size) <= LADO_MAX_IMAGEM
        assert saida.size[1] > saida.size[0]
    assert len(dados) < 2400 * 3200

    png = Image.new("RGBA", (2000, 1000), (10, 20, 30, 128))
    png_buffer = io.BytesIO()
    png.save(png_buffer, format="PNG")
    png.close()
    envio_png = preparar_envio(png_buffer.getvalue(), "ficha.png", max_paginas=1)
    jpeg, media_png = envio_png.imagens[0]
    assert media_png == "image/jpeg"
    with Image.open(io.BytesIO(jpeg)) as saida_png:
        assert max(saida_png.size) <= LADO_MAX_IMAGEM
        assert saida_png.mode == "RGB"


class _Spinner:
    def __init__(self, texto, destino):
        destino.append(texto)

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


class _St:
    def __init__(self):
        self.erros = []
        self.spinners = []
        self.session_state = {}

    def error(self, msg):
        self.erros.append(msg)

    def spinner(self, texto):
        return _Spinner(texto, self.spinners)

    def warning(self, msg):
        self.erros.append(("warning", msg))

    def success(self, msg):
        pass

    def info(self, msg):
        pass

    def rerun(self):
        raise AssertionError("erro da API não pode reiniciar a página e esconder a mensagem")


class _Arquivo:
    def __init__(self, nome, dados, tipo="application/pdf"):
        self.name = nome
        self.size = len(dados)
        self.type = tipo
        self._dados = dados
        self.leituras = 0

    def getvalue(self):
        self.leituras += 1
        return self._dados


def _config():
    return {
        "modelo_visao": MODELO_VISAO_PADRAO,
        "anthropic_max_tokens": 200,
        "visao_max_paginas": 1,
        "visao_largura_max_px": 1568,
    }


def test_ui_mostra_spinner_e_erro_401(monkeypatch):
    from ui import pagina_auditoria as pagina

    tela = _St()
    monkeypatch.setattr(pagina, "st", tela)
    monkeypatch.setattr(pagina, "obter_segredo", lambda nome: "sk-ant-teste" if nome == "ANTHROPIC_API_KEY" else "")

    def falha(*_args, **_kwargs):
        raise VisaoError("Chave de API inválida.", status=401)

    monkeypatch.setattr(pagina, "ler_arquivo_por_visao", falha)
    arquivo = _Arquivo("ficha.pdf", _pdf())
    pagina._ler_arquivo(arquivo, True, _config(), referencia=False)
    pagina._ler_arquivo(arquivo, True, _config(), referencia=False)
    assert arquivo.leituras == 1
    assert tela.spinners
    assert "Anthropic" in tela.spinners[0]
    assert any("Chave de API inválida" in msg for msg in tela.erros)


def test_ui_nao_deixa_excecao_inesperada_derrubar_a_pagina(monkeypatch):
    from ui import pagina_auditoria as pagina

    tela = _St()
    monkeypatch.setattr(pagina, "st", tela)
    monkeypatch.setattr(pagina, "obter_segredo", lambda nome: "sk-ant-teste" if nome == "ANTHROPIC_API_KEY" else "")

    def falha(*_args, **_kwargs):
        raise RuntimeError("kaboom interno")

    monkeypatch.setattr(pagina, "ler_arquivo_por_visao", falha)
    pagina._ler_arquivo(_Arquivo("foto.jpg", b"nao-importa", tipo="image/jpeg"), True, _config(), referencia=False)
    assert tela.erros
    assert all("kaboom" not in msg for msg in tela.erros)
    assert any("Não foi possível concluir a leitura" in msg for msg in tela.erros)


def _resposta_gemini(ficha: dict) -> _Resposta:
    import json

    return _Resposta(200, {"candidates": [{"content": {"parts": [{"text": json.dumps(ficha)}]}}]})


class _SessaoGemini:
    def __init__(self, respostas):
        self.respostas = list(respostas)
        self.chamadas = []

    def post(self, url, headers=None, json=None, timeout=None):
        self.chamadas.append(
            {
                "url": url,
                "headers": dict(headers or {}),
                "json": copy.deepcopy(json),
                "timeout": timeout,
            }
        )
        if not self.respostas:
            raise AssertionError("post a mais")
        return self.respostas.pop(0)


def _parte_gemini(chamada):
    return chamada["json"]["contents"][0]["parts"][0]


def test_selecao_de_provedor_prioriza_gemini():
    from src.visao import resolver_provedor

    ambos = resolver_provedor({"modelo_gemini": "gemini-flash-latest"}, "AIza-teste", "sk-ant-teste")
    assert ambos.provedor == "gemini"
    assert ambos.nome == "Google Gemini"
    assert ambos.modelo == "gemini-flash-latest"
    assert resolver_provedor({}, "", "sk-ant-teste").provedor == "anthropic"
    forcado = resolver_provedor({"provedor_visao": "anthropic", "modelo_visao": MODELO_VISAO_PADRAO}, "AIza-teste", "sk-ant-teste")
    assert forcado.provedor == "anthropic"
    assert forcado.nome == "Anthropic"
    assert resolver_provedor({}, "", "").provedor == ""
    invalido = resolver_provedor({"provedor_visao": "openai"}, "AIza-teste", "sk-ant-teste")
    assert invalido.provedor == ""
    assert "gemini ou anthropic" in invalido.erro


def test_gemini_pdf_nativo_e_json(monkeypatch):
    def boom(*_args, **_kwargs):
        raise AssertionError("PDF nativo não deveria rasterizar")

    monkeypatch.setattr("src.pdf_imagens.pdf_para_jpegs", boom)
    dados = _pdf()
    sessao = _SessaoGemini([_resposta_gemini({"paciente": "Ana"})])
    ficha = ler_arquivo_por_visao(
        dados,
        "ficha.pdf",
        "gemini-flash-latest",
        "AIza-segredo",
        200,
        session=sessao,
        provedor="gemini",
    )
    assert ficha["paciente"] == "Ana"
    chamada = sessao.chamadas[0]
    assert chamada["url"] == (
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-latest:generateContent"
    )
    assert "key=" not in chamada["url"]
    assert "AIza-segredo" not in chamada["url"]
    assert chamada["headers"]["x-goog-api-key"] == "AIza-segredo"
    assert chamada["timeout"] >= 90
    assert chamada["json"]["generationConfig"] == {"temperature": 0, "responseMimeType": "application/json"}
    parte = _parte_gemini(chamada)
    assert parte["inline_data"]["mime_type"] == "application/pdf"
    assert base64.standard_b64decode(parte["inline_data"]["data"]) == dados


def test_gemini_foto_vai_em_jpeg_leve():
    imagem = Image.new("RGB", (1800, 900), (20, 40, 60))
    buffer = io.BytesIO()
    imagem.save(buffer, format="JPEG", quality=90)
    imagem.close()
    sessao = _SessaoGemini([_resposta_gemini({"paciente": "Foto"})])
    ficha = ler_arquivo_por_visao(
        buffer.getvalue(),
        "celular.jpg",
        "gemini-flash-latest",
        "AIza-segredo",
        200,
        session=sessao,
        provedor="gemini",
    )
    assert ficha["paciente"] == "Foto"
    parte = _parte_gemini(sessao.chamadas[0])
    assert parte["inline_data"]["mime_type"] == "image/jpeg"
    jpeg = base64.standard_b64decode(parte["inline_data"]["data"])
    with Image.open(io.BytesIO(jpeg)) as saida:
        assert max(saida.size) <= LADO_MAX_IMAGEM
    assert "AIza-segredo" not in sessao.chamadas[0]["url"]


def test_gemini_404_cai_para_flash_lite(monkeypatch):
    def boom(*_args, **_kwargs):
        raise AssertionError("404 de modelo não deveria rasterizar")

    monkeypatch.setattr("src.pdf_imagens.pdf_para_jpegs", boom)
    sessao = _SessaoGemini(
        [
            _Resposta(404, texto="This model models/gemini-flash-latest is no longer available to new users"),
            _resposta_gemini({"paciente": "Lia"}),
        ]
    )
    ficha = ler_arquivo_por_visao(
        _pdf(),
        "ficha.pdf",
        "gemini-flash-latest",
        "AIza-segredo",
        100,
        session=sessao,
        provedor="gemini",
    )
    assert ficha["paciente"] == "Lia"
    assert "gemini-flash-latest" in sessao.chamadas[0]["url"]
    assert sessao.chamadas[1]["url"].endswith("gemini-3.5-flash-lite:generateContent")
    assert "AIza-segredo" not in sessao.chamadas[1]["url"]
    assert sessao.chamadas[1]["headers"]["x-goog-api-key"] == "AIza-segredo"


def test_gemini_25_flash_nem_e_chamado(monkeypatch):
    from src.config import MODELO_GEMINI_FALLBACK

    def boom(*_args, **_kwargs):
        raise AssertionError("modelo aposentado não deveria rasterizar")

    monkeypatch.setattr("src.pdf_imagens.pdf_para_jpegs", boom)
    sessao = _SessaoGemini([_resposta_gemini({"paciente": "Novo"})])
    ficha = ler_arquivo_por_visao(
        _pdf(),
        "ficha.pdf",
        "gemini-2.5-flash",
        "AIza-segredo",
        100,
        session=sessao,
        provedor="gemini",
    )
    assert ficha["paciente"] == "Novo"
    assert len(sessao.chamadas) == 1
    assert sessao.chamadas[0]["url"].endswith(f"{MODELO_GEMINI_FALLBACK}:generateContent")
    assert "gemini-2.5-flash" not in sessao.chamadas[0]["url"]


def test_erros_amigaveis_de_saldo_cota_e_chave(monkeypatch):
    def boom(*_args, **_kwargs):
        raise AssertionError("este erro não deveria rasterizar")

    monkeypatch.setattr("src.pdf_imagens.pdf_para_jpegs", boom)
    saldo = _Sessao(
        [
            _Resposta(
                400,
                texto='{"error":{"message":"Your credit balance is too low to access the Anthropic API"}}',
            )
        ]
    )
    try:
        ler_arquivo_por_visao(_pdf(), "ficha.pdf", MODELO_VISAO_PADRAO, "sk-ant-teste", 50, session=saldo)
        raise AssertionError("saldo deveria falhar")
    except VisaoError as exc:
        assert str(exc) == "Conta da Anthropic sem créditos."
        assert exc.fallback is False

    cota = _SessaoGemini(
        [_Resposta(429, texto='{"error":{"message":"Quota exceeded for AIza-segredo","status":"RESOURCE_EXHAUSTED"}}')]
    )
    try:
        ler_arquivo_por_visao(
            _pdf(),
            "ficha.pdf",
            "gemini-flash-latest",
            "AIza-segredo",
            50,
            session=cota,
            provedor="gemini",
        )
        raise AssertionError("cota deveria falhar")
    except VisaoError as exc:
        assert str(exc) == "Limite gratuito temporário atingido, aguarde 1 minuto."
        assert "AIza-segredo" not in str(exc)
        assert exc.fallback is False

    chave = _SessaoGemini(
        [_Resposta(400, texto='{"error":{"message":"API key not valid. Please pass a valid API key. AIza-segredo"}}')]
    )
    try:
        ler_arquivo_por_visao(
            _pdf(),
            "ficha.pdf",
            "gemini-flash-latest",
            "AIza-segredo",
            50,
            session=chave,
            provedor="gemini",
        )
        raise AssertionError("chave deveria falhar")
    except VisaoError as exc:
        assert str(exc) == "Chave de API inválida."
        assert "AIza-segredo" not in str(exc)


def test_ui_prioriza_gemini_no_spinner(monkeypatch):
    from ui import pagina_auditoria as pagina

    tela = _St()
    monkeypatch.setattr(pagina, "st", tela)

    def segredo(nome):
        return {"GEMINI_API_KEY": "AIza-teste", "ANTHROPIC_API_KEY": "sk-ant-teste"}.get(nome, "")

    monkeypatch.setattr(pagina, "obter_segredo", segredo)
    capturado = {}

    def falha(*args, **kwargs):
        capturado["modelo"] = args[2]
        capturado["provedor"] = kwargs.get("provedor")
        raise VisaoError("Chave de API inválida.", status=401)

    monkeypatch.setattr(pagina, "ler_arquivo_por_visao", falha)
    pagina._ler_arquivo(_Arquivo("ficha.pdf", _pdf()), True, _config(), referencia=False)
    assert capturado["provedor"] == "gemini"
    assert capturado["modelo"] == "gemini-flash-latest"
    assert "Google Gemini" in tela.spinners[0]
    assert any(msg == "Chave de API inválida." for msg in tela.erros)


def test_modelo_gemini_aposentado_na_config(monkeypatch):
    from src.config import MODELO_GEMINI_FALLBACK

    monkeypatch.setenv("MODELO_GEMINI", "gemini-2.5-flash")
    assert carregar_config()["modelo_gemini"] == MODELO_GEMINI_FALLBACK
    monkeypatch.setenv("MODELO_GEMINI", "gemini-flash-latest")
    assert carregar_config()["modelo_gemini"] == "gemini-flash-latest"


def test_modelo_aposentado_nao_vai_para_a_api(monkeypatch):
    monkeypatch.setenv("MODELO_VISAO", "claude-sonnet-4-5")
    assert carregar_config()["modelo_visao"] == MODELO_VISAO_PADRAO
    monkeypatch.setenv("MODELO_VISAO", "claude-sonnet-4-5-20250929")
    assert carregar_config()["modelo_visao"] == MODELO_VISAO_PADRAO
    monkeypatch.setenv("MODELO_VISAO", "claude-haiku-4-5")
    assert carregar_config()["modelo_visao"] == "claude-haiku-4-5"
