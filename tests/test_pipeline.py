"""Auditoria automática: três trechos, panorama BDV × mapa e endereço da base."""

from __future__ import annotations

from src.config import carregar_config
from src.modelos import ficha_vazia
from src.pipeline import auditar_ficha_completa, endereco_base, montar_panorama
from src.rotas import ENDERECO_GAMA_LAURO


class _Resp:
    def __init__(self, payload):
        self.status_code = 200
        self._payload = payload
        self.text = ""

    def json(self):
        return self._payload


class _Http:
    def __init__(self, respostas):
        self._respostas = list(respostas)
        self.gets = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.gets.append(url)
        return self._respostas.pop(0)


def _ficha_alinhada() -> dict:
    ficha = ficha_vazia()
    ficha["endereco_origem"] = "-12.90, -38.40"
    ficha["endereco_destino"] = "-12.95, -38.45"
    ficha["unidade_origem"] = "UPA"
    ficha["unidade_destino"] = "Hospital"
    pontos = (
        ("saida_base", "01/01/2026 08:00", 0),
        ("chegada_origem", "01/01/2026 08:20", 10),
        ("saida_origem", "01/01/2026 08:20", 10),
        ("chegada_destino", "01/01/2026 08:40", 20),
        ("saida_destino", "01/01/2026 08:40", 20),
        ("chegada_base", "01/01/2026 09:00", 30),
    )
    for chave, horario, km in pontos:
        ficha["bdv"][chave] = {"horario": horario, "km": km}
    return ficha


def _osrm(metros=10000, segundos=1200):
    return _Resp({"code": "Ok", "routes": [{"distance": metros, "duration": segundos}]})


def test_endereco_oficial_da_base():
    config = carregar_config()
    assert endereco_base(config) == ENDERECO_GAMA_LAURO
    assert "Rua das Pitangueiras" in endereco_base(config)
    assert config["base_padrao"]["latitude"] == -12.8935
    assert config["base_padrao"]["longitude"] == -38.327


def test_pipeline_tres_trechos_auditoria_e_panorama_batendo():
    config = carregar_config()
    sessao = _Http([_osrm(), _osrm(), _osrm()])
    pacote = auditar_ficha_completa(_ficha_alinhada(), config, "", session=sessao)
    rotas = pacote["rotas"]
    assert [item["trecho"] for item in rotas] == ["base_origem", "origem_destino", "destino_base"]
    assert rotas[0]["origem"] == ENDERECO_GAMA_LAURO
    assert rotas[0]["destino"] == "-12.90, -38.40"
    assert rotas[1]["origem"] == "-12.90, -38.40"
    assert rotas[1]["destino"] == "-12.95, -38.45"
    assert rotas[2]["destino"] == ENDERECO_GAMA_LAURO
    assert all(item["opcoes"] for item in rotas)
    assert len(sessao.gets) == 3
    assert "router.project-osrm.org" in sessao.gets[0]
    panorama = pacote["panorama"]
    assert [linha["Trecho"] for linha in panorama] == [
        "1. Base → Origem",
        "2. Origem → Destino",
        "3. Destino → Base",
        "Total",
    ]
    assert all(linha["Status"] == "✅ Batendo" for linha in panorama)
    assert pacote["resultado"]["status"] in {"aprovada", "com_glosa_potencial"}
    assert isinstance(pacote["resultado"]["erros"], list)
    assert panorama[0]["Mapa"].startswith("https://www.google.com/maps/dir/")


def test_panorama_marca_km_fora_da_tolerancia():
    config = carregar_config()
    ficha = _ficha_alinhada()
    ficha["bdv"]["chegada_origem"]["km"] = 20
    rotas = [
        {
            "trecho": "base_origem",
            "origem": "Base",
            "destino": "Origem",
            "erro": None,
            "opcoes": [{"km": 10, "minutos": 20, "descricao": "Rota principal", "selecionada": True}],
        }
    ]
    linha = montar_panorama(ficha, rotas, config)[0]
    assert linha["Status"] == "❌ Fora da tolerância"
    assert linha["KM no BDV"] == "20,0"
    assert linha["KM no mapa"] == "10,0"


def test_trecho_sem_endereco_nao_derruba_os_outros():
    config = carregar_config()
    ficha = _ficha_alinhada()
    ficha["endereco_destino"] = None
    ficha["unidade_destino"] = None
    sessao = _Http([_osrm()])
    pacote = auditar_ficha_completa(ficha, config, "", session=sessao)
    por_trecho = {item["trecho"]: item for item in pacote["rotas"]}
    assert por_trecho["base_origem"]["opcoes"]
    assert por_trecho["origem_destino"]["erro"]
    assert "destino" in por_trecho["origem_destino"]["erro"]
    assert por_trecho["destino_base"]["erro"]
    status = {linha["trecho"]: linha["Status"] for linha in pacote["panorama"]}
    assert "não localizado" in status["origem_destino"].lower()
    assert status["base_origem"] == "✅ Batendo"
    assert pacote["resultado"]["erros"]
