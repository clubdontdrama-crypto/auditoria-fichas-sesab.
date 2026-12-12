"""Comparação documental com grafia idêntica. Não corrige o texto lido."""

from __future__ import annotations


def grafia_identica(esquerda: str | None, direita: str | None) -> bool:
    if esquerda is None or direita is None:
        return False
    return esquerda.strip() == direita.strip()


def diagnosticar_grafia(sesab: str | None, outro: str | None) -> str:
    """Classifica a diferença sem reescrever nenhum dos dois valores."""

    if sesab is None or outro is None or not str(sesab).strip() or not str(outro).strip():
        return "campo_em_branco"
    a = sesab.strip()
    b = outro.strip()
    if a == b:
        return "igual"
    if a.casefold() == b.casefold():
        return "grafia_diferente"
    tokens_a = a.split()
    tokens_b = b.split()
    menor, maior = (tokens_b, tokens_a) if len(tokens_b) < len(tokens_a) else (tokens_a, tokens_b)
    if menor and all(token in maior for token in menor) and len(menor) < len(maior):
        return "sobrenome_omitido"
    if "." in a or "." in b:
        return "abreviacao"
    return "grafia_diferente"


def unidades_trocadas(origem_sesab: str | None, destino_sesab: str | None, origem_outro: str | None, destino_outro: str | None) -> bool:
    if not all((origem_sesab, destino_sesab, origem_outro, destino_outro)):
        return False
    return origem_sesab.strip() == destino_outro.strip() and destino_sesab.strip() == origem_outro.strip()


def comparar_campos(sesab: dict, outro: dict, campos: tuple[str, ...]) -> list[dict]:
    achados = []
    for campo in campos:
        diagnostico = diagnosticar_grafia(sesab.get(campo), outro.get(campo))
        if diagnostico != "igual":
            achados.append(
                {
                    "campo": campo,
                    "sesab": sesab.get(campo),
                    "outro": outro.get(campo),
                    "diagnostico": diagnostico,
                }
            )
    if unidades_trocadas(
        sesab.get("unidade_origem"),
        sesab.get("unidade_destino"),
        outro.get("unidade_origem"),
        outro.get("unidade_destino"),
    ):
        achados.append(
            {
                "campo": "unidades",
                "sesab": f"{sesab.get('unidade_origem')} → {sesab.get('unidade_destino')}",
                "outro": f"{outro.get('unidade_origem')} → {outro.get('unidade_destino')}",
                "diagnostico": "unidades_trocadas",
            }
        )
    return achados
