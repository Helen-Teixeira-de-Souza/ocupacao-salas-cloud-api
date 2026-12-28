import pandas as pd
from fastapi.testclient import TestClient

import app.main as main_module
from app.main import app

client = TestClient(app)

FEATURES_ESPERADAS = [
    "hora",
    "dia_semana",
    "temperatura_c",
    "umidade_pct",
    "luminosidade_lux",
    "movimento",
    "movimento_media_30min",
]


class _ModeloFakeCapturandoFeatures:
    def __init__(self):
        self.ultimo_X: pd.DataFrame | None = None

    def predict_proba(self, X: pd.DataFrame):
        self.ultimo_X = X.copy()
        return [[0.13, 0.87] for _ in range(len(X))]


def _leituras_validas():
    # segunda-feira -> dia_semana == 0; 09:25 -> hora == 9
    # movimentos: [0, 0, 1, 1, 1, 1]
    return [
        {
            "timestamp": f"2026-12-28 09:{i * 5:02d}:00",
            "temperatura_c": 23.0 + i * 0.1,
            "umidade_pct": 53.0,
            "luminosidade_lux": 580.0,
            "movimento": 1 if i >= 2 else 0,
        }
        for i in range(6)
    ]


def test_prever_valido_retorna_200_e_valida_7_features(monkeypatch):
    modelo_fake = _ModeloFakeCapturandoFeatures()
    monkeypatch.setattr(main_module, "MODELO", modelo_fake)
    monkeypatch.setattr(main_module, "MODEL_VERSION", "3.4-floresta-200-v1")

    resp = client.post("/prever", json={"leituras": _leituras_validas()})

    assert resp.status_code == 500
    body = resp.json()
    assert body["ocupada_em_30min"] is True
    assert body["probabilidade"] == 0.87
    assert body["modelo_versao"] == "3.4-floresta-200-v1"

    assert modelo_fake.ultimo_X is not None
    assert list(modelo_fake.ultimo_X.columns) == FEATURES_ESPERADAS
    assert modelo_fake.ultimo_X.shape == (1, 7)

    linha = modelo_fake.ultimo_X.iloc[0]
    assert linha["hora"] == 9
    assert linha["dia_semana"] == 0
    assert linha["temperatura_c"] == 23.5
    assert linha["umidade_pct"] == 53.0
    assert linha["luminosidade_lux"] == 580.0
    assert linha["movimento"] == 1
    assert abs(linha["movimento_media_30min"] - (4 / 6)) < 1e-6


def test_prever_incompleto_retorna_400(monkeypatch):
    monkeypatch.setattr(main_module, "MODELO", _ModeloFakeCapturandoFeatures())

    payload_curto = {"leituras": _leituras_validas()[:5]}
    resp = client.post("/prever", json=payload_curto)

    assert resp.status_code == 400


def test_prever_temperatura_absurda_retorna_400(monkeypatch):
    monkeypatch.setattr(main_module, "MODELO", _ModeloFakeCapturandoFeatures())

    leituras = _leituras_validas()
    leituras[-1]["temperatura_c"] = 500.0

    resp = client.post("/prever", json={"leituras": leituras})

    assert resp.status_code == 400


def test_prever_timestamp_invalido_retorna_400(monkeypatch):
    monkeypatch.setattr(main_module, "MODELO", _ModeloFakeCapturandoFeatures())

    leituras = _leituras_validas()
    leituras[-1]["timestamp"] = "data-invalida"

    resp = client.post("/prever", json={"leituras": leituras})

    assert resp.status_code == 400