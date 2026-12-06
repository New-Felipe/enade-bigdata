"""Configurações de segurança (LDAP, JWT e proteção contra abuso) da API REST."""

from dataclasses import dataclass
import math
import os
from urllib.parse import urlsplit

DEFAULT_LDAP_URL = "ldaps://localhost:636"
DEFAULT_LDAP_BASE_DN = "dc=enade,dc=local"
DEFAULT_LDAP_USERS_DN = "ou=users,dc=enade,dc=local"
DEFAULT_LDAP_GROUPS_DN = "ou=groups,dc=enade,dc=local"
DEFAULT_LDAP_BIND_DN = "uid=svc-api,ou=services,dc=enade,dc=local"
DEFAULT_LDAP_GROUP_ESTUDANTE = "estudantes"
DEFAULT_LDAP_GROUP_PROFESSOR = "professores"
DEFAULT_LDAP_TIMEOUT = 5.0
DEFAULT_LDAP_USE_STARTTLS = True
DEFAULT_LDAP_ALLOW_INSECURE_TEST = False

DEFAULT_JWT_ISSUER = "enade-api"
DEFAULT_JWT_EXPIRE_SECONDS = 900
MIN_JWT_SECRET_LENGTH = 32

DEFAULT_LOGIN_MAX_ATTEMPTS = 5
DEFAULT_LOGIN_WINDOW_SECONDS = 60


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
        f"Variável de ambiente {nome_var} deve ser um booleano válido (true/false)."
    )


def _ler_int_intervalo(nome_var: str, padrao: int, minimo: int, maximo: int) -> int:
    valor_bruto = os.getenv(nome_var)
    if valor_bruto is None or not valor_bruto.strip():
        return padrao
    try:
        valor = int(valor_bruto)
    except ValueError as erro:
        raise ValueError(
            f"Variável de ambiente {nome_var} deve ser um número inteiro."
        ) from erro
    if not minimo <= valor <= maximo:
        raise ValueError(
            f"Variável de ambiente {nome_var} deve estar entre {minimo} e {maximo}."
        )
    return valor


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


@dataclass(frozen=True)
class ConfiguracoesSeguranca:
    """Parâmetros de autenticação LDAP, JWT e controle de tentativas."""

    ldap_url: str = DEFAULT_LDAP_URL
    ldap_base_dn: str = DEFAULT_LDAP_BASE_DN
    ldap_users_dn: str = DEFAULT_LDAP_USERS_DN
    ldap_groups_dn: str = DEFAULT_LDAP_GROUPS_DN
    ldap_bind_dn: str = DEFAULT_LDAP_BIND_DN
    ldap_bind_password: str = ""
    ldap_group_estudante: str = DEFAULT_LDAP_GROUP_ESTUDANTE
    ldap_group_professor: str = DEFAULT_LDAP_GROUP_PROFESSOR
    ldap_ca_certs: str | None = None
    ldap_use_starttls: bool = DEFAULT_LDAP_USE_STARTTLS
    ldap_allow_insecure_test: bool = DEFAULT_LDAP_ALLOW_INSECURE_TEST
    ldap_timeout: float = DEFAULT_LDAP_TIMEOUT

    jwt_secret_key: str = ""
    jwt_issuer: str = DEFAULT_JWT_ISSUER
    jwt_expire_seconds: int = DEFAULT_JWT_EXPIRE_SECONDS

    login_max_attempts: int = DEFAULT_LOGIN_MAX_ATTEMPTS
    login_window_seconds: int = DEFAULT_LOGIN_WINDOW_SECONDS
    trusted_proxies: tuple[str, ...] = ()

    def __repr__(self) -> str:
        return (
            "ConfiguracoesSeguranca("
            f"ldap_url={self.ldap_url!r}, "
            f"ldap_base_dn={self.ldap_base_dn!r}, "
            f"ldap_bind_dn={self.ldap_bind_dn!r}, "
            "ldap_bind_password='***', "
            f"ldap_use_starttls={self.ldap_use_starttls!r}, "
            "jwt_secret_key='***', "
            f"jwt_expire_seconds={self.jwt_expire_seconds!r}, "
            f"trusted_proxies={self.trusted_proxies!r})"
        )


