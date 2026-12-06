"""Benchmarks reais de Throughput de Ingestão (Etapa B) e Consumer Lag Kafka (Etapa C)."""

import json
import logging
from pathlib import Path
import subprocess
import sys
import threading
import time
from typing import Any

from elasticsearch import Elasticsearch
from kafka import KafkaAdminClient, KafkaConsumer, KafkaProducer, TopicPartition
from kafka.admin import NewTopic
from kafka.errors import TopicAlreadyExistsError

from benchmarks.issue53.config import ConfiguracaoBenchmark, RAIZ_PROJETO
from benchmarks.issue53.estatisticas import calcular_lag_total, calcular_throughput
from benchmarks.issue53.gerador_dados import gerar_lote_canonico

logger = logging.getLogger("bench53.ingestao")
CAMINHO_MAPPING = RAIZ_PROJETO / "docs" / "elasticsearch" / "indice-questoes.json"


def garantir_topico_kafka(
    bootstrap: str,
    nome_topico: str,
    *,
    particoes: int = 3,
) -> None:
    admin = KafkaAdminClient(bootstrap_servers=bootstrap, request_timeout_ms=10000)
    try:
        try:
            admin.create_topics([NewTopic(name=nome_topico, num_partitions=particoes, replication_factor=1)])
        except TopicAlreadyExistsError:
            pass
    finally:
        admin.close()


def recriar_indice_experimental(es: Elasticsearch, indice: str = "enade-questoes") -> None:
    """Recria o índice exclusivamente na instância experimental bench53-elasticsearch."""
    if es.indices.exists(index=indice):
        es.indices.delete(index=indice)
    mapping = json.loads(CAMINHO_MAPPING.read_text(encoding="utf-8"))
    es.indices.create(index=indice, **mapping)


def coletar_lag_real(
    bootstrap: str,
    topico: str,
    group_id: str,
    particoes: int,
) -> dict[str, Any]:
    """Lê offsets reais de fim de partição e offsets confirmados do grupo no Kafka."""
    tps = [TopicPartition(topico, p) for p in range(particoes)]
    consumidor_meta = KafkaConsumer(bootstrap_servers=bootstrap, request_timeout_ms=10000)
    admin = KafkaAdminClient(bootstrap_servers=bootstrap, request_timeout_ms=10000)
    try:
        end_map_raw = consumidor_meta.end_offsets(tps)
        offsets_fim = {tp.partition: int(off) for tp, off in end_map_raw.items()}

        grupos_raw = admin.list_group_offsets(group_id)
        committed_raw = grupos_raw.get(group_id, {}) if isinstance(grupos_raw, dict) else {}
        offsets_confirmados: dict[int, int] = {}
        for tp in tps:
            meta = committed_raw.get(tp)
            offsets_confirmados[tp.partition] = int(meta.offset) if meta is not None and meta.offset >= 0 else 0

        lag_part, lag_total = calcular_lag_total(offsets_fim, offsets_confirmados)
        return {
            "offset_produzido_total": sum(offsets_fim.values()),
            "offset_confirmado_total": sum(offsets_confirmados.values()),
            "lag_total": lag_total,
            "lag_por_particao": lag_part,
        }
    finally:
        consumidor_meta.close()
        admin.close()


def publicar_documentos_kafka(
    bootstrap: str,
    topico: str,
    documentos: list[dict[str, Any]],
    *,
    delay_entre_msgs_s: float = 0.0,
) -> tuple[int, int, float]:
    """Publica documentos canônicos no Kafka e retorna `(publicados, erros, duracao_s)`."""
    produtor = KafkaProducer(bootstrap_servers=bootstrap, acks="all", retries=3)
    publicados = 0
    erros = 0
    futuros = []
    t0 = time.perf_counter()
    try:
        for doc in documentos:
            try:
                fut = produtor.send(
                    topico,
                    key=doc["id"].encode("utf-8"),
                    value=json.dumps(doc, ensure_ascii=False).encode("utf-8"),
                )
                futuros.append(fut)
                if delay_entre_msgs_s > 0:
                    time.sleep(delay_entre_msgs_s)
            except Exception:
                erros += 1
        produtor.flush(timeout=30)
        for fut in futuros:
            try:
                fut.get(timeout=30)
                publicados += 1
            except Exception:
                erros += 1
    finally:
        produtor.close()
    duracao_s = time.perf_counter() - t0
    return publicados, erros, duracao_s


