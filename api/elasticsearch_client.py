"""Gerenciamento do cliente Elasticsearch utilizado pela API REST."""

import logging
from typing import Any

from elasticsearch import Elasticsearch
from fastapi import Request

from api.config import ConfiguracoesAPI, carregar_configuracoes, sanitizar_url

logger = logging.getLogger(__name__)


def criar_cliente_elasticsearch(
    config: ConfiguracoesAPI | None = None,
) -> Elasticsearch:
    """Instancia o cliente oficial do Elasticsearch com timeout e retentativas controlados."""
    cfg = config or carregar_configuracoes()
    logger.info(
        "Inicializando cliente Elasticsearch | url=%s timeout=%.2fs max_retries=%d retry_on_timeout=%s",
        sanitizar_url(cfg.elasticsearch_url),
        cfg.elasticsearch_request_timeout,
        cfg.elasticsearch_max_retries,
        cfg.elasticsearch_retry_on_timeout,
    )
    return Elasticsearch(
        cfg.elasticsearch_url,
        request_timeout=cfg.elasticsearch_request_timeout,
        max_retries=cfg.elasticsearch_max_retries,
        retry_on_timeout=cfg.elasticsearch_retry_on_timeout,
    )


def encerrar_cliente_elasticsearch(cliente: Any) -> None:
    """Encerra conexões abertas do cliente Elasticsearch de forma segura."""
    if cliente is None:
        return

    try:
        cliente.close()
        logger.info("Cliente Elasticsearch encerrado.")
    except Exception:
        logger.exception("Falha ao encerrar o cliente Elasticsearch.")


def obter_cliente_elasticsearch(request: Request) -> Any:
    """Dependência FastAPI que retorna o cliente Elasticsearch associado à aplicação."""
    cliente = getattr(request.app.state, "es_client", None)
    if cliente is None:
        config = getattr(request.app.state, "config", None)
        cliente = criar_cliente_elasticsearch(config)
        request.app.state.es_client = cliente
        request.app.state.es_client_gerenciado = True
    return cliente
