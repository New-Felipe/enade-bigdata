"""Configuração e gerenciamento do cliente Redis utilizado pela API REST."""

from dataclasses import dataclass, field
import logging
import os
import re
from typing import Any
from urllib.parse import urlsplit

from fastapi import Request
import redis
from redis.exceptions import RedisError

from api.config import (
    _ler_booleano,
    _ler_float_positivo,
    _ler_int_nao_negativo,
    _ler_porta,
    sanitizar_url,
)

logger = logging.getLogger(__name__)

DEFAULT_REDIS_HOST = "127.0.0.1"
DEFAULT_REDIS_PORT = 6379
DEFAULT_REDIS_DB = 0
DEFAULT_REDIS_SOCKET_TIMEOUT = 2.0
DEFAULT_REDIS_CONNECT_TIMEOUT = 2.0
DEFAULT_REDIS_VERIFY_CERTS = True
DEFAULT_REDIS_ENABLED = True
DEFAULT_REDIS_KEY_PREFIX = "enade"

DEFAULT_CACHE_ENABLED = True
DEFAULT_CACHE_TTL_BUSCA = 300
DEFAULT_CACHE_TTL_QUESTAO = 600
DEFAULT_CACHE_TTL_ESTATISTICAS = 300

DEFAULT_SESSAO_TTL = 3600
DEFAULT_SESSAO_MAX_ITENS = 50
DEFAULT_EXPORTACAO_MAX_ITENS = 50

PADRAO_PREFIXO_REDIS = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$")


def _ler_int_positivo(nome_var: str, padrao: int) -> int:
    valor = _ler_int_nao_negativo(nome_var, padrao)
    if valor <= 0:
        raise ValueError(
            f"Variável de ambiente {nome_var} deve ser um inteiro maior que zero."
        )
    return valor


@dataclass(frozen=True)
class ConfiguracoesRedis:
    """Parâmetros de conexão Redis, cache, sessões/listas e limites de exportação."""

    enabled: bool = DEFAULT_REDIS_ENABLED
    url: str = f"redis://{DEFAULT_REDIS_HOST}:{DEFAULT_REDIS_PORT}/{DEFAULT_REDIS_DB}"
    username: str | None = None
    password: str | None = field(default=None, repr=False)
    socket_timeout: float = DEFAULT_REDIS_SOCKET_TIMEOUT
    connect_timeout: float = DEFAULT_REDIS_CONNECT_TIMEOUT
    ssl_ca_certs: str | None = None
    verify_certs: bool = DEFAULT_REDIS_VERIFY_CERTS
    key_prefix: str = DEFAULT_REDIS_KEY_PREFIX

    cache_enabled: bool = DEFAULT_CACHE_ENABLED
    cache_ttl_busca: int = DEFAULT_CACHE_TTL_BUSCA
    cache_ttl_questao: int = DEFAULT_CACHE_TTL_QUESTAO
    cache_ttl_estatisticas: int = DEFAULT_CACHE_TTL_ESTATISTICAS

    sessao_ttl: int = DEFAULT_SESSAO_TTL
    sessao_max_itens: int = DEFAULT_SESSAO_MAX_ITENS
    exportacao_max_itens: int = DEFAULT_EXPORTACAO_MAX_ITENS
    imagens_base_dir: str | None = None


