import json
import os
import sys
import logging
from pathlib import Path

from jsonschema import Draft202012Validator
from kafka import (
    KafkaConsumer,
    KafkaProducer,
    OffsetAndMetadata,
    TopicPartition,
)

RAIZ_PROJETO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ_PROJETO))

from scripts.validar_modelo import validar_documento
from consumer.dlq import enviar_para_dlq
from consumer.indexacao import indexar_questao
from elasticsearch import Elasticsearch

TOPICO = "enade-questoes"
SERVIDOR_KAFKA = "localhost:29092"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)

logging.getLogger("kafka").setLevel(logging.WARNING)

logger = logging.getLogger(__name__)

CAMINHO_SCHEMA = (
    RAIZ_PROJETO / "docs" / "schemas" / "questao.schema.json"
)


def confirmar_mensagem(consumidor, mensagem):
    particao = TopicPartition(
        mensagem.topic,
        mensagem.partition,
    )

    proximo_offset = mensagem.offset + 1

    try:
        consumidor.commit(
            offsets={
                particao: OffsetAndMetadata(
                    proximo_offset,
                    "",
                )
            }
        )
    except Exception:
        logger.exception(
            "Falha ao confirmar offset | topico=%s particao=%s offset=%s proximo_offset=%s",
            mensagem.topic,
            mensagem.partition,
            mensagem.offset,
            proximo_offset,
        )
        raise


def _publicar_na_dlq(produtor_dlq, mensagem, motivo):
    try:
        return enviar_para_dlq(produtor_dlq, mensagem, motivo)
    except Exception:
        logger.exception(
            "Falha ao publicar mensagem na DLQ | topico=%s particao=%s offset=%s",
            mensagem.topic,
            mensagem.partition,
            mensagem.offset,
        )
        raise


def _encerrar_recurso(nome, recurso):
    if recurso is None:
        return None

    try:
        recurso.close()
        return None
    except Exception as erro:
        logger.exception("Falha ao encerrar %s.", nome)
        return erro


def _carregar_opcoes_kafka_seguranca():
    protocolo = (os.getenv("KAFKA_SECURITY_PROTOCOL") or "").strip().upper()
    if not protocolo or protocolo == "PLAINTEXT":
        return {}
    opcoes = {"security_protocol": protocolo}
    mecanismo = (os.getenv("KAFKA_SASL_MECHANISM") or "").strip().upper()
    if mecanismo:
        opcoes["sasl_mechanism"] = mecanismo
    if mecanismo == "GSSAPI":
        opcoes["sasl_kerberos_service_name"] = (
            os.getenv("KAFKA_SASL_KERBEROS_SERVICE_NAME", "kafka").strip()
            or "kafka"
        )
        dominio = (os.getenv("KAFKA_SASL_KERBEROS_DOMAIN_NAME") or "").strip()
        if dominio:
            opcoes["sasl_kerberos_domain_name"] = dominio
    cafile = (os.getenv("KAFKA_SSL_CAFILE") or "").strip()
    if cafile:
        opcoes["ssl_cafile"] = cafile
    return opcoes


def _ler_booleano_env(nome_var, padrao=True):
    bruto = os.getenv(nome_var)
    if bruto is None or not bruto.strip():
        return padrao
    norm = bruto.strip().lower()
    if norm in {"1", "true", "sim", "yes", "on"}:
        return True
    if norm in {"0", "false", "nao", "não", "no", "off"}:
        return False
    raise ValueError(f"Variável de ambiente {nome_var} deve ser booleano válido (true/false).")


def _carregar_opcoes_elasticsearch():
    url = (os.getenv("ELASTICSEARCH_URL") or "").strip() or "http://localhost:9200"
    kwargs = {"request_timeout": 30}
    if url.lower().startswith("https://"):
        kwargs["verify_certs"] = _ler_booleano_env("ELASTICSEARCH_VERIFY_CERTS", True)
        ca_certs = (os.getenv("ELASTICSEARCH_CA_CERTS") or "").strip()
        if ca_certs:
            kwargs["ca_certs"] = ca_certs
    api_key = (os.getenv("ELASTICSEARCH_API_KEY") or "").strip()
    usuario = (os.getenv("ELASTICSEARCH_USERNAME") or "").strip()
    senha = os.getenv("ELASTICSEARCH_PASSWORD") or ""
    if (usuario and not senha) or (senha and not usuario):
        raise ValueError(
            "ELASTICSEARCH_USERNAME e ELASTICSEARCH_PASSWORD devem ser informados em conjunto."
        )
    if api_key:
        kwargs["api_key"] = api_key
    elif usuario and senha:
        kwargs["basic_auth"] = (usuario, senha)
    return url, kwargs


