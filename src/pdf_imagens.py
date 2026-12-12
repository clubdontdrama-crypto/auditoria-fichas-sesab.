"""Prepara a ficha para a API sem estourar a memória do plano gratuito.

PDF pequeno o bastante segue inteiro, em base64, no bloco ``document`` da
Messages API. Rasterizar página em PNG (pdfplumber/pypdfium2 em escala alta)
estourava os 512 MiB do Render. Foto de celular vira JPEG curto, no máximo
1568 px no lado maior, e o fallback de PDF — só se o arquivo for grande
demais ou a API recusar o documento — usa no máximo 110 DPI e 1500 px.
"""

from __future__ import annotations

import gc
import io
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageOps

EXTENSOES_IMAGEM = {".jpg", ".jpeg", ".png"}
EXTENSOES_PDF = {".pdf"}

# Lado maior recomendado pela visão da Anthropic no tier padrão.
LADO_MAX_IMAGEM = 1568
# Fallback de PDF: pouca resolução, para a página caber folgada em 512 MiB.
LADO_MAX_PDF = 1500
DPI_FALLBACK = 110
QUALIDADE_JPEG = 80
# Acima disso o base64, somado à cópia que o Streamlit já guarda, aperta a RAM.
PDF_NATIVO_MAX_BYTES = 16 * 1024 * 1024
# Acima disso a decodificação da foto sozinha derruba o container. JPEG grande
# passa antes por Image.draft, que reduz a resolução ainda no decodificador.
LIMITE_PIXELS_DECODIFICAR = 18_000_000
_ORIENTACAO_EXIF = 0x0112


class LeituraArquivoError(ValueError):
    """Arquivo que o painel não consegue abrir."""


@dataclass
class EnvioDocumento:
    """O que vai para a API: o PDF nativo ou JPEGs já comprimidos."""

    modo: str
    pdf: bytes | None = None
    imagens: list[tuple[bytes, str]] = field(default_factory=list)


def texto_de_pdf(dados: bytes) -> str:
    """Texto embutido no PDF. Digitalização sem texto devolve string vazia.

    pdfplumber só entra aqui, na leitura local. A leitura pela API não chama
    esta função: abrir um PDF escaneado com pdfminer junto da rasterização
    era parte do estouro de memória.
    """

    import pdfplumber

    partes: list[str] = []
    with pdfplumber.open(io.BytesIO(dados)) as pdf:
        for pagina in pdf.pages:
            partes.append(pagina.extract_text() or "")
    return "\n".join(partes).strip()


def preparar_envio(
    dados: bytes,
    nome: str,
    max_paginas: int,
    lado_max_imagem: int = LADO_MAX_IMAGEM,
    *,
    forcar_imagem: bool = False,
) -> EnvioDocumento:
    """Monta o envio. PDF dentro do limite não é renderizado."""

    sufixo = Path(nome or "").suffix.lower()
    if sufixo in EXTENSOES_PDF:
        if not dados:
            raise LeituraArquivoError("O PDF está vazio.")
        if not forcar_imagem and len(dados) <= PDF_NATIVO_MAX_BYTES:
            return EnvioDocumento(modo="pdf", pdf=dados)
        imagens = [
            (jpeg, "image/jpeg")
            for jpeg in pdf_para_jpegs(dados, max_paginas, LADO_MAX_PDF, DPI_FALLBACK)
        ]
        return EnvioDocumento(modo="imagens", imagens=imagens)
    if sufixo in EXTENSOES_IMAGEM:
        lado = min(int(lado_max_imagem), LADO_MAX_IMAGEM)
        jpeg = imagem_para_jpeg(dados, lado)
        return EnvioDocumento(modo="imagens", imagens=[(jpeg, "image/jpeg")])
    raise LeituraArquivoError("Envie a ficha em PDF, JPG ou PNG.")


