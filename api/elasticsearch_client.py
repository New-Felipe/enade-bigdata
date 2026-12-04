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
    """Instancia o cliente oficial do Elasticsearch com suporte opcional a TLS e autenticação."""
    cfg = config or carregar_configuracoes()
    autenticacao = (
        "api_key"
        if cfg.elasticsearch_api_key
        else ("basic_auth" if cfg.elasticsearch_username else "none")
    )
    logger.info(
        "Inicializando cliente Elasticsearch | url=%s auth=%s verify_certs=%s timeout=%.2fs max_retries=%d retry_on_timeout=%s",
        sanitizar_url(cfg.elasticsearch_url),
        autenticacao,
        cfg.elasticsearch_verify_certs,
        cfg.elasticsearch_request_timeout,
        cfg.elasticsearch_max_retries,
        cfg.elasticsearch_retry_on_timeout,
    )
    kwargs: dict[str, Any] = {
        "request_timeout": cfg.elasticsearch_request_timeout,
        "max_retries": cfg.elasticsearch_max_retries,
        "retry_on_timeout": cfg.elasticsearch_retry_on_timeout,
    }
    if cfg.elasticsearch_url.lower().startswith("https://"):
        kwargs["verify_certs"] = cfg.elasticsearch_verify_certs
        if cfg.elasticsearch_ca_certs:
            kwargs["ca_certs"] = cfg.elasticsearch_ca_certs

    if cfg.elasticsearch_api_key:
        kwargs["api_key"] = cfg.elasticsearch_api_key
    elif cfg.elasticsearch_username and cfg.elasticsearch_password:
        kwargs["basic_auth"] = (
            cfg.elasticsearch_username,
            cfg.elasticsearch_password,
        )

    return Elasticsearch(cfg.elasticsearch_url, **kwargs)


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