def carregar_configuracoes_seguranca() -> ConfiguracoesSeguranca:
    """Carrega e valida parâmetros de segurança a partir de variáveis de ambiente."""
    ldap_url = os.getenv("LDAP_URL", DEFAULT_LDAP_URL).strip() or DEFAULT_LDAP_URL
    partes = urlsplit(ldap_url)
    if partes.scheme not in {"ldap", "ldaps"} or not partes.hostname:
        raise ValueError(
            "Variável de ambiente LDAP_URL deve usar esquema ldap:// ou ldaps:// válido."
        )

    base_dn = os.getenv("LDAP_BASE_DN", DEFAULT_LDAP_BASE_DN).strip() or DEFAULT_LDAP_BASE_DN
    users_dn = os.getenv("LDAP_USERS_DN", f"ou=users,{base_dn}").strip() or f"ou=users,{base_dn}"
    groups_dn = os.getenv("LDAP_GROUPS_DN", f"ou=groups,{base_dn}").strip() or f"ou=groups,{base_dn}"
    bind_dn = (
        os.getenv("LDAP_BIND_DN", f"uid=svc-api,ou=services,{base_dn}").strip()
        or f"uid=svc-api,ou=services,{base_dn}"
    )
    bind_password = os.getenv("LDAP_BIND_PASSWORD", "")
    if not bind_password.strip():
        raise ValueError(
            "Variável de ambiente LDAP_BIND_PASSWORD é obrigatória para autenticação LDAP."
        )

    ca_certs_raw = os.getenv("LDAP_CA_CERTS", "").strip()
    ca_certs = ca_certs_raw or None

    use_starttls = _ler_booleano("LDAP_USE_STARTTLS", DEFAULT_LDAP_USE_STARTTLS)
    allow_insecure = _ler_booleano(
        "LDAP_ALLOW_INSECURE_TEST", DEFAULT_LDAP_ALLOW_INSECURE_TEST
    )

    if partes.scheme == "ldap" and not use_starttls and not allow_insecure:
        raise ValueError(
            "Conexão LDAP em texto claro recusada: utilize ldaps://, ative "
            "LDAP_USE_STARTTLS=true ou habilite LDAP_ALLOW_INSECURE_TEST=true "
            "exclusivamente em ambiente isolado de testes."
        )

    jwt_secret = os.getenv("JWT_SECRET_KEY", "").strip()
    if len(jwt_secret) < MIN_JWT_SECRET_LENGTH:
        raise ValueError(
            f"Variável de ambiente JWT_SECRET_KEY é obrigatória e deve possuir "
            f"ao menos {MIN_JWT_SECRET_LENGTH} caracteres."
        )

    proxies_raw = os.getenv("AUTH_TRUSTED_PROXIES", "")
    trusted_proxies = tuple(
        item.strip() for item in proxies_raw.split(",") if item.strip()
    )

    return ConfiguracoesSeguranca(
        ldap_url=ldap_url,
        ldap_base_dn=base_dn,
        ldap_users_dn=users_dn,
        ldap_groups_dn=groups_dn,
        ldap_bind_dn=bind_dn,
        ldap_bind_password=bind_password,
        ldap_group_estudante=(
            os.getenv("LDAP_GROUP_ESTUDANTE", DEFAULT_LDAP_GROUP_ESTUDANTE).strip()
            or DEFAULT_LDAP_GROUP_ESTUDANTE
        ),
        ldap_group_professor=(
            os.getenv("LDAP_GROUP_PROFESSOR", DEFAULT_LDAP_GROUP_PROFESSOR).strip()
            or DEFAULT_LDAP_GROUP_PROFESSOR
        ),
        ldap_ca_certs=ca_certs,
        ldap_use_starttls=use_starttls,
        ldap_allow_insecure_test=allow_insecure,
        ldap_timeout=_ler_float_positivo("LDAP_TIMEOUT", DEFAULT_LDAP_TIMEOUT),
        jwt_secret_key=jwt_secret,
        jwt_issuer=os.getenv("JWT_ISSUER", DEFAULT_JWT_ISSUER).strip() or DEFAULT_JWT_ISSUER,
        jwt_expire_seconds=_ler_int_intervalo(
            "JWT_ACCESS_TOKEN_EXPIRE_SECONDS",
            DEFAULT_JWT_EXPIRE_SECONDS,
            60,
            86400,
        ),
        login_max_attempts=_ler_int_intervalo(
            "AUTH_LOGIN_MAX_ATTEMPTS",
            DEFAULT_LOGIN_MAX_ATTEMPTS,
            1,
            100,
        ),
        login_window_seconds=_ler_int_intervalo(
            "AUTH_LOGIN_WINDOW_SECONDS",
            DEFAULT_LOGIN_WINDOW_SECONDS,
            1,
            3600,
        ),
        trusted_proxies=trusted_proxies,
    )
