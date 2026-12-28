import os
from datetime import datetime
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.schemas import RequisicaoPrevisao, RespostaPrevisao

MODEL_PATH = Path(os.getenv("MODEL_PATH", "artifacts/modelo.joblib"))
MODEL_VERSION = os.getenv("MODEL_VERSION", "3.4-floresta-200-v1")

app = FastAPI(title="Ocupacao Salas Cloud API", version=MODEL_VERSION)


def _carregar_modelo(caminho: Path) -> Any:
    if not caminho.exists():
        raise FileNotFoundError(f"Artefato de modelo não encontrado em: {caminho}")
    modelo = joblib.load(caminho)
    if hasattr(modelo, "n_jobs"):
        modelo.n_jobs = 1
    return modelo


MODELO = _carregar_modelo(MODEL_PATH) if MODEL_PATH.exists() else None


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=400,
        content={
            "erro": "Payload inválido",
            "detalhes": exc.errors(),
        },
    )


@app.get("/health")
def health() -> dict[str, Any]:
    modelo_carregado = MODELO is not None
    return {
        "status": "ok" if modelo_carregado else "degraded",
        "modelo_carregado": modelo_carregado,
        "modelo_versao": MODEL_VERSION,
    }

COLUNAS_FEATURES = [
    "hora",
    "dia_semana",
    "temperatura_c",
    "umidade_pct",
    "luminosidade_lux",
    "movimento",
    "movimento_media_30min",
]


def _montar_features(payload: RequisicaoPrevisao) -> pd.DataFrame:
    leituras = payload.leituras
    ultima = leituras[-1]

    try:
        dt = datetime.fromisoformat(ultima.timestamp.replace(" ", "T"))
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Timestamp inválido na última leitura: {ultima.timestamp}",
        ) from exc

    movimentos = [item.movimento for item in leituras]

    return pd.DataFrame(
        [
            {
                "hora": dt.hour,
                "dia_semana": dt.weekday(),
                "temperatura_c": ultima.temperatura_c,
                "umidade_pct": ultima.umidade_pct,
                "luminosidade_lux": ultima.luminosidade_lux,
                "movimento": ultima.movimento,
                "movimento_media_30min": sum(movimentos) / len(movimentos),
            }
        ],
        columns=COLUNAS_FEATURES,
    )

@app.post("/prever", response_model=RespostaPrevisao)
def prever(payload: RequisicaoPrevisao) -> RespostaPrevisao:
    if MODELO is None:
        raise HTTPException(
            status_code=503,
            detail=f"Modelo não carregado. Verifique MODEL_PATH ({MODEL_PATH}).",
        )

    features = _montar_features(payload)

    if hasattr(MODELO, "feature_names_in_"):
        esperadas = list(MODELO.feature_names_in_)
        faltando = [col for col in esperadas if col not in features.columns]
        if faltando:
            raise HTTPException(
                status_code=400,
                detail=f"Features incompatíveis com o modelo. Faltando: {faltando}",
            )
        features = features[esperadas]
    
    proba_matrix = np.asarray(MODELO.predict_proba(features), dtype=float)
    probabilidade = float(proba_matrix[0, 1])
    return RespostaPrevisao(
        ocupada_em_30min=probabilidade >= 0.5,
        probabilidade=round(probabilidade, 4),
        modelo_versao=MODEL_VERSION,
    )