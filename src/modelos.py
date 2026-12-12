"""Estruturas da ficha, da referência SESAB, das rotas e dos erros.

O dicionário é o formato gravado no banco, pedido à API de visão e usado
nos exemplos. As dataclasses são a forma tipada lida pelas regras.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from src.texto import parse_km, parse_minutos, texto_preenchido

PONTOS: tuple[tuple[str, str], ...] = (
    ("saida_base", "Saída da base"),
    ("chegada_origem", "Chegada na origem"),
    ("saida_origem", "Saída da origem"),
    ("chegada_destino", "Chegada no destino"),
    ("saida_destino", "Saída do destino"),
    ("chegada_base", "Chegada na base"),
)

# chave, rótulo, ponto de saída, ponto de chegada, atributo da justificativa
TRECHOS: tuple[tuple[str, str, str, str, str], ...] = (
    ("base_origem", "Base × Origem", "saida_base", "chegada_origem", "justificativa_base_origem"),
    ("origem_destino", "Origem × Destino", "saida_origem", "chegada_destino", "justificativa_origem_destino"),
    ("destino_base", "Destino × Base", "saida_destino", "chegada_base", "justificativa_destino_base"),
)

CHAVES_TRECHO = tuple(item[0] for item in TRECHOS)


def _justificativa_vazia() -> dict[str, Any]:
    return {
        "rota_km": None,
        "tempo_intercorrencia": None,
        "km_rota_justificada": None,
        "minutos_rota_justificada": None,
    }


def ficha_vazia() -> dict[str, Any]:
    """Ficha com todos os campos presentes e sem nenhum valor inventado."""

    return {
        "paciente": None,
        "idade": None,
        "unidade_origem": None,
        "unidade_destino": None,
        "endereco_origem": None,
        "endereco_destino": None,
        "datas": [],
        "viatura": None,
        "equipe": None,
        "carimbo_medico_origem": {"legivel": None, "outro_profissional": None},
        "carimbo_medico_destino": {"legivel": None, "outro_profissional": None},
        "email_autorizacao_sesab": None,
        "bdv": {chave: {"horario": None, "km": None} for chave, _rotulo in PONTOS},
        "justificativas": {
            "base_origem": _justificativa_vazia(),
            "origem_destino": _justificativa_vazia(),
            "destino_base": _justificativa_vazia(),
            "permanencia_origem": None,
            "permanencia_destino": None,
        },
        "rasuras_sinalizadas": None,
        "campos_incertos": [],
    }


@dataclass
class PontoBDV:
    horario: str | None = None
    km: float | None = None


@dataclass
class CarimboMedico:
    legivel: bool | None = None
    outro_profissional: bool | None = None


@dataclass
class JustificativaTrecho:
    rota_km: str | None = None
    tempo_intercorrencia: str | None = None
    km_rota_justificada: float | None = None
    minutos_rota_justificada: float | None = None


@dataclass
class FichaRemocao:
    paciente: str | None = None
    idade: str | None = None
    unidade_origem: str | None = None
    unidade_destino: str | None = None
    endereco_origem: str | None = None
    endereco_destino: str | None = None
    datas: list[str] = field(default_factory=list)
    viatura: str | None = None
    equipe: str | None = None
    carimbo_medico_origem: CarimboMedico = field(default_factory=CarimboMedico)
    carimbo_medico_destino: CarimboMedico = field(default_factory=CarimboMedico)
    email_autorizacao_sesab: bool | None = None
    saida_base: PontoBDV = field(default_factory=PontoBDV)
    chegada_origem: PontoBDV = field(default_factory=PontoBDV)
    saida_origem: PontoBDV = field(default_factory=PontoBDV)
    chegada_destino: PontoBDV = field(default_factory=PontoBDV)
    saida_destino: PontoBDV = field(default_factory=PontoBDV)
    chegada_base: PontoBDV = field(default_factory=PontoBDV)
    justificativa_base_origem: JustificativaTrecho = field(default_factory=JustificativaTrecho)
    justificativa_origem_destino: JustificativaTrecho = field(default_factory=JustificativaTrecho)
    justificativa_destino_base: JustificativaTrecho = field(default_factory=JustificativaTrecho)
    permanencia_origem: str | None = None
    permanencia_destino: str | None = None
    rasuras_sinalizadas: bool | None = None
    campos_incertos: list[str] = field(default_factory=list)


@dataclass
class ReferenciaSesab:
    paciente: str | None = None
    idade: str | None = None
    unidade_origem: str | None = None
    unidade_destino: str | None = None
    id: int | None = None


@dataclass
class OpcaoRota:
    km: float
    minutos: float
    descricao: str = ""
    selecionada: bool = False


@dataclass
class CalculoTrecho:
    trecho: str
    opcoes: list[OpcaoRota] = field(default_factory=list)
    fonte: str = "manual"
    calculado_em: str = ""
    origem: str = ""
    destino: str = ""
    erro: str | None = None


@dataclass
class ErroAuditoria:
    regra: str
    trecho: str
    campo: str
    problema: str
    correcao: str

    def como_dict(self) -> dict[str, str]:
        return {
            "regra": self.regra,
            "trecho": self.trecho,
            "campo": self.campo,
            "problema": self.problema,
            "correcao": self.correcao,
        }


def _texto(valor: Any) -> str | None:
    if valor is None or isinstance(valor, bool):
        return None
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    if isinstance(valor, int):
        return str(valor)
    texto = str(valor).strip()
    return texto or None


def _bool_estrito(valor: Any) -> bool | None:
    """Só aceita verdadeiro booleano. Texto como "sim" não vira True."""

    if isinstance(valor, bool):
        return valor
    return None


def _carimbo_de_dict(dados: Any) -> CarimboMedico:
    if not isinstance(dados, dict):
        return CarimboMedico()
    return CarimboMedico(
        legivel=_bool_estrito(dados.get("legivel")),
        outro_profissional=_bool_estrito(dados.get("outro_profissional")),
    )


def _ponto_de_dict(dados: Any) -> PontoBDV:
    if not isinstance(dados, dict):
        return PontoBDV()
    return PontoBDV(horario=_texto(dados.get("horario")), km=parse_km(dados.get("km")))


def _justificativa_de_dict(dados: Any) -> JustificativaTrecho:
    if not isinstance(dados, dict):
        return JustificativaTrecho()
    return JustificativaTrecho(
        rota_km=_texto(dados.get("rota_km")),
        tempo_intercorrencia=_texto(dados.get("tempo_intercorrencia")),
        km_rota_justificada=parse_km(dados.get("km_rota_justificada")),
        minutos_rota_justificada=parse_minutos(dados.get("minutos_rota_justificada")),
    )


def ficha_de_dict(dados: dict[str, Any] | None) -> FichaRemocao:
    """Converte o JSON da ficha para a dataclass. Campos ausentes ficam nulos."""

    bruto = dados or {}
    bdv = bruto.get("bdv") if isinstance(bruto.get("bdv"), dict) else {}
    justificativas = (
        bruto.get("justificativas") if isinstance(bruto.get("justificativas"), dict) else {}
    )
    datas_brutas = bruto.get("datas") or []
    datas = [item.strip() for item in datas_brutas if isinstance(item, str) and item.strip()] if isinstance(datas_brutas, list) else []
    incertos_brutos = bruto.get("campos_incertos") or []
    incertos = [item.strip() for item in incertos_brutos if isinstance(item, str) and item.strip()] if isinstance(incertos_brutos, list) else []
    return FichaRemocao(
        paciente=_texto(bruto.get("paciente")),
        idade=_texto(bruto.get("idade")),
        unidade_origem=_texto(bruto.get("unidade_origem")),
        unidade_destino=_texto(bruto.get("unidade_destino")),
        endereco_origem=_texto(bruto.get("endereco_origem")),
        endereco_destino=_texto(bruto.get("endereco_destino")),
        datas=datas,
        viatura=_texto(bruto.get("viatura")),
        equipe=_texto(bruto.get("equipe")),
        carimbo_medico_origem=_carimbo_de_dict(bruto.get("carimbo_medico_origem")),
        carimbo_medico_destino=_carimbo_de_dict(bruto.get("carimbo_medico_destino")),
        email_autorizacao_sesab=_bool_estrito(bruto.get("email_autorizacao_sesab")),
        saida_base=_ponto_de_dict(bdv.get("saida_base")),
        chegada_origem=_ponto_de_dict(bdv.get("chegada_origem")),
        saida_origem=_ponto_de_dict(bdv.get("saida_origem")),
        chegada_destino=_ponto_de_dict(bdv.get("chegada_destino")),
        saida_destino=_ponto_de_dict(bdv.get("saida_destino")),
        chegada_base=_ponto_de_dict(bdv.get("chegada_base")),
        justificativa_base_origem=_justificativa_de_dict(justificativas.get("base_origem")),
        justificativa_origem_destino=_justificativa_de_dict(justificativas.get("origem_destino")),
        justificativa_destino_base=_justificativa_de_dict(justificativas.get("destino_base")),
        permanencia_origem=_texto(justificativas.get("permanencia_origem")),
        permanencia_destino=_texto(justificativas.get("permanencia_destino")),
        rasuras_sinalizadas=_bool_estrito(bruto.get("rasuras_sinalizadas")),
        campos_incertos=incertos,
    )


def _ponto_para_dict(ponto: PontoBDV) -> dict[str, Any]:
    return {"horario": ponto.horario, "km": ponto.km}


def _justificativa_para_dict(item: JustificativaTrecho) -> dict[str, Any]:
    return {
        "rota_km": item.rota_km,
        "tempo_intercorrencia": item.tempo_intercorrencia,
        "km_rota_justificada": item.km_rota_justificada,
        "minutos_rota_justificada": item.minutos_rota_justificada,
    }


def ficha_para_dict(ficha: FichaRemocao) -> dict[str, Any]:
    """Converte a dataclass de volta ao JSON canônico."""

    return {
        "paciente": ficha.paciente,
        "idade": ficha.idade,
        "unidade_origem": ficha.unidade_origem,
        "unidade_destino": ficha.unidade_destino,
        "endereco_origem": ficha.endereco_origem,
        "endereco_destino": ficha.endereco_destino,
        "datas": list(ficha.datas),
        "viatura": ficha.viatura,
        "equipe": ficha.equipe,
        "carimbo_medico_origem": {
            "legivel": ficha.carimbo_medico_origem.legivel,
            "outro_profissional": ficha.carimbo_medico_origem.outro_profissional,
        },
        "carimbo_medico_destino": {
            "legivel": ficha.carimbo_medico_destino.legivel,
            "outro_profissional": ficha.carimbo_medico_destino.outro_profissional,
        },
        "email_autorizacao_sesab": ficha.email_autorizacao_sesab,
        "bdv": {chave: _ponto_para_dict(getattr(ficha, chave)) for chave, _rotulo in PONTOS},
        "justificativas": {
            "base_origem": _justificativa_para_dict(ficha.justificativa_base_origem),
            "origem_destino": _justificativa_para_dict(ficha.justificativa_origem_destino),
            "destino_base": _justificativa_para_dict(ficha.justificativa_destino_base),
            "permanencia_origem": ficha.permanencia_origem,
            "permanencia_destino": ficha.permanencia_destino,
        },
        "rasuras_sinalizadas": ficha.rasuras_sinalizadas,
        "campos_incertos": list(ficha.campos_incertos),
    }


def referencia_de_dict(dados: dict[str, Any] | None) -> ReferenciaSesab | None:
    if not dados:
        return None
    return ReferenciaSesab(
        paciente=_texto(dados.get("paciente")),
        idade=_texto(dados.get("idade")),
        unidade_origem=_texto(dados.get("unidade_origem")),
        unidade_destino=_texto(dados.get("unidade_destino")),
        id=dados.get("id") if isinstance(dados.get("id"), int) else None,
    )


def referencia_para_dict(referencia: ReferenciaSesab | None) -> dict[str, Any] | None:
    if referencia is None:
        return None
    return {
        "paciente": referencia.paciente,
        "idade": referencia.idade,
        "unidade_origem": referencia.unidade_origem,
        "unidade_destino": referencia.unidade_destino,
        "id": referencia.id,
    }


def rotas_de_lista(dados: list[dict[str, Any]] | None) -> list[CalculoTrecho]:
    """Converte a lista de rotas salva no JSON."""

    rotas: list[CalculoTrecho] = []
    for item in dados or []:
        if not isinstance(item, dict):
            continue
        opcoes: list[OpcaoRota] = []
        for opcao in item.get("opcoes") or []:
            if not isinstance(opcao, dict):
                continue
            km = parse_km(opcao.get("km"))
            minutos = parse_minutos(opcao.get("minutos"))
            if km is None or minutos is None:
                continue
            opcoes.append(
                OpcaoRota(
                    km=km,
                    minutos=minutos,
                    descricao=_texto(opcao.get("descricao")) or "",
                    selecionada=opcao.get("selecionada") is True,
                )
            )
        rotas.append(
            CalculoTrecho(
                trecho=str(item.get("trecho") or ""),
                opcoes=opcoes,
                fonte=str(item.get("fonte") or "manual"),
                calculado_em=str(item.get("calculado_em") or ""),
                origem=_texto(item.get("origem")) or "",
                destino=_texto(item.get("destino")) or "",
                erro=_texto(item.get("erro")),
            )
        )
    return rotas


def rotas_para_lista(rotas: list[CalculoTrecho]) -> list[dict[str, Any]]:
    saida = []
    for rota in rotas:
        saida.append(
            {
                "trecho": rota.trecho,
                "fonte": rota.fonte,
                "calculado_em": rota.calculado_em,
                "origem": rota.origem,
                "destino": rota.destino,
                "erro": rota.erro,
                "opcoes": [
                    {
                        "km": opcao.km,
                        "minutos": opcao.minutos,
                        "descricao": opcao.descricao,
                        "selecionada": opcao.selecionada,
                    }
                    for opcao in rota.opcoes
                ],
            }
        )
    return saida


def referencia_util(referencia: ReferenciaSesab | None) -> bool:
    """A referência só serve para a R4 se ao menos um campo foi informado."""

    if referencia is None:
        return False
    return any(
        texto_preenchido(getattr(referencia, campo))
        for campo in ("paciente", "idade", "unidade_origem", "unidade_destino")
    )
