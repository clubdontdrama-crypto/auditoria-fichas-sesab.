"""Identifica as páginas e recorta um campo por vez, sem segurar o PDF inteiro renderizado."""

from __future__ import annotations

import gc
import io

from src.gama.esquema import CAMPOS_BDV, CAMPOS_REMOCAO, CAMPOS_SESAB

_MARCAS = (
    ("sesab", ("FORMULÁRIO DE ATENDIMENTO PARA TRANSPORTE", "FORMULARIO DE ATENDIMENTO PARA TRANSPORTE", "MÉDICO REGULADOR", "CENTRAL ESTADUAL DE REGULAÇÃO")),
    ("bdv", ("BOLETIM DE VIAGEM", "PLACA DA AMBULÂNCIA", "PLACA DA AMBULANCIA")),
    ("remocao", ("FICHA DE REMOÇÃO", "FICHA DE REMOCAO", "REGISTRO MULTIDISCIPLINAR")),
)


def identificar_documento(texto: str) -> str:
    bruto = (texto or "").upper()
    for nome, marcas in _MARCAS:
        if any(marca in bruto for marca in marcas):
            return nome
    return "desconhecido"


def documentos_faltando(identificados: list[str]) -> list[str]:
    presentes = set(identificados)
    return [nome for nome in ("sesab", "remocao", "bdv") if nome not in presentes]


def normalizar_campo(bruto: dict | None) -> dict:
    """Não completa valor ausente. Dúvida permanece dúvida."""

    dados = bruto or {}
    valor = dados.get("valor_lido")
    status = dados.get("status_leitura") or ("em_branco" if valor in (None, "") else "ok")
    if status not in {"ok", "em_branco", "duvidoso", "pagina_cortada"}:
        status = "duvidoso"
    if valor in (None, ""):
        valor = None
        if status == "ok":
            status = "em_branco"
    confianca = dados.get("confianca")
    try:
        confianca = None if confianca is None else float(confianca)
    except (TypeError, ValueError):
        confianca = None
    return {
        "valor_lido": valor,
        "pagina": dados.get("pagina"),
        "status_leitura": status,
        "confianca": confianca,
        "bbox": dados.get("bbox"),
    }


def exige_conferencia_humana(campo: dict) -> bool:
    return campo.get("status_leitura") in {"duvidoso", "pagina_cortada"} or campo.get("valor_lido") is None


def catalogo(documento: str) -> tuple[str, ...]:
    return {"sesab": CAMPOS_SESAB, "remocao": CAMPOS_REMOCAO, "bdv": CAMPOS_BDV}[documento]


def recortar_pagina(pdf: bytes, indice: int, bbox: tuple[float, float, float, float], dpi: int = 120) -> bytes:
    """Renderiza só a página pedida, recorta e solta a imagem."""

    import pypdfium2 as pdfium

    documento = pdfium.PdfDocument(pdf)
    imagem = None
    recorte = None
    bitmap = None
    pagina = None
    try:
        pagina = documento[indice]
        largura = float(pagina.get_width() or 1)
        altura = float(pagina.get_height() or 1)
        escala = min(dpi / 72.0, 1400 / max(largura, altura, 1))
        bitmap = pagina.render(scale=max(escala, 0.2))
        imagem = bitmap.to_pil()
        bitmap.close()
        bitmap = None
        y0, x0, y1, x1 = bbox
        caixa = (
            max(0, int(x0 * imagem.width)),
            max(0, int(y0 * imagem.height)),
            min(imagem.width, int(x1 * imagem.width)),
            min(imagem.height, int(y1 * imagem.height)),
        )
        recorte = imagem.crop(caixa)
        if recorte.mode != "RGB":
            convertido = recorte.convert("RGB")
            recorte.close()
            recorte = convertido
        buffer = io.BytesIO()
        recorte.save(buffer, format="JPEG", quality=70)
        return buffer.getvalue()
    finally:
        if bitmap is not None:
            bitmap.close()
        if recorte is not None:
            recorte.close()
        if imagem is not None:
            imagem.close()
        if pagina is not None:
            pagina.close()
        documento.close()
        gc.collect()
