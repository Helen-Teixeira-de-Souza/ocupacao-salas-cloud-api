# ocupacao-salas-cloud-api

**ID:** 3103

## Sobre o projeto
API em FastAPI para previsão de ocupação de salas a partir de janelas de leituras ambientais, conteinerizada com Docker e integrada a um simulador IoT com SQLite, retries e Dead Letter Queue (DLQ).

## Estrutura do repositório

* .github/workflows/ci.yml — pipeline de CI
* app/ — FastAPI (/health, /prever) e validação Pydantic
* artifacts/ — artefato do modelo
* Dockerfile — build multi-stage com execução em usuário não-root (UID 10001).
* docker-compose.yml — orquestração local do serviço ocupacao-salas-api na porta 8000.
* simulador_iot.py — simulador IoT em Python com janela de 6 leituras, deduplicação em SQLite e registro de falhas em dlq.jsonl.

## Endpoint do POST /prever

O endpoint exige um objeto JSON contendo leituras com exatamente 6 objetos. Cada leitura deve conter:

* timestamp (string)
* temperatura_c (número)
* umidade_pct (número)
* luminosidade_lux (número)
* movimento (inteiro, 0 ou 1)

## Simulador IoT

* Gera um event_id por sala + timestamp e salva em estado.db.
* Acumula 6 leituras antes de chamar POST /prever.
* Faz novas tentativas em erros 5xx ou falhas temporárias, e envia erros 4xx ou tentativas esgotadas para dlq.jsonl.
