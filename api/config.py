"""Configurações da API REST ENADE Big Data carregadas via variáveis de ambiente."""

from dataclasses import dataclass, field
import math
import os
from urllib.parse import urlsplit, urlunsplit

DEFAULT_ELASTICSEARCH_URL = "http://127.0.0.1:9200"
DEFAULT_ELASTICSEARCH_REQUEST_TIMEOUT = 5.0
DEFAULT_ELASTICSEARCH_MAX_RETRIES = 0
DEFAULT_ELASTICSEARCH_RETRY_ON_TIMEOUT = False
DEFAULT_ELASTICSEARCH_VERIFY_CERTS = True
DEFAULT_API_HOST = "127.0.0.1"
DEFAULT_API_PORT = 8000


def _ler_float_positivo(nome_var: str, padrao: float) -> float:
    valor_bruto = os.getenv(nome_var)
    if valor_bruto is None or not valor_bruto.strip():
        return padrao

    try:
        valor = float(valor_bruto)
    except ValueError as erro:
        raise ValueError(
            f"Variável de ambiente {nome_var} deve ser um número válido."
        ) from erro

    if not math.isfinite(valor) or valor <= 0:
        raise ValueError(
            f"Variável de ambiente {nome_var} deve ser um número finito maior que zero."
        )

    return valor


def _ler_int_nao_negativo(nome_var: str, padrao: int) -> int:
    valor_bruto = os.getenv(nome_var)
    if valor_bruto is None or not valor_bruto.strip():
        return padrao

    try:
        valor = int(valor_bruto)
    except ValueError as erro:
        raise ValueError(
            f"Variável de ambiente {nome_var} deve ser um inteiro válido."
        ) from erro

    if valor < 0:
        raise ValueError(
            f"Variável de ambiente {nome_var} não pode ser negativa."
        )

    return valor


def _ler_booleano(nome_var: str, padrao: bool) -> bool:
    valor_bruto = os.getenv(nome_var)
    if valor_bruto is None or not valor_bruto.strip():
        return padrao

    normalizado = valor_bruto.strip().lower()
    if normalizado in {"1", "true", "sim", "yes", "on"}:
        return True
    if normalizado in {"0", "false", "nao", "não", "no", "off"}:
        return False

    raise ValueError(
        f"Variável de ambiente {nome_var} deve ser um valor booleano (true/false)."
    )


def _ler_porta(nome_var: str, padrao: int) -> int:
    porta = _ler_int_nao_negativo(nome_var, padrao)
    if not 1 <= porta <= 65535:
        raise ValueError(
            f"Variável de ambiente {nome_var} deve estar entre 1 e 65535."
        )
    return porta


def sanitizar_url(url: str) -> str:
    """Remove eventuais credenciais (usuário/senha) da URL para registro seguro em logs."""
    partes = urlsplit(url)
    host = partes.hostname or ""
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    netloc = f"{host}:{partes.port}" if partes.port else host
    return urlunsplit((partes.scheme, netloc, partes.path, "", ""))


@dataclass(frozen=True)
class ConfiguracoesAPI:
    """Parâmetros operacionais da API REST e do cliente Elasticsearch."""

    elasticsearch_url: str = DEFAULT_ELASTICSEARCH_URL
    elasticsearch_request_timeout: float = DEFAULT_ELASTICSEARCH_REQUEST_TIMEOUT
    elasticsearch_max_retries: int = DEFAULT_ELASTICSEARCH_MAX_RETRIES
    elasticsearch_retry_on_timeout: bool = DEFAULT_ELASTICSEARCH_RETRY_ON_TIMEOUT
    elasticsearch_ca_certs: str | None = None
    elasticsearch_verify_certs: bool = DEFAULT_ELASTICSEARCH_VERIFY_CERTS
    elasticsearch_username: str | None = None
    elasticsearch_password: str | None = field(default=None, repr=False)
    elasticsearch_api_key: str | None = field(default=None, repr=False)
    api_host: str = DEFAULT_API_HOST
    api_port: int = DEFAULT_API_PORT


def carregar_configuracoes() -> ConfiguracoesAPI:
    """Carrega e valida as configurações da API a partir das variáveis de ambiente."""
    url_bruta = os.getenv("ELASTICSEARCH_URL", DEFAULT_ELASTICSEARCH_URL).strip()
    if not url_bruta:
        url_bruta = DEFAULT_ELASTICSEARCH_URL

    partes = urlsplit(url_bruta)
    if partes.scheme not in {"http", "https"} or not partes.hostname:
        raise ValueError(
            "Variável de ambiente ELASTICSEARCH_URL deve ser uma URL HTTP/HTTPS válida."
        )

    ca_certs = (os.getenv("ELASTICSEARCH_CA_CERTS") or "").strip() or None
    verify_certs = _ler_booleano(
        "ELASTICSEARCH_VERIFY_CERTS",
        DEFAULT_ELASTICSEARCH_VERIFY_CERTS,
    )
    es_username = (os.getenv("ELASTICSEARCH_USERNAME") or "").strip() or None
    es_password = os.getenv("ELASTICSEARCH_PASSWORD") or None
    es_api_key = (os.getenv("ELASTICSEARCH_API_KEY") or "").strip() or None

    if (es_username and not es_password) or (es_password and not es_username):
        raise ValueError(
            "ELASTICSEARCH_USERNAME e ELASTICSEARCH_PASSWORD devem ser informados em conjunto."
        )

    host_api = os.getenv("API_HOST", DEFAULT_API_HOST).strip() or DEFAULT_API_HOST

    return ConfiguracoesAPI(
        elasticsearch_url=url_bruta,
        elasticsearch_request_timeout=_ler_float_positivo(
            "ELASTICSEARCH_REQUEST_TIMEOUT",
            DEFAULT_ELASTICSEARCH_REQUEST_TIMEOUT,
        ),
        elasticsearch_max_retries=_ler_int_nao_negativo(
            "ELASTICSEARCH_MAX_RETRIES",
            DEFAULT_ELASTICSEARCH_MAX_RETRIES,
        ),
        elasticsearch_retry_on_timeout=_ler_booleano(
            "ELASTICSEARCH_RETRY_ON_TIMEOUT",
            DEFAULT_ELASTICSEARCH_RETRY_ON_TIMEOUT,
        ),
        elasticsearch_ca_certs=ca_certs,
        elasticsearch_verify_certs=verify_certs,
        elasticsearch_username=es_username,
        elasticsearch_password=es_password,
        elasticsearch_api_key=es_api_key,
        api_host=host_api,
        api_port=_ler_porta("API_PORT", DEFAULT_API_PORT),
    )