def carregar_configuracoes_redis() -> ConfiguracoesRedis:
    """Carrega e valida configurações Redis/cache/sessões a partir do ambiente."""
    enabled = _ler_booleano("REDIS_ENABLED", DEFAULT_REDIS_ENABLED)

    url_bruta = (os.getenv("REDIS_URL") or "").strip()
    if url_bruta:
        partes = urlsplit(url_bruta)
        if partes.scheme not in {"redis", "rediss"} or not partes.hostname:
            raise ValueError(
                "Variável de ambiente REDIS_URL deve usar esquema redis:// ou rediss:// com host válido."
            )
        url_final = url_bruta
    else:
        host = (os.getenv("REDIS_HOST") or "").strip() or DEFAULT_REDIS_HOST
        porta = _ler_porta("REDIS_PORT", DEFAULT_REDIS_PORT)
        db = _ler_int_nao_negativo("REDIS_DB", DEFAULT_REDIS_DB)
        usar_tls = _ler_booleano("REDIS_TLS", False)
        esquema = "rediss" if usar_tls else "redis"
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        url_final = f"{esquema}://{host}:{porta}/{db}"

    username = (os.getenv("REDIS_USERNAME") or "").strip() or None
    password = os.getenv("REDIS_PASSWORD") or None
    if username and not password:
        raise ValueError(
            "REDIS_USERNAME exige REDIS_PASSWORD definido em conjunto."
        )

    prefixo = (os.getenv("REDIS_KEY_PREFIX") or "").strip() or DEFAULT_REDIS_KEY_PREFIX
    if not PADRAO_PREFIXO_REDIS.fullmatch(prefixo):
        raise ValueError(
            "Variável de ambiente REDIS_KEY_PREFIX deve conter apenas caracteres alfanuméricos, '.', '_' ou '-'."
        )

    ssl_ca_certs = (os.getenv("REDIS_SSL_CA_CERTS") or "").strip() or None
    imagens_base_dir = (os.getenv("IMAGENS_BASE_DIR") or "").strip() or None

    return ConfiguracoesRedis(
        enabled=enabled,
        url=url_final,
        username=username,
        password=password,
        socket_timeout=_ler_float_positivo(
            "REDIS_SOCKET_TIMEOUT",
            DEFAULT_REDIS_SOCKET_TIMEOUT,
        ),
        connect_timeout=_ler_float_positivo(
            "REDIS_CONNECT_TIMEOUT",
            DEFAULT_REDIS_CONNECT_TIMEOUT,
        ),
        ssl_ca_certs=ssl_ca_certs,
        verify_certs=_ler_booleano(
            "REDIS_VERIFY_CERTS",
            DEFAULT_REDIS_VERIFY_CERTS,
        ),
        key_prefix=prefixo,
        cache_enabled=_ler_booleano("CACHE_ENABLED", DEFAULT_CACHE_ENABLED),
        cache_ttl_busca=_ler_int_positivo(
            "CACHE_TTL_BUSCA_SEGUNDOS",
            DEFAULT_CACHE_TTL_BUSCA,
        ),
        cache_ttl_questao=_ler_int_positivo(
            "CACHE_TTL_QUESTAO_SEGUNDOS",
            DEFAULT_CACHE_TTL_QUESTAO,
        ),
        cache_ttl_estatisticas=_ler_int_positivo(
            "CACHE_TTL_ESTATISTICAS_SEGUNDOS",
            DEFAULT_CACHE_TTL_ESTATISTICAS,
        ),
        sessao_ttl=_ler_int_positivo(
            "SESSAO_LISTA_TTL_SEGUNDOS",
            DEFAULT_SESSAO_TTL,
        ),
        sessao_max_itens=_ler_int_positivo(
            "SESSAO_LISTA_MAX_ITENS",
            DEFAULT_SESSAO_MAX_ITENS,
        ),
        exportacao_max_itens=_ler_int_positivo(
            "EXPORTACAO_MAX_ITENS",
            DEFAULT_EXPORTACAO_MAX_ITENS,
        ),
        imagens_base_dir=imagens_base_dir,
    )


def criar_cliente_redis(
    config: ConfiguracoesRedis | None = None,
) -> redis.Redis | None:
    """Instancia o cliente Redis oficial com timeouts, TLS opcional e logs seguros."""
    cfg = config or carregar_configuracoes_redis()
    if not cfg.enabled:
        logger.info("Integração Redis desabilitada por configuração (REDIS_ENABLED=false).")
        return None

    usa_tls = cfg.url.lower().startswith("rediss://")
    autenticacao = (
        "acl"
        if cfg.username
        else ("password" if cfg.password or urlsplit(cfg.url).password else "none")
    )
    logger.info(
        "Inicializando cliente Redis | url=%s auth=%s tls=%s socket_timeout=%.2fs connect_timeout=%.2fs",
        sanitizar_url(cfg.url),
        autenticacao,
        usa_tls,
        cfg.socket_timeout,
        cfg.connect_timeout,
    )

    kwargs: dict[str, Any] = {
        "decode_responses": True,
        "socket_timeout": cfg.socket_timeout,
        "socket_connect_timeout": cfg.connect_timeout,
        "retry_on_timeout": False,
        "health_check_interval": 30,
    }
    if cfg.username:
        kwargs["username"] = cfg.username
    if cfg.password:
        kwargs["password"] = cfg.password
    if usa_tls:
        kwargs["ssl_cert_reqs"] = "required" if cfg.verify_certs else "none"
        if cfg.ssl_ca_certs:
            kwargs["ssl_ca_certs"] = cfg.ssl_ca_certs

    return redis.Redis.from_url(cfg.url, **kwargs)


def encerrar_cliente_redis(cliente: Any) -> None:
    """Encerra o pool de conexões Redis de forma segura."""
    if cliente is None:
        return
    try:
        cliente.close()
        logger.info("Cliente Redis encerrado.")
    except Exception:
        logger.exception("Falha ao encerrar o cliente Redis.")


def verificar_redis(cliente: Any) -> bool:
    """Executa ping seguro no Redis sem propagar exceções nem vazar credenciais."""
    if cliente is None:
        return False
    try:
        return bool(cliente.ping())
    except (RedisError, OSError) as erro:
        logger.warning("Verificação de prontidão Redis falhou | erro=%s", type(erro).__name__)
        return False
    except Exception as erro:
        logger.warning("Erro inesperado na verificação Redis | erro=%s", type(erro).__name__)
        return False


def obter_cliente_redis(request: Request) -> Any:
    """Dependência FastAPI que retorna o cliente Redis associado à aplicação."""
    return getattr(request.app.state, "redis_client", None)


def obter_config_redis(request: Request) -> ConfiguracoesRedis:
    """Retorna as configurações Redis/cache/sessões associadas à aplicação."""
    cfg = getattr(request.app.state, "redis_config", None)
    if cfg is None:
        cfg = carregar_configuracoes_redis()
        request.app.state.redis_config = cfg
    return cfg
