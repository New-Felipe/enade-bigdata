"""Emissão e validação segura de tokens JWT de curta duração (Issue #51).

Limitações conhecidas (stateless JWT sem Redis integrado nesta etapa):
- Tokens emitidos permanecem válidos até sua expiração (`exp`, padrão 15 minutos),
  sem revogação imediata (blocklist/logout ativo ficará disponível com Redis).
- Alterações de grupos no LDAP passam a refletir apenas na emissão de novos tokens.
"""

from datetime import datetime, timedelta, timezone
from typing import Any
import uuid

import jwt
from jwt.exceptions import InvalidTokenError

from api.auth.config import MIN_JWT_SECRET_LENGTH
from api.auth.models import Perfil, UsuarioAutenticado

ALGORITMO_ASSINATURA = "HS256"
ALGORITMOS_PERMITIDOS = (ALGORITMO_ASSINATURA,)
PERFIS_VALIDOS: frozenset[str] = frozenset({"estudante", "professor"})


class TokenInvalidoError(Exception):
    """Token ausente, malformado, expirado ou com assinatura/claims inválidas."""


class GerenciadorJWT:
    """Emite e valida tokens JWT assinados com HS256 e claims mínimas."""

    def __init__(
        self,
        secret_key: str,
        issuer: str = "enade-api",
        expire_seconds: int = 900,
    ) -> None:
        if not isinstance(secret_key, str) or len(secret_key.strip()) < MIN_JWT_SECRET_LENGTH:
            raise ValueError(
                f"Segredo JWT deve possuir ao menos {MIN_JWT_SECRET_LENGTH} caracteres."
            )
        if not isinstance(expire_seconds, int) or isinstance(expire_seconds, bool) or expire_seconds < 1:
            raise ValueError("Tempo de expiração do JWT deve ser inteiro positivo.")

        self._secret_key = secret_key
        self._issuer = issuer
        self._expire_seconds = expire_seconds

    @property
    def expire_seconds(self) -> int:
        return self._expire_seconds

    def emitir_token(
        self,
        usuario: UsuarioAutenticado,
        agora: datetime | None = None,
    ) -> tuple[str, int]:
        """Emite token JWT com claims mínimas, nunca armazenando senhas."""
        if not usuario.perfis:
            raise ValueError("Usuário autenticado deve possuir ao menos um perfil.")

        instante = agora or datetime.now(timezone.utc)
        expiracao = instante + timedelta(seconds=self._expire_seconds)

        payload: dict[str, Any] = {
            "sub": usuario.username,
            "roles": list(usuario.perfis),
            "iss": self._issuer,
            "iat": int(instante.timestamp()),
            "exp": int(expiracao.timestamp()),
            "jti": uuid.uuid4().hex,
        }

        token = jwt.encode(payload, self._secret_key, algorithm=ALGORITMO_ASSINATURA)
        return token, self._expire_seconds

    def validar_token(self, token: str) -> UsuarioAutenticado:
        """Valida algoritmo, assinatura, emissor, expiração e claims obrigatórias."""
        if not isinstance(token, str) or not token.strip():
            raise TokenInvalidoError("Token de autenticação ausente.")

        try:
            cabecalho = jwt.get_unverified_header(token)
        except InvalidTokenError as erro:
            raise TokenInvalidoError("Cabeçalho JWT inválido.") from erro

        if cabecalho.get("alg") not in ALGORITMOS_PERMITIDOS:
            raise TokenInvalidoError("Algoritmo JWT não permitido.")

        try:
            payload = jwt.decode(
                token,
                self._secret_key,
                algorithms=list(ALGORITMOS_PERMITIDOS),
                issuer=self._issuer,
                options={
                    "require": ["sub", "roles", "iss", "iat", "exp"],
                    "verify_signature": True,
                    "verify_exp": True,
                    "verify_iat": True,
                    "verify_iss": True,
                },
            )
        except InvalidTokenError as erro:
            raise TokenInvalidoError("Token de autenticação inválido ou expirado.") from erro

        username = payload.get("sub")
        roles_raw = payload.get("roles")

        if not isinstance(username, str) or not username.strip():
            raise TokenInvalidoError("Claim 'sub' inválida no token.")

        if (
            not isinstance(roles_raw, list)
            or not roles_raw
            or any(
                not isinstance(role, str) or role not in PERFIS_VALIDOS
                for role in roles_raw
            )
        ):
            raise TokenInvalidoError("Claim 'roles' inválida no token.")

        perfis: tuple[Perfil, ...] = tuple(dict.fromkeys(roles_raw))  # type: ignore[assignment]
        return UsuarioAutenticado(username=username, perfis=perfis)
