"""Ponto de entrada e fábrica da aplicação FastAPI do ENADE Big Data."""

from contextlib import asynccontextmanager
import copy
import logging
import os
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse

from api.auth.config import ConfiguracoesSeguranca, carregar_configuracoes_seguranca
from api.auth.ldap_client import AutenticadorLDAP
from api.auth.rate_limit import LimitadorTaxaLogin
from api.auth.routes import auth_router
from api.auth.tokens import GerenciadorJWT
from api.cache import CacheConsultas
from api.complemento_routes import complemento_router
from api.config import ConfiguracoesAPI, carregar_configuracoes
from api.elasticsearch_client import (
    criar_cliente_elasticsearch,
    encerrar_cliente_elasticsearch,
)
from api.redis_client import (
    ConfiguracoesRedis,
    carregar_configuracoes_redis,
    criar_cliente_redis,
    encerrar_cliente_redis,
)
from api.routes import router
from api.schemas import (
    EXEMPLO_QUESTAO_COM_IMAGENS,
    EXEMPLO_QUESTAO_DISCURSIVA,
    EXEMPLO_QUESTAO_OBJETIVA,
)
from api.sessoes import GerenciadorSessoesLista

logger = logging.getLogger(__name__)

MENSAGEM_ERRO_INTERNO = "Erro interno inesperado ao processar a requisição."


def criar_app(
    config: ConfiguracoesAPI | None = None,
    cliente_es: Any = None,
    security_config: ConfiguracoesSeguranca | None = None,
    ldap_authenticator: Any = None,
    jwt_manager: Any = None,
    login_rate_limiter: Any = None,
    redis_config: ConfiguracoesRedis | None = None,
    redis_client: Any = None,
    cache_consultas: CacheConsultas | None = None,
    sessoes_manager: GerenciadorSessoesLista | None = None,
) -> FastAPI:
    """Cria e configura a instância da aplicação FastAPI."""

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        # Fail-fast de segurança no startup: valida configurações obrigatórias
        # de JWT e LDAP antes de abrir conexões externas ou aceitar tráfego.
        sec_cfg = getattr(application.state, "security_config", None)
        if sec_cfg is None:
            sec_cfg = carregar_configuracoes_seguranca()
            application.state.security_config = sec_cfg

        if getattr(application.state, "jwt_manager", None) is None:
            application.state.jwt_manager = GerenciadorJWT(
                secret_key=sec_cfg.jwt_secret_key,
                issuer=sec_cfg.jwt_issuer,
                expire_seconds=sec_cfg.jwt_expire_seconds,
            )

        if getattr(application.state, "ldap_authenticator", None) is None:
            application.state.ldap_authenticator = AutenticadorLDAP(sec_cfg)

        if getattr(application.state, "login_rate_limiter", None) is None:
            application.state.login_rate_limiter = LimitadorTaxaLogin(
                max_tentativas=sec_cfg.login_max_attempts,
                janela_segundos=sec_cfg.login_window_seconds,
            )

        if getattr(application.state, "es_client", None) is None:
            cfg = getattr(application.state, "config", None) or carregar_configuracoes()
            application.state.config = cfg
            application.state.es_client = criar_cliente_elasticsearch(cfg)
            application.state.es_client_gerenciado = True

        rcfg = getattr(application.state, "redis_config", None)
        if rcfg is None:
            # Quando um mock ES é injetado em testes unitários sem Redis explícito
            # nem variáveis de ambiente Redis, evita tentativas lentas de socket local.
            if (
                cliente_es is not None
                and redis_client is None
                and not os.getenv("REDIS_URL")
                and not os.getenv("REDIS_HOST")
                and not os.getenv("REDIS_ENABLED")
            ):
                rcfg = ConfiguracoesRedis(enabled=False)
            else:
                rcfg = carregar_configuracoes_redis()
            application.state.redis_config = rcfg

        if getattr(application.state, "redis_client", None) is None and rcfg.enabled:
            application.state.redis_client = criar_cliente_redis(rcfg)
            application.state.redis_client_gerenciado = (
                application.state.redis_client is not None
            )

        if getattr(application.state, "cache_consultas", None) is None:
            application.state.cache_consultas = CacheConsultas(
                application.state.redis_client,
                rcfg,
            )

        if getattr(application.state, "sessoes_manager", None) is None:
            application.state.sessoes_manager = GerenciadorSessoesLista(
                application.state.redis_client,
                rcfg,
            )

        try:
            yield
        finally:
            if getattr(application.state, "es_client_gerenciado", False):
                encerrar_cliente_elasticsearch(application.state.es_client)
                application.state.es_client = None
                application.state.es_client_gerenciado = False
            if getattr(application.state, "redis_client_gerenciado", False):
                encerrar_cliente_redis(application.state.redis_client)
                application.state.redis_client = None
                application.state.redis_client_gerenciado = False

    application = FastAPI(
        title="ENADE Big Data API",
        version="0.2.0",
        description=(
            "API REST para consulta, recuperação e estatísticas de questões "
            "do ENADE indexadas no Elasticsearch, protegida por autenticação LDAP "
            "(TLS/StartTLS), tokens JWT assinados (Bearer) e autorização RBAC "
            "para perfis `estudante` e `professor`."
        ),
        lifespan=lifespan,
    )

    application.state.config = config
    application.state.es_client = cliente_es
    application.state.es_client_gerenciado = False
    application.state.security_config = security_config
    application.state.ldap_authenticator = ldap_authenticator
    application.state.jwt_manager = jwt_manager
    application.state.login_rate_limiter = login_rate_limiter
    application.state.redis_config = redis_config
    application.state.redis_client = redis_client
    application.state.redis_client_gerenciado = False
    application.state.cache_consultas = cache_consultas
    application.state.sessoes_manager = sessoes_manager

    @application.exception_handler(Exception)
    async def tratar_erro_interno(request: Request, exc: Exception) -> JSONResponse:
        logger.exception(
            "Erro interno inesperado ao processar %s %s",
            request.method,
            request.url.path,
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": MENSAGEM_ERRO_INTERNO},
        )

    application.include_router(auth_router)
    application.include_router(router)
    application.include_router(complemento_router)

    def custom_openapi() -> dict[str, Any]:
        if application.openapi_schema is not None:
            return application.openapi_schema

        schema = get_openapi(
            title=application.title,
            version=application.version,
            description=application.description,
            routes=application.routes,
        )

        # Preserva campos explicitamente nulos (ex.: gabarito=null em discursivas),
        # que o FastAPI remove ao serializar respostas OpenAPI com exclude_none=True.
        exemplos_por_id = (
            schema.get("paths", {})
            .get("/api/questoes/{questao_id}", {})
            .get("get", {})
            .get("responses", {})
            .get("200", {})
            .get("content", {})
            .get("application/json", {})
            .get("examples", {})
        )
        if "objetiva" in exemplos_por_id:
            exemplos_por_id["objetiva"]["value"] = copy.deepcopy(
                EXEMPLO_QUESTAO_OBJETIVA
            )
        if "discursiva" in exemplos_por_id:
            exemplos_por_id["discursiva"]["value"] = copy.deepcopy(
                EXEMPLO_QUESTAO_DISCURSIVA
            )
        if "com_imagens" in exemplos_por_id:
            exemplos_por_id["com_imagens"]["value"] = copy.deepcopy(
                EXEMPLO_QUESTAO_COM_IMAGENS
            )

        application.openapi_schema = schema
        return application.openapi_schema

    application.openapi = custom_openapi
    return application


app = criar_app()
