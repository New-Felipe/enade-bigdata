import json
import logging
import os
from pathlib import Path

from kafka import KafkaProducer

TOPICO = "enade-questoes"
SERVIDOR_KAFKA = "localhost:29092"


def carregar_opcoes_kafka_seguranca():
    """Retorna opções opcionais de segurança SASL/GSSAPI (Kerberos) via ambiente."""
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

RAIZ_PROJETO = Path(__file__).resolve().parent.parent
ARQUIVO_QUESTAO = (
    RAIZ_PROJETO / "docs" / "exemplos" / "questao-objetiva.json"
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)

logging.getLogger("kafka").setLevel(logging.WARNING)

logger = logging.getLogger(__name__)


def extrair_id_questao(questao):
    if not isinstance(questao, dict):
        raise ValueError(
            "Documento JSON invalido: esperado um objeto JSON com campo 'id'."
        )

    id_questao = questao.get("id")
    if not isinstance(id_questao, str) or not id_questao.strip():
        raise ValueError(
            "Documento JSON invalido: campo 'id' ausente ou vazio."
        )

    return id_questao


def main():
    produtor = None
    id_questao = None
    arquivo_env = (os.getenv("QUESTAO_ARQUIVO") or "").strip()
    arquivo_questao = Path(arquivo_env) if arquivo_env else ARQUIVO_QUESTAO
    topico = (os.getenv("KAFKA_TOPICO") or "").strip() or TOPICO

    try:
        with arquivo_questao.open(encoding="utf-8") as arquivo:
            questao = json.load(arquivo)

        id_questao = extrair_id_questao(questao)

        servidor = (os.getenv("KAFKA_BOOTSTRAP_SERVERS") or "").strip() or SERVIDOR_KAFKA
        opcoes_seguranca = carregar_opcoes_kafka_seguranca()

        produtor = KafkaProducer(
            bootstrap_servers=servidor,
            acks="all",
            retries=3,
            **opcoes_seguranca,
        )

        resultado = produtor.send(
            topico,
            key=id_questao.encode("utf-8"),
            value=json.dumps(
                questao,
                ensure_ascii=False,
            ).encode("utf-8"),
        ).get(timeout=30)

        logger.info(
            "Questao publicada: id=%s topico=%s particao=%s offset=%s",
            id_questao,
            resultado.topic,
            resultado.partition,
            resultado.offset,
        )

    except Exception:
        logger.exception(
            "Falha ao publicar questao: id=%s arquivo=%s",
            id_questao or "<indisponivel>",
            arquivo_questao.name,
        )
        raise

    finally:
        if produtor is not None:
            produtor.close()
            logger.info("Conexao do produtor encerrada.")


if __name__ == "__main__":
    main()
