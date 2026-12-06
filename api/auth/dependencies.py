"""Dependências FastAPI de autenticação Bearer JWT e autorização RBAC (Issue #51)."""

from typing import Annotated, Any, Callable

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from api.auth.config import ConfiguracoesSeguranca, carregar_configuracoes_seguranca
from api.auth.ldap_client import AutenticadorLDAP
from api.auth.models import Perfil, UsuarioAutenticado
from api.auth.rate_limit import LimitadorTaxaLogin
from api.auth.tokens import GerenciadorJWT, TokenInvalidoError

MENSAGEM_NAO_AUTENTICADO = "Autenticação obrigatória ou token inválido."
MENSAGEM_SEM_PERMISSAO = "Usuário autenticado não possui permissão para este recurso."

esquema_bearer = HTTPBearer(
    auto_error=False,
    scheme_name="BearerAuth",
    description="Token JWT obtido via `POST /api/auth/login`.",
)


def obter_configuracoes_seguranca(request: Request) -> ConfiguracoesSeguranca:
    cfg = getattr(request.app.state, "security_config", None)
    if cfg is None:
        cfg = carregar_configuracoes_seguranca()
        request.app.state.security_config = cfg
    return cfg


def obter_gerenciador_jwt(request: Request) -> GerenciadorJWT:
    gerenciador = getattr(request.app.state, "jwt_manager", None)
    if gerenciador is None:
        cfg = obter_configuracoes_seguranca(request)
        gerenciador = GerenciadorJWT(
            secret_key=cfg.jwt_secret_key,
            issuer=cfg.jwt_issuer,
            expire_seconds=cfg.jwt_expire_seconds,
        )
        request.app.state.jwt_manager = gerenciador
    return gerenciador


def obter_autenticador_ldap(request: Request) -> Any:
    autenticador = getattr(request.app.state, "ldap_authenticator", None)
    if autenticador is None:
        cfg = obter_configuracoes_seguranca(request)
        autenticador = AutenticadorLDAP(cfg)
        request.app.state.ldap_authenticator = autenticador
    return autenticador


def obter_limitador_login(request: Request) -> LimitadorTaxaLogin:
    limitador = getattr(request.app.state, "login_rate_limiter", None)
    if limitador is None:
        cfg = obter_configuracoes_seguranca(request)
        limitador = LimitadorTaxaLogin(
            max_tentativas=cfg.login_max_attempts,
            janela_segundos=cfg.login_window_seconds,
        )
        request.app.state.login_rate_limiter = limitador
    return limitador


def obter_usuario_atual(
    credenciais: Annotated[HTTPAuthorizationCredentials | None, Depends(esquema_bearer)],
    gerenciador_jwt: Annotated[GerenciadorJWT, Depends(obter_gerenciador_jwt)],
) -> UsuarioAutenticado:
    """Valida o token Bearer no servidor e retorna a identidade autenticada."""
    if credenciais is None or credenciais.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=MENSAGEM_NAO_AUTENTICADO,
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        return gerenciador_jwt.validar_token(credenciais.credentials)
    except TokenInvalidoError as erro:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=MENSAGEM_NAO_AUTENTICADO,
            headers={"WWW-Authenticate": "Bearer"},
        ) from erro


def exigir_perfis(*perfis_permitidos: Perfil) -> Callable[..., UsuarioAutenticado]:
    """Cria dependência FastAPI que exige ao menos um dos perfis informados."""

    def verificar_permissao(
        usuario: Annotated[UsuarioAutenticado, Depends(obter_usuario_atual)],
    ) -> UsuarioAutenticado:
        if not usuario.possui_perfil(*perfis_permitidos):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=MENSAGEM_SEM_PERMISSAO,
            )
        return usuario

    return verificar_permissao
