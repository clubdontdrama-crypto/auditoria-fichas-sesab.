"""Extrai texto com pdfplumber e converte páginas em PNG com pypdfium2.

Não usa Poppler. As imagens ficam em memória até o TARM salvar a auditoria.
"""

from __future__ import annotations

import io
from pathlib import Path

import pdfplumber
from PIL import Image

EXTENSOES_IMAGEM = {".jpg", ".jpeg", ".png"}
EXTENSOES_PDF = {".pdf"}


class LeituraArquivoError(ValueError):
    """Arquivo que o painel não consegue abrir."""


def _redimensionar(imagem: Image.Image, largura_max: int) -> Image.Image:
    if imagem.width <= largura_max:
        return imagem
    proporcao = largura_max / imagem.width
    altura = max(1, int(imagem.height * proporcao))
    return imagem.resize((largura_max, altura), Image.Resampling.LANCZOS)


def _png_bytes(imagem: Image.Image) -> bytes:
    if imagem.mode not in ("RGB", "L"):
        imagem = imagem.convert("RGB")
    buffer = io.BytesIO()
    imagem.save(buffer, format="PNG")
    return buffer.getvalue()


def texto_de_pdf(dados: bytes) -> str:
    """Texto embutido no PDF. Digitalização sem texto devolve string vazia."""

    partes: list[str] = []
    with pdfplumber.open(io.BytesIO(dados)) as pdf:
        for pagina in pdf.pages:
            partes.append(pagina.extract_text() or "")
    return "\n".join(partes).strip()


def pdf_para_pngs(dados: bytes, max_paginas: int, largura_max: int) -> list[bytes]:
    """Renderiza até ``max_paginas`` páginas em PNG."""

    import pypdfium2 as pdfium

    documento = pdfium.PdfDocument(dados)
    imagens: list[bytes] = []
    try:
        total = min(len(documento), max(1, max_paginas))
        for indice in range(total):
            pagina = documento[indice]
            largura_pontos = float(pagina.get_width()) or 1.0
            escala = min(2.5, max(1.0, largura_max / largura_pontos))
            bitmap = pagina.render(scale=escala)
            imagem = _redimensionar(bitmap.to_pil(), largura_max)
            imagens.append(_png_bytes(imagem))
            pagina.close()
    finally:
        documento.close()
    return imagens


def preparar_documento(dados: bytes, nome: str, max_paginas: int, largura_max: int) -> tuple[list[tuple[bytes, str]], str]:
    """Devolve imagens ``(bytes, media_type)`` e o texto local do PDF, se houver."""

    sufixo = Path(nome or "").suffix.lower()
    if sufixo in EXTENSOES_PDF:
        texto = texto_de_pdf(dados)
        imagens = [(png, "image/png") for png in pdf_para_pngs(dados, max_paginas, largura_max)]
        if not imagens:
            raise LeituraArquivoError("O PDF não tem páginas para ler.")
        return imagens, texto
    if sufixo in EXTENSOES_IMAGEM:
        try:
            imagem = Image.open(io.BytesIO(dados))
            imagem.load()
        except Exception as exc:
            raise LeituraArquivoError("Não foi possível abrir a imagem.") from exc
        media = "image/jpeg" if sufixo in {".jpg", ".jpeg"} else "image/png"
        if media == "image/png":
            conteudo = _png_bytes(_redimensionar(imagem, largura_max))
            return [(conteudo, "image/png")], ""
        ajustada = _redimensionar(imagem.convert("RGB"), largura_max)
        buffer = io.BytesIO()
        ajustada.save(buffer, format="JPEG", quality=85)
        return [(buffer.getvalue(), "image/jpeg")], ""
    raise LeituraArquivoError("Envie a ficha em PDF, JPG ou PNG.")
