"""Worker consumidor Kafka experimental isolado para benchmarks e teste de resiliência da Issue #53.

Utiliza diretamente as funções reais de validação, DLQ, indexação e confirmação de
offsets do projeto (`scripts/validar_modelo.py`, `consumer/dlq.py`, `consumer/indexacao.py`,
`consumer/consumir_questoes.py`), apontando exclusivamente para tópicos/índices/serviços
experimentais parametrizados via CLI.
"""

import argparse
import json
import logging
import signal
import sys
import time

from elasticsearch import Elasticsearch
from kafka import KafkaConsumer, KafkaProducer

from benchmarks.issue53.gerador_dados import carregar_validador_canonico
from consumer.consumir_questoes import confirmar_mensagem
import consumer.dlq as modulo_dlq
from consumer.dlq import enviar_para_dlq
from consumer.indexacao import indexar_questao
from scripts.validar_modelo import validar_documento

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | bench53.worker | %(message)s",
)
logging.getLogger("kafka").setLevel(logging.WARNING)
logging.getLogger("elastic_transport").setLevel(logging.WARNING)
logger = logging.getLogger("bench53.worker")

_PARAR = False


def _tratar_sinal(_signum, _frame):
    global _PARAR
    _PARAR = True


def main() -> int:
    parser = argparse.ArgumentParser(description="Consumidor experimental isolado da Issue #53.")
    parser.add_argument("--bootstrap", required=True)
    parser.add_argument("--topic", required=True)
    parser.add_argument("--dlq-topic", required=True)
    parser.add_argument("--group-id", required=True)
    parser.add_argument("--es-url", required=True)
    parser.add_argument("--es-index", default="enade-questoes")
    parser.add_argument("--idle-timeout-ms", type=int, default=4000)
    parser.add_argument("--delay-ms", type=float, default=0.0)
    parser.add_argument("--max-messages", type=int, default=0)
    args = parser.parse_args()

    signal.signal(signal.SIGTERM, _tratar_sinal)
    signal.signal(signal.SIGINT, _tratar_sinal)
    modulo_dlq.TOPICO_DLQ = args.dlq_topic

    validador = carregar_validador_canonico()
    consumidor = KafkaConsumer(
        args.topic,
        bootstrap_servers=args.bootstrap,
        group_id=args.group_id,
        auto_offset_reset="earliest",
        enable_auto_commit=False,
        consumer_timeout_ms=args.idle_timeout_ms,
        session_timeout_ms=10000,
        heartbeat_interval_ms=3000,
    )
    produtor_dlq = KafkaProducer(
        bootstrap_servers=args.bootstrap,
        acks="all",
        retries=3,
    )
    cliente_es = Elasticsearch(args.es_url, request_timeout=5.0, max_retries=0)

    processadas = 0
    indexadas = 0
    dlq_enviadas = 0

    try:
        for mensagem in consumidor:
            if _PARAR:
                break
            if args.delay_ms > 0:
                time.sleep(args.delay_ms / 1000.0)

            if mensagem.value is None:
                enviar_para_dlq(produtor_dlq, mensagem, "Payload ausente (value=None)")
                confirmar_mensagem(consumidor, mensagem)
                dlq_enviadas += 1
                processadas += 1
                continue

            try:
                questao = json.loads(mensagem.value.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as erro:
                enviar_para_dlq(produtor_dlq, mensagem, str(erro))
                confirmar_mensagem(consumidor, mensagem)
                dlq_enviadas += 1
                processadas += 1
                continue

            erros = validar_documento(validador, questao)
            if erros:
                enviar_para_dlq(produtor_dlq, mensagem, "; ".join(erros))
                confirmar_mensagem(consumidor, mensagem)
                dlq_enviadas += 1
                processadas += 1
                continue

            indexar_questao(cliente_es, questao)
            confirmar_mensagem(consumidor, mensagem)
            indexadas += 1
            processadas += 1

            if args.max_messages > 0 and processadas >= args.max_messages:
                break
    finally:
        consumidor.close()
        produtor_dlq.close()
        cliente_es.close()

    print(
        json.dumps(
            {
                "processadas": processadas,
                "indexadas": indexadas,
                "dlq": dlq_enviadas,
            }
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
