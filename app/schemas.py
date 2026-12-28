from pydantic import BaseModel, Field

class LeituraSensor(BaseModel):
    timestamp: str = Field(..., min_length=1)
    temperatura_c: float = Field(..., ge=-10.0, le=60.0)
    umidade_pct: float = Field(..., ge=0.0, le=100.0)
    luminosidade_lux: float = Field(..., ge=0.0)
    movimento: int = Field(..., ge=0, le=1)

class RequisicaoPrevisao(BaseModel):
    leituras: list[LeituraSensor] = Field(..., min_length=6, max_length=6)

class RespostaPrevisao(BaseModel):
    ocupada_em_30min: bool
    probabilidade: float = Field(..., ge=0.0, le=1.0)
    modelo_versao: str