def main():
    schema = json.loads(CAMINHO_SCHEMA.read_text(encoding="utf-8"))
    validador = Draft202012Validator(schema)

    consumidor = None
    produtor_dlq = None
    cliente_es = None
    erro_original = None

    try:
        servidor_kafka = (
            os.getenv("KAFKA_BOOTSTRAP_SERVERS") or ""
        ).strip() or SERVIDOR_KAFKA
        topico_principal = (os.getenv("KAFKA_TOPICO") or "").strip() or TOPICO
        grupo_consumo = (os.getenv("KAFKA_GROUP_ID") or "").strip() or "enade-validacao"
        timeout_ms_raw = (os.getenv("KAFKA_CONSUMER_TIMEOUT_MS") or "").strip()
        timeout_ms = int(timeout_ms_raw) if timeout_ms_raw else 30000
        opcoes_kafka = _carregar_opcoes_kafka_seguranca()

        consumidor = KafkaConsumer(
            topico_principal,
            bootstrap_servers=servidor_kafka,
            group_id=grupo_consumo,
            auto_offset_reset="earliest",
            enable_auto_commit=False,
            consumer_timeout_ms=timeout_ms,
            **opcoes_kafka,
        )

        produtor_dlq = KafkaProducer(
            bootstrap_servers=servidor_kafka,
            acks="all",
            retries=3,
            **opcoes_kafka,
        )

        es_url, es_kwargs = _carregar_opcoes_elasticsearch()
        cliente_es = Elasticsearch(es_url, **es_kwargs)

        logger.info("Consumidor iniciado. Topico: %s", TOPICO)

        for mensagem in consumidor:
            if mensagem.value is None:
                motivo = "Payload ausente (value=None)"
                logger.warning(
                    "Mensagem com payload ausente | topico=%s particao=%s offset=%s",
                    mensagem.topic,
                    mensagem.partition,
                    mensagem.offset,
                )

                _publicar_na_dlq(produtor_dlq, mensagem, motivo)
                confirmar_mensagem(consumidor, mensagem)

                logger.info("Mensagem com payload ausente encaminhada a DLQ.")
                continue

            try:
                questao = json.loads(mensagem.value.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as erro:
                logger.warning(
                    "Mensagem invalida: %s | particao=%s offset=%s",
                    erro,
                    mensagem.partition,
                    mensagem.offset,
                )

                _publicar_na_dlq(produtor_dlq, mensagem, str(erro))
                confirmar_mensagem(consumidor, mensagem)

                logger.info("Mensagem encaminhada a DLQ.")
                continue

            try:
                erros = validar_documento(validador, questao)
            except Exception:
                logger.exception(
                    "Falha inesperada na validacao da mensagem | topico=%s particao=%s offset=%s",
                    mensagem.topic,
                    mensagem.partition,
                    mensagem.offset,
                )
                raise

            if erros:
                logger.warning(
                    "Questao rejeitada: %s",
                    "; ".join(erros),
                )

                _publicar_na_dlq(
                    produtor_dlq,
                    mensagem,
                    "; ".join(erros),
                )
                confirmar_mensagem(consumidor, mensagem)

                logger.info("Questao invalida encaminhada a DLQ.")
                continue

            try:
                resposta = indexar_questao(cliente_es, questao)
            except Exception:
                logger.exception(
                    "Falha ao indexar questao: id=%s particao=%s offset=%s",
                    questao["id"],
                    mensagem.partition,
                    mensagem.offset,
                )
                raise

            logger.info(
                "Questao indexada: id=%s resultado=%s "
                "particao=%s offset=%s",
                questao["id"],
                resposta["result"],
                mensagem.partition,
                mensagem.offset,
            )

            confirmar_mensagem(consumidor, mensagem)

            if (os.getenv("REDIS_INVALIDAR_NO_CONSUMO") or "").strip().lower() in {
                "1",
                "true",
                "sim",
                "yes",
                "on",
            }:
                try:
                    from api.cache import invalidar_cache_apos_indexacao

                    invalidar_cache_apos_indexacao(questao["id"])
                except Exception as erro_cache:
                    logger.warning(
                        "Invalidacao opcional de cache Redis ignorada: %s",
                        type(erro_cache).__name__,
                    )

    except Exception as erro:
        erro_original = erro
        raise

    finally:
        erro_consumidor = _encerrar_recurso(
            "consumidor Kafka", consumidor
        )
        erro_produtor = _encerrar_recurso(
            "produtor DLQ", produtor_dlq
        )
        erro_elasticsearch = _encerrar_recurso(
            "cliente Elasticsearch", cliente_es
        )

        logger.info("Conexoes do consumidor encerradas.")

        if erro_original is None:
            erro_fechamento = (
                erro_consumidor
                or erro_produtor
                or erro_elasticsearch
            )

            if erro_fechamento is not None:
                raise erro_fechamento


if __name__ == "__main__":
    main()