def imagem_para_jpeg(dados: bytes, lado_max: int) -> bytes:
    """Reduz foto grande e devolve um JPEG leve. Fecha o Pillow em seguida."""

    lado = max(1, min(int(lado_max), LADO_MAX_IMAGEM))
    entrada = io.BytesIO(dados)
    imagem = Image.open(entrada)
    try:
        if (imagem.format or "").upper() == "JPEG":
            imagem.draft("RGB", (lado, lado))
        if imagem.width * imagem.height > LIMITE_PIXELS_DECODIFICAR:
            raise LeituraArquivoError(
                "A foto é grande demais para a memória deste servidor. "
                "Envie um JPG menor ou tire a foto mais de perto."
            )
        pronta = _preparar_rgb(imagem, lado)
        try:
            return _jpeg_bytes(pronta, QUALIDADE_JPEG)
        finally:
            if pronta is not imagem:
                pronta.close()
    finally:
        imagem.close()
        entrada.close()
        gc.collect()


def pdf_para_jpegs(
    dados: bytes,
    max_paginas: int,
    lado_max: int = LADO_MAX_PDF,
    dpi: int = DPI_FALLBACK,
) -> list[bytes]:
    """Rasteriza só as primeiras páginas, em DPI baixo, e solta cada bitmap."""

    import pypdfium2 as pdfium

    try:
        documento = pdfium.PdfDocument(dados)
    except Exception as exc:
        raise LeituraArquivoError(
            "Não foi possível abrir este PDF para a leitura por imagem."
        ) from exc
    imagens: list[bytes] = []
    try:
        quantidade = len(documento)
        if quantidade <= 0:
            raise LeituraArquivoError("O PDF não tem páginas para ler.")
        total = min(quantidade, max(1, int(max_paginas)))
        for indice in range(total):
            imagens.append(_renderizar_pagina(documento, indice, lado_max, dpi))
            gc.collect()
    finally:
        documento.close()
        gc.collect()
    if not imagens:
        raise LeituraArquivoError("O PDF não tem páginas para ler.")
    return imagens


def _renderizar_pagina(documento, indice: int, lado_max: int, dpi: int) -> bytes:
    pagina = documento[indice]
    bitmap = None
    imagem = None
    try:
        largura = float(pagina.get_width() or 0) or 1.0
        altura = float(pagina.get_height() or 0) or 1.0
        maior = max(largura, altura, 1.0)
        escala = min(dpi / 72.0, float(lado_max) / maior)
        if escala < 0.05:
            escala = 0.05
        bitmap = pagina.render(scale=escala)
        imagem = bitmap.to_pil()
        bitmap.close()
        bitmap = None
        pronta = _preparar_rgb(imagem, lado_max)
        try:
            return _jpeg_bytes(pronta, QUALIDADE_JPEG)
        finally:
            if pronta is not imagem:
                pronta.close()
    finally:
        if bitmap is not None:
            bitmap.close()
        if imagem is not None:
            imagem.close()
        pagina.close()


def _sem_rotacao_exif(imagem: Image.Image) -> bool:
    try:
        exif = imagem.getexif()
    except Exception:
        return True
    if not exif:
        return True
    return int(exif.get(_ORIENTACAO_EXIF, 1) or 1) == 1


def _preparar_rgb(imagem: Image.Image, lado_max: int) -> Image.Image:
    """Devolve RGB dentro do lado máximo. Não fecha a imagem original."""

    atual = imagem
    fechar: list[Image.Image] = []
    if not _sem_rotacao_exif(atual):
        transposta = ImageOps.exif_transpose(atual)
        if transposta is not None and transposta is not atual:
            fechar.append(transposta)
            atual = transposta
    if atual.mode == "RGBA":
        fundo = Image.new("RGB", atual.size, (255, 255, 255))
        fundo.paste(atual, mask=atual.getchannel("A"))
        fechar.append(fundo)
        atual = fundo
    elif atual.mode != "RGB":
        convertida = atual.convert("RGB")
        fechar.append(convertida)
        atual = convertida
    maior = max(atual.width, atual.height)
    if maior > lado_max:
        proporcao = lado_max / maior
        largura = max(1, int(atual.width * proporcao))
        altura = max(1, int(atual.height * proporcao))
        redimensionada = atual.resize((largura, altura), Image.Resampling.LANCZOS)
        fechar.append(redimensionada)
        atual = redimensionada
    for extra in fechar:
        if extra is not atual:
            extra.close()
    return atual


def _jpeg_bytes(imagem: Image.Image, qualidade: int) -> bytes:
    buffer = io.BytesIO()
    try:
        imagem.save(buffer, format="JPEG", quality=qualidade)
        return buffer.getvalue()
    finally:
        buffer.close()
