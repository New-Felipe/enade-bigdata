"""Rotas HTTP de autenticação LDAP e consulta de identidade (Issue #51)."""

import logging
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status

from api.auth.dependencies import (
    MENSAGEM_NAO_AUTENTICADO,
    obter_autenticador_ldap,
    obter_configuracoes_seguranca,
    obter_gerenciador_jwt,
    obter_limitador_login,
    obter_usuario_atual,
)
from api.auth.ldap_client import (
    CredenciaisInvalidasError,
    LDAPIndisponivelError,
    UsuarioSemPerfilError,
)
from api.auth.models import (
    LoginRequest,
    TokenResponse,
    UsuarioAutenticado,
    UsuarioMeResponse,
)
from api.auth.rate_limit import LimitadorTaxaLogin, LimiteTentativasExcedidoError
from api.auth.tokens import GerenciadorJWT
from api.schemas import ErroResponse

logger = logging.getLogger(__name__)

MENSAGEM_CREDENCIAIS_INVALIDAS = "Usuário ou senha inválidos."
MENSAGEM_LDAP_INDISPONIVEL = "Serviço de autenticação temporariamente indisponível."
MENSAGEM_SEM_PERFIL_AUTORIZADO = "Usuário sem perfil autorizado na plataforma."

auth_router = APIRouter(prefix="/api/auth", tags=["Autenticação"])


def _resolver_ip_cliente(request: Request, trusted_proxies: tuple[str, ...]) -> str:
    """Resolve o IP do cliente sem confiar cegamente em X-Forwarded-For."""
    peer_ip = request.client.host if request.client else "unknown"
    if not trusted_proxies or peer_ip not in trusted_proxies:
        return peer_ip

    xff = request.headers.get("x-forwarded-for", "")
    cadeia = [parte.strip() for parte in xff.split(",") if parte.strip()]
    for ip_candidato in reversed(cadeia):
        if ip_candidato not in trusted_proxies:
            return ip_candidato
    return peer_ip


@auth_router.post(
    "/login",
    response_model=TokenResponse,
    summary="Autentica usuário via LDAP e emite token JWT",
    description=(
        "Valida usuário e senha diretamente contra o diretório OpenLDAP sobre TLS/StartTLS, "
        "resolve os grupos LDAP em perfis de acesso (`estudante` e/ou `professor`) no servidor "
        "e retorna um token JWT assinado de curta duração."
    ),
    responses={
        401: {
            "model": ErroResponse,
            "description": "Credenciais LDAP inválidas.",
        },
        403: {
            "model": ErroResponse,
            "description": "Usuário autenticado no LDAP mas sem grupo autorizado.",
        },
        429: {
            "model": ErroResponse,
            "description": "Limite de tentativas de login excedido.",
        },
        503: {
            "model": ErroResponse,
            "description": "Servidor LDAP indisponível ou erro de comunicação.",
        },
    },
)
def autenticar_usuario(
    dados: LoginRequest,
    request: Request,
    autenticador: Annotated[Any, Depends(obter_autenticador_ldap)],
    gerenciador_jwt: Annotated[GerenciadorJWT, Depends(obter_gerenciador_jwt)],
    limitador: Annotated[LimitadorTaxaLogin, Depends(obter_limitador_login)],
) -> TokenResponse:
    cfg_seg = getattr(request.app.state, "security_config", None)
    if cfg_seg is None:
        cfg_seg = obter_configuracoes_seguranca(request)
    cliente_ip = _resolver_ip_cliente(request, cfg_seg.trusted_proxies)

    try:
        limitador.verificar_permitido(cliente_ip, dados.username)
    except LimiteTentativasExcedidoError as erro:
        logger.warning(
            "Limite de tentativas de login excedido | uid=%s ip=%s",
            dados.username,
            cliente_ip,
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(erro),
        ) from erro

    try:
        usuario = autenticador.autenticar(dados.username, dados.password)
    except CredenciaisInvalidasError as erro:
        limitador.registrar_falha(cliente_ip, dados.username)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=MENSAGEM_CREDENCIAIS_INVALIDAS,
            headers={"WWW-Authenticate": "Bearer"},
        ) from erro
    except UsuarioSemPerfilError as erro:
        limitador.registrar_falha(cliente_ip, dados.username)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=MENSAGEM_SEM_PERFIL_AUTORIZADO,
        ) from erro
    except LDAPIndisponivelError as erro:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=MENSAGEM_LDAP_INDISPONIVEL,
        ) from erro

    limitador.registrar_sucesso(cliente_ip, dados.username)
    token, expira_em = gerenciador_jwt.emitir_token(usuario)
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        expires_in=expira_em,
        username=usuario.username,
        perfis=list(usuario.perfis),
    )


@auth_router.get(
    "/me",
    response_model=UsuarioMeResponse,
    summary="Retorna identidade e perfis do usuário autenticado",
    responses={
        401: {
            "model": ErroResponse,
            "description": MENSAGEM_NAO_AUTENTICADO,
        },
    },
)
def obter_usuario_logado(
    usuario: Annotated[UsuarioAutenticado, Depends(obter_usuario_atual)],
) -> UsuarioMeResponse:
    return UsuarioMeResponse(
        username=usuario.username,
        perfis=list(usuario.perfis),
    )
