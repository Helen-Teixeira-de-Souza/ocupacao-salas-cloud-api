import argparse
import hashlib
import json
import sqlite3
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from urllib import error, request

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "estado.db"
DLQ_PATH = BASE_DIR / "dlq" / "dlq.jsonl"

def init_db(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS eventos_vistos (
            event_id TEXT PRIMARY KEY,
            criado_em TEXT NOT NULL
        )
        """
    )
    conn.commit()
    return conn

def ja_processado(conn: sqlite3.Connection, event_id: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM eventos_vistos WHERE event_id = ?", (event_id,)
    ).fetchone()
    return row is not None

def marcar_processado(conn: sqlite3.Connection, event_id: str) -> None:
    conn.execute(
        "INSERT OR IGNORE INTO eventos_vistos (event_id, criado_em) VALUES (?, ?)",
        (event_id, datetime.now(timezone.utc).isoformat()),
    )
    conn.commit()

def gerar_event_id(sala: str, leitura: dict) -> str:
    chave = f"{sala}:{leitura['timestamp']}".encode("utf-8")
    return hashlib.sha256(chave).hexdigest()[:16]

def registrar_dlq(motivo: str, status: int | None, payload: dict, event_ids: list[str]) -> None:
    DLQ_PATH.parent.mkdir(parents=True, exist_ok=True)
    registro = {
        "registrado_em": datetime.now(timezone.utc).isoformat(),
        "event_ids": event_ids,
        "status_http": status,
        "motivo": motivo,
        "payload": payload,
    }
    with DLQ_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(registro, ensure_ascii=False) + "\n")

def enviar_janela(url: str, janela: list[dict], tentativas: int = 3) -> tuple[bool, int | None, str]:
    body = json.dumps({"leituras": janela}).encode("utf-8")
    for tentativa in range(1, tentativas + 1):
        req = request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with request.urlopen(req, timeout=5) as resp:
                return True, resp.status, resp.read().decode("utf-8", errors="replace")
        except error.HTTPError as exc:
            detalhe = exc.read().decode("utf-8", errors="replace")
            # 4xx de schema não resolve com retry; manda direto para DLQ
            if 400 <= exc.code < 500:
                return False, exc.code, detalhe
            if tentativa < tentativas:
                time.sleep(0.5 * tentativa)
            else:
                return False, exc.code, detalhe
        except Exception as exc:
            if tentativa < tentativas:
                time.sleep(0.5 * tentativa)
            else:
                return False, None, str(exc)
    return False, None, "falha desconhecida"

def main() -> None:
    parser = argparse.ArgumentParser(description="Simulador IoT com idempotência e DLQ")
    parser.add_argument("--url", default="http://127.0.0.1:8000/prever")
    parser.add_argument("--sala", default="sala-101")
    parser.add_argument("--simular-duplicata", action="store_true")
    parser.add_argument("--simular-erro-schema", action="store_true")
    args = parser.parse_args()

    conn = init_db(DB_PATH)
    janela = deque(maxlen=6)
    ids_janela = []

    leituras_exemplo = [
        {"timestamp": "2026-12-29T10:00:00Z", "temperatura_c": 22.4, "umidade_pct": 54, "luminosidade_lux": 320, "movimento": 1},
        {"timestamp": "2026-12-29T10:05:00Z", "temperatura_c": 22.7, "umidade_pct": 55, "luminosidade_lux": 390, "movimento": 1},
        {"timestamp": "2026-12-29T10:10:00Z", "temperatura_c": 23.0, "umidade_pct": 55, "luminosidade_lux": 420, "movimento": 1},
        {"timestamp": "2026-12-29T10:15:00Z", "temperatura_c": 23.2, "umidade_pct": 56, "luminosidade_lux": 440, "movimento": 1},
        {"timestamp": "2026-12-29T10:20:00Z", "temperatura_c": 23.4, "umidade_pct": 56, "luminosidade_lux": 450, "movimento": 1},
        {"timestamp": "2026-12-29T10:25:00Z", "temperatura_c": 23.5, "umidade_pct": 57, "luminosidade_lux": 430, "movimento": 1},
    ]

    if args.simular_duplicata:
        leituras_exemplo.append(dict(leituras_exemplo[-1]))

    for leitura in leituras_exemplo:
        event_id = gerar_event_id(args.sala, leitura)
        if ja_processado(conn, event_id):
            print(f"[SKIPPED_DUPLICATE] sala={args.sala} event_id={event_id}")
            continue

        marcar_processado(conn, event_id)
        janela.append(leitura)
        ids_janela.append(event_id)
        
        if len(janela) == 6:
            payload_janela = list(janela)
            if args.simular_erro_schema:
                # Força erro 400/422 removendo 1 item para validar DLQ
                payload_envio = payload_janela[:-1]
            else:
                payload_envio = payload_janela

            ok, status, resposta = enviar_janela(args.url, payload_envio)
            if ok:
                print(f"[SENT_200] sala={args.sala} events={ids_janela} resp={resposta}")
            else:
                registrar_dlq(resposta, status, {"leituras": payload_envio}, ids_janela)
                print(f"[DLQ] sala={args.sala} status={status} events={ids_janela}")
            ids_janela.clear()

if __name__ == "__main__":
    main()