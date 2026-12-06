"""Modelos Pydantic e tipos de autenticação e autorização (Issue #51)."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Perfil = Literal["estudante", "professor"]

UsernameValido = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=2,
        max_length=64,
        pattern=r"^[A-Za-z0-9._-]+$",
    ),
]


class LoginRequest(BaseModel):
    """Credenciais LDAP enviadas pelo cliente para autenticação."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "username": "estudante1",
                "password": "********",
            }
        }
    )

    username: UsernameValido = Field(
        description="Identificador do usuário (uid) cadastrado no diretório LDAP."
    )
    password: str = Field(
        min_length=1,
        max_length=256,
        description="Senha do usuário no diretório LDAP (nunca registrada em logs).",
    )

    def __repr__(self) -> str:
        return f"LoginRequest(username={self.username!r}, password='***')"


class TokenResponse(BaseModel):
    """Resposta de autenticação contendo token JWT de curta duração."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
                "token_type": "bearer",
                "expires_in": 900,
                "username": "professor1",
                "perfis": ["professor"],
            }
        }
    )

    access_token: str = Field(
        description="Token JWT assinado para uso no cabeçalho Authorization: Bearer <token>."
    )
    token_type: Literal["bearer"] = Field(
        default="bearer",
        description="Esquema de autenticação HTTP do token.",
    )
    expires_in: int = Field(
        ge=1,
        description="Tempo de validade do token em segundos.",
    )
    username: str = Field(description="Identificador do usuário autenticado.")
    perfis: list[Perfil] = Field(
        description="Perfis de autorização derivados dos grupos LDAP no servidor."
    )


class UsuarioMeResponse(BaseModel):
    """Resumo da identidade autenticada na sessão atual."""

    username: str = Field(description="Identificador do usuário autenticado.")
    perfis: list[Perfil] = Field(
        description="Perfis de autorização efetivos do usuário."
    )


class UsuarioAutenticado(BaseModel):
    """Representação interna do usuário autenticado validado no servidor."""

    model_config = ConfigDict(frozen=True)

    username: str
    perfis: tuple[Perfil, ...]
    dn: str | None = None
    grupos: tuple[str, ...] = ()

    def possui_perfil(self, *perfis_permitidos: Perfil) -> bool:
        return any(perfil in self.perfis for perfil in perfis_permitidos)
