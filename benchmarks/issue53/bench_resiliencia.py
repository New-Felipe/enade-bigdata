"""Experimentos reais de Resiliência, Recuperação, DLQ e Idempotência (Etapa E — Issue #53).

Executa falhas controladas EXCLUSIVAMENTE sobre o consumidor experimental e o container
isolado `bench53-elasticsearch`, preservando integralmente todos os containers persistentes.
"""

import json
import subprocess
import sys
import time
from typing import Any

from elasticsearch import Elasticsearch
from kafka import KafkaConsumer, KafkaProducer

from benchmarks.issue53.bench_ingestao_lag import (
    coletar_lag_real,
    garantir_topico_kafka,
    publicar_documentos_kafka,
    recriar_indice_experimental,
)
from benchmarks.issue53.config import ConfiguracaoBenchmark, RAIZ_PROJETO
from benchmarks.issue53.gerador_dados import gerar_lote_canonico, gerar_mensagens_invalidas


def _iniciar_worker(
    cfg: ConfiguracaoBenchmark,
    *,
    topico: str,
    dlq: str,
    group_id: str,
    delay_ms: float = 15.0,
    idle_timeout_ms: int = 12000,
) -> subprocess.Popen:
    cmd = [
        sys.executable,
        "-m",
        "benchmarks.issue53.worker_consumidor",
        "--bootstrap",
        cfg.kafka_bootstrap,
        "--topic",
        topico,
        "--dlq-topic",
        dlq,
        "--group-id",
        group_id,
        "--es-url",
        cfg.es_url,
        "--es-index",
        "enade-questoes",
        "--idle-timeout-ms",
        str(idle_timeout_ms),
        "--delay-ms",
        str(delay_ms),
    ]
    return subprocess.Popen(
        cmd,
        cwd=str(RAIZ_PROJETO),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def _contar_mensagens_topico(bootstrap: str, topico: str) -> int:
    cons = KafkaConsumer(
        topico,
        bootstrap_servers=bootstrap,
        auto_offset_reset="earliest",
        enable_auto_commit=False,
        consumer_timeout_ms=2000,
    )
    try:
        return sum(1 for _ in cons)
    finally:
        cons.close()


def executar_experimento_resiliencia(
    cfg: ConfiguracaoBenchmark,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Executa interrupção controlada do consumidor, DLQ, idempotência e pausa temporária no ES isolado."""
    es = Elasticsearch(cfg.es_url, request_timeout=10.0)
    sufixo = f"{cfg.run_id}-resil"
    topico = f"enade-b53-{sufixo}"
    dlq = f"enade-b53-dlq-{sufixo}"
    group_id = f"enade-b53-grp-{sufixo}"
    garantir_topico_kafka(cfg.kafka_bootstrap, topico, particoes=cfg.particoes_kafka)
    garantir_topico_kafka(cfg.kafka_bootstrap, dlq, particoes=1)
    recriar_indice_experimental(es, "enade-questoes")

    docs_fase1 = gerar_lote_canonico(100, numero_inicial=101, validar=True)
    docs_fase2 = gerar_lote_canonico(100, numero_inicial=201, validar=True)
    msgs_invalidas = gerar_mensagens_invalidas(5, 5)  # 5 JSON inválido + 5 schema inválido

    timeline: list[dict[str, Any]] = []
    t0 = time.perf_counter()

    def _registrar(fase: str) -> dict[str, Any]:
        snap = coletar_lag_real(cfg.kafka_bootstrap, topico, group_id, cfg.particoes_kafka)
        try:
            es.indices.refresh(index="enade-questoes")
            idx_count = int(es.count(index="enade-questoes").body["count"])
        except Exception:
            idx_count = -1
        ponto = {
            "tempo_s": round(time.perf_counter() - t0, 3),
            "fase": fase,
            "offset_produzido": snap["offset_produzido_total"],
            "offset_confirmado": snap["offset_confirmado_total"],
            "consumer_lag": snap["lag_total"],
            "documentos_indexados": idx_count,
        }
        timeline.append(ponto)
        return ponto

    worker1 = _iniciar_worker(cfg, topico=topico, dlq=dlq, group_id=group_id, delay_ms=20.0, idle_timeout_ms=15000)
    try:
        time.sleep(1.5)
        # Fase 1: publica 100 docs válidos e confirma consumo parcial
        publicar_documentos_kafka(cfg.kafka_bootstrap, topico, docs_fase1)
        for _ in range(15):
            p = _registrar("processamento_inicial")
            if p["offset_confirmado"] >= 30:
                break
            time.sleep(0.3)

        # Fase 2: interrompe SOMENTE o consumidor experimental
        t_interrupcao = time.perf_counter() - t0
        worker1.kill()
        worker1.wait(timeout=10)
        _registrar("consumidor_interrompido")

        # Continua publicando +100 docs válidos e +10 mensagens inválidas durante indisponibilidade
        publicar_documentos_kafka(cfg.kafka_bootstrap, topico, docs_fase2)
        prod_inv = KafkaProducer(bootstrap_servers=cfg.kafka_bootstrap, acks="all")
        try:
            for k, v in msgs_invalidas:
                prod_inv.send(topico, key=k, value=v).get(timeout=15)
            prod_inv.flush(timeout=15)
        finally:
            prod_inv.close()

        for _ in range(6):
            _registrar("indisponibilidade_acumulo_lag")
            time.sleep(0.5)

        ponto_max_lag = max(timeline, key=lambda x: x["consumer_lag"])
        lag_maximo = int(ponto_max_lag["consumer_lag"])

        # Fase 3: reinicia consumidor experimental e mede recuperação até lag == 0
        t_reinicio = time.perf_counter() - t0
        duracao_indisponibilidade_s = round(t_reinicio - t_interrupcao, 3)
        worker2 = _iniciar_worker(cfg, topico=topico, dlq=dlq, group_id=group_id, delay_ms=5.0, idle_timeout_ms=5000)
        try:
            while worker2.poll() is None:
                p = _registrar("recuperacao")
                if p["consumer_lag"] == 0 and p["offset_confirmado"] >= 210:
                    break
                time.sleep(0.3)
            worker2.wait(timeout=90)
            if worker2.returncode != 0:
                raise RuntimeError(f"Worker recuperacao falhou: {worker2.stderr.read()}")
        finally:
            if worker2.poll() is None:
                worker2.terminate()

        t_recuperado = time.perf_counter() - t0
        tempo_recuperacao_s = round(t_recuperado - t_reinicio, 3)
        ponto_pos_rec = _registrar("recuperacao_concluida")
        dlq_count = _contar_mensagens_topico(cfg.kafka_bootstrap, dlq)

        # Fase 4: Teste explícito de idempotência (reprocessa 50 docs já indexados)
        docs_replay = docs_fase1[:50]
        publicar_documentos_kafka(cfg.kafka_bootstrap, topico, docs_replay)
        worker3 = _iniciar_worker(cfg, topico=topico, dlq=dlq, group_id=group_id, delay_ms=0.0, idle_timeout_ms=4000)
        try:
            worker3.wait(timeout=60)
            if worker3.returncode != 0:
                raise RuntimeError(f"Worker idempotencia falhou: {worker3.stderr.read()}")
        finally:
            if worker3.poll() is None:
                worker3.terminate()
        ponto_pos_replay = _registrar("pos_reprocessamento_idempotente")

        # Fase 5: Falha temporária controlada do Elasticsearch ISOLADO (bench53-elasticsearch)
        docs_es_falha = gerar_lote_canonico(10, numero_inicial=301, validar=True)
        subprocess.run(["docker", "stop", "bench53-elasticsearch"], check=True, capture_output=True)
        es_falha_detectada = False
        try:
            publicar_documentos_kafka(cfg.kafka_bootstrap, topico, docs_es_falha)
            worker4 = _iniciar_worker(cfg, topico=topico, dlq=dlq, group_id=group_id, delay_ms=0.0, idle_timeout_ms=4000)
            try:
                worker4.wait(timeout=30)
                es_falha_detectada = (worker4.returncode != 0)
            except subprocess.TimeoutExpired:
                worker4.kill()
                worker4.wait(timeout=5)
                es_falha_detectada = True
            p_es_pausado = _registrar("falha_temporaria_es_isolado")
        finally:
            subprocess.run(["docker", "start", "bench53-elasticsearch"], check=True, capture_output=True)
            for _ in range(40):
                try:
                    if es.ping():
                        break
                except Exception:
                    pass
                time.sleep(1.0)

        worker5 = _iniciar_worker(cfg, topico=topico, dlq=dlq, group_id=group_id, delay_ms=0.0, idle_timeout_ms=4000)
        try:
            worker5.wait(timeout=60)
            if worker5.returncode != 0:
                raise RuntimeError(f"Worker pos-ES falhou: {worker5.stderr.read()}")
        finally:
            if worker5.poll() is None:
                worker5.terminate()
        ponto_final = _registrar("recuperacao_pos_es")

        resumo = {
            "run_id": cfg.run_id,
            "instante_interrupcao_s": round(t_interrupcao, 3),
            "duracao_indisponibilidade_s": duracao_indisponibilidade_s,
            "lag_maximo_observado": lag_maximo,
            "tempo_recuperacao_s": tempo_recuperacao_s,
            "mensagens_validas_esperadas_fase1_2": 200,
            "documentos_indexados_pos_recuperacao": ponto_pos_rec["documentos_indexados"],
            "mensagens_invalidas_enviadas": 10,
            "mensagens_na_dlq": dlq_count,
            "reprocessamento_enviado": 50,
            "documentos_pos_reprocessamento": ponto_pos_replay["documentos_indexados"],
            "duplicacoes_indevidas": max(0, ponto_pos_replay["documentos_indexados"] - 200),
            "falha_temporaria_es_preservou_offsets": bool(
                es_falha_detectada and p_es_pausado["consumer_lag"] == 10
            ),
            "documentos_finais_pos_recuperacao_es": ponto_final["documentos_indexados"],
            "perdas_de_dados": max(0, 210 - ponto_final["documentos_indexados"]),
            "lag_final": ponto_final["consumer_lag"],
            "semantica_observada": "entrega pelo menos uma vez (at-least-once) com escrita idempotente por _id deterministico",
        }
    finally:
        if worker1.poll() is None:
            worker1.kill()
        es.close()

    return resumo, timeline