def _executar_worker_consumidor(
    cfg: ConfiguracaoBenchmark,
    *,
    topico: str,
    dlq_topico: str,
    group_id: str,
    es_index: str = "enade-questoes",
    idle_timeout_ms: int = 3500,
    delay_ms: float = 0.0,
    max_messages: int = 0,
) -> tuple[dict[str, int], float]:
    cmd = [
        sys.executable,
        "-m",
        "benchmarks.issue53.worker_consumidor",
        "--bootstrap",
        cfg.kafka_bootstrap,
        "--topic",
        topico,
        "--dlq-topic",
        dlq_topico,
        "--group-id",
        group_id,
        "--es-url",
        cfg.es_url,
        "--es-index",
        es_index,
        "--idle-timeout-ms",
        str(idle_timeout_ms),
        "--delay-ms",
        str(delay_ms),
        "--max-messages",
        str(max_messages),
    ]
    t0 = time.perf_counter()
    proc = subprocess.run(
        cmd,
        cwd=str(RAIZ_PROJETO),
        capture_output=True,
        text=True,
        timeout=180,
        check=True,
    )
    duracao_s = time.perf_counter() - t0
    linhas = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    resumo = json.loads(linhas[-1])
    return resumo, duracao_s


def executar_benchmark_ingestao_e_lag(
    cfg: ConfiguracaoBenchmark,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Executa Etapa B (50, 200, 500 docs × repetições) e Etapa C (séries temporais de lag)."""
    es = Elasticsearch(cfg.es_url, request_timeout=10.0)
    resultados_throughput: list[dict[str, Any]] = []
    series_lag: list[dict[str, Any]] = []

    try:
        # Etapa B: Throughput por volume (repetições controladas)
        for volume in cfg.volumes:
            docs = gerar_lote_canonico(volume, numero_inicial=101, validar=True)
            for rep in range(1, cfg.repeticoes + 1):
                sufixo = f"{cfg.run_id}-v{volume}-r{rep}"
                topico = f"enade-b53-tp-{sufixo}"
                dlq = f"enade-b53-dlq-{sufixo}"
                group_id = f"enade-b53-grp-{sufixo}"

                garantir_topico_kafka(cfg.kafka_bootstrap, topico, particoes=cfg.particoes_kafka)
                garantir_topico_kafka(cfg.kafka_bootstrap, dlq, particoes=1)
                recriar_indice_experimental(es, "enade-questoes")

                t_e2e_inicio = time.perf_counter()
                publicados, erros_pub, dur_pub_s = publicar_documentos_kafka(
                    cfg.kafka_bootstrap, topico, docs
                )

                resumo_cons, dur_cons_s = _executar_worker_consumidor(
                    cfg,
                    topico=topico,
                    dlq_topico=dlq,
                    group_id=group_id,
                    max_messages=volume,
                    idle_timeout_ms=10000,
                )

                # Separação explícita entre escrita confirmada e visibilidade em busca (_refresh)
                t_ref0 = time.perf_counter()
                es.indices.refresh(index="enade-questoes")
                contagem_visivel = int(es.count(index="enade-questoes").body["count"])
                dur_refresh_s = time.perf_counter() - t_ref0
                dur_e2e_s = time.perf_counter() - t_e2e_inicio

                resultados_throughput.append(
                    {
                        "run_id": cfg.run_id,
                        "volume": volume,
                        "repeticao": rep,
                        "enviados": volume,
                        "publicados": publicados,
                        "consumidos": resumo_cons["processadas"],
                        "indexados": resumo_cons["indexadas"],
                        "visiveis_busca": contagem_visivel,
                        "rejeitados_dlq": resumo_cons["dlq"],
                        "erros": erros_pub + max(0, volume - contagem_visivel),
                        "duracao_publicacao_s": round(dur_pub_s, 4),
                        "duracao_consumo_s": round(dur_cons_s, 4),
                        "duracao_refresh_s": round(dur_refresh_s, 4),
                        "duracao_e2e_s": round(dur_e2e_s, 4),
                        "throughput_produtor_docs_s": round(calcular_throughput(publicados, dur_pub_s), 2),
                        "throughput_consumidor_docs_s": round(calcular_throughput(resumo_cons["indexadas"], dur_cons_s), 2),
                        "throughput_e2e_docs_s": round(calcular_throughput(contagem_visivel, dur_e2e_s), 2),
                    }
                )

        # Etapa C: Evolução temporal de Consumer Lag em dois cenários reais
        for nome_cenario, qtd_docs, delay_prod_s, delay_cons_ms in (
            ("consumidor_acompanhando", 100, 0.03, 5.0),
            ("producao_mais_rapida_que_consumo", 150, 0.0, 25.0),
        ):
            sufixo = f"{cfg.run_id}-lag-{nome_cenario}"
            topico = f"enade-b53-{sufixo}"
            dlq = f"enade-b53-dlq-{sufixo}"
            group_id = f"enade-b53-grp-{sufixo}"
            garantir_topico_kafka(cfg.kafka_bootstrap, topico, particoes=cfg.particoes_kafka)
            garantir_topico_kafka(cfg.kafka_bootstrap, dlq, particoes=1)
            recriar_indice_experimental(es, "enade-questoes")
            docs = gerar_lote_canonico(qtd_docs, numero_inicial=101, validar=True)

            # Inicia consumidor em segundo plano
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
                "8000",
                "--delay-ms",
                str(delay_cons_ms),
                "--max-messages",
                str(qtd_docs),
            ]
            proc_cons = subprocess.Popen(
                cmd,
                cwd=str(RAIZ_PROJETO),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            time.sleep(1.5)  # aguarda join do consumidor ao grupo

            t0 = time.perf_counter()
            parar_coleta = threading.Event()

            def _amostrar_lag():
                while not parar_coleta.is_set():
                    try:
                        snap = coletar_lag_real(
                            cfg.kafka_bootstrap, topico, group_id, cfg.particoes_kafka
                        )
                        series_lag.append(
                            {
                                "cenario": nome_cenario,
                                "tempo_s": round(time.perf_counter() - t0, 3),
                                "offset_produzido": snap["offset_produzido_total"],
                                "offset_confirmado": snap["offset_confirmado_total"],
                                "consumer_lag": snap["lag_total"],
                                "lag_p0": snap["lag_por_particao"].get(0, 0),
                                "lag_p1": snap["lag_por_particao"].get(1, 0),
                                "lag_p2": snap["lag_por_particao"].get(2, 0),
                            }
                        )
                    except Exception:
                        pass
                    time.sleep(0.25)

            th = threading.Thread(target=_amostrar_lag, daemon=True)
            th.start()
            try:
                publicar_documentos_kafka(
                    cfg.kafka_bootstrap,
                    topico,
                    docs,
                    delay_entre_msgs_s=delay_prod_s,
                )
                proc_cons.wait(timeout=120)
                if proc_cons.returncode != 0:
                    raise RuntimeError(f"Worker lag falhou: {proc_cons.stderr.read()}")
                # Amostra final com lag zerado
                snap_final = coletar_lag_real(
                    cfg.kafka_bootstrap, topico, group_id, cfg.particoes_kafka
                )
                series_lag.append(
                    {
                        "cenario": nome_cenario,
                        "tempo_s": round(time.perf_counter() - t0, 3),
                        "offset_produzido": snap_final["offset_produzido_total"],
                        "offset_confirmado": snap_final["offset_confirmado_total"],
                        "consumer_lag": snap_final["lag_total"],
                        "lag_p0": snap_final["lag_por_particao"].get(0, 0),
                        "lag_p1": snap_final["lag_por_particao"].get(1, 0),
                        "lag_p2": snap_final["lag_por_particao"].get(2, 0),
                    }
                )
            finally:
                parar_coleta.set()
                th.join(timeout=5)
                if proc_cons.poll() is None:
                    proc_cons.terminate()
    finally:
        es.close()

    return resultados_throughput, series_lag
