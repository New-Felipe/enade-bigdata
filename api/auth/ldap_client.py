"""Cliente LDAP seguro para autenticação de usuários e resolução de grupos (Issue #51)."""

import logging
import ssl
from urllib.parse import urlsplit

from ldap3 import ALL_ATTRIBUTES, Connection, IP_V4_PREFERRED, SAFE_SYNC, SUBTREE, Server, Tls
from ldap3.core.exceptions import (
    LDAPBindError,
    LDAPException,
    LDAPInvalidCredentialsResult,
    LDAPSocketOpenError,
    LDAPStartTLSError,
)
from ldap3.utils.conv import escape_filter_chars

from api.auth.config import ConfiguracoesSeguranca
from api.auth.models import Perfil, UsuarioAutenticado

logger = logging.getLogger(__name__)


def _sanitizar_para_log(valor: str, max_len: int = 64) -> str:
    """Remove quebras de linha e caracteres de controle para evitar log injection."""
    limpo = "".join(ch if ch.isprintable() and ch not in "\r\n\t" else "?" for ch in valor)
    return limpo[:max_len]


class AutenticacaoLDAPError(Exception):
    """Erro base do cliente LDAP."""


class CredenciaisInvalidasError(AutenticacaoLDAPError):
    """Usuário inexistente ou senha incorreta."""


class UsuarioSemPerfilError(AutenticacaoLDAPError):
    """Usuário autenticado no LDAP mas sem grupo autorizado na plataforma."""


class LDAPIndisponivelError(AutenticacaoLDAPError):
    """Servidor LDAP indisponível, erro de rede ou falha de handshake TLS."""


class AutenticadorLDAP:
    """Autentica usuários contra OpenLDAP com TLS obrigatório e mapeia grupos em perfis."""

    def __init__(self, config: ConfiguracoesSeguranca) -> None:
        partes = urlsplit(config.ldap_url)
        if partes.scheme not in {"ldap", "ldaps"} or not partes.hostname:
            raise ValueError("URL LDAP inválida.")
        if (
            partes.scheme == "ldap"
            and not config.ldap_use_starttls
            and not config.ldap_allow_insecure_test
        ):
            raise ValueError(
                "Conexão LDAP sem TLS não é permitida fora de ambiente de testes isolado."
            )

        self._config = config
        self._usa_ldaps = partes.scheme == "ldaps"
        self._host = partes.hostname
        self._porta = partes.port or (636 if self._usa_ldaps else 389)

    def _criar_servidor(self) -> Server:
        tls_config: Tls | None = None
        if self._usa_ldaps or self._config.ldap_use_starttls:
            tls_config = Tls(
                validate=ssl.CERT_REQUIRED,
                version=ssl.PROTOCOL_TLS_CLIENT,
                ca_certs_file=self._config.ldap_ca_certs,
            )

        return Server(
            host=self._host,
            port=self._porta,
            use_ssl=self._usa_ldaps,
            tls=tls_config,
            connect_timeout=self._config.ldap_timeout,
            mode=IP_V4_PREFERRED,
            get_info="NONE",
        )

    def _abrir_conexao_servico(self, servidor: Server) -> Connection:
        if not self._config.ldap_bind_password:
            raise LDAPIndisponivelError(
                "Credencial de serviço LDAP (LDAP_BIND_PASSWORD) não configurada."
            )
        conexao = Connection(
            servidor,
            user=self._config.ldap_bind_dn,
            password=self._config.ldap_bind_password,
            client_strategy=SAFE_SYNC,
            auto_bind=False,
            receive_timeout=self._config.ldap_timeout,
        )
        try:
            conexao.open()
            if not self._usa_ldaps and self._config.ldap_use_starttls:
                if not conexao.start_tls():
                    raise LDAPIndisponivelError("Falha ao negociar StartTLS com LDAP.")
            status_bind, resultado, _, _ = conexao.bind()
            if not status_bind:
                logger.error(
                    "Falha no bind de serviço LDAP | resultado=%s",
                    (resultado or {}).get("description", "desconhecido"),
                )
                raise LDAPIndisponivelError("Falha de autenticação de serviço no LDAP.")
            return conexao
        except LDAPIndisponivelError:
            conexao.unbind()
            raise
        except (LDAPSocketOpenError, LDAPStartTLSError, LDAPException, OSError) as erro:
            conexao.unbind()
            logger.error("Falha de comunicação com LDAP | erro=%s", type(erro).__name__)
            raise LDAPIndisponivelError("Serviço LDAP indisponível.") from erro

    def _validar_bind_usuario(self, servidor: Server, user_dn: str, password: str) -> None:
        if not password:
            raise CredenciaisInvalidasError("Credenciais inválidas.")

        conexao_usuario = Connection(
            servidor,
            user=user_dn,
            password=password,
            client_strategy=SAFE_SYNC,
            auto_bind=False,
            receive_timeout=self._config.ldap_timeout,
        )
        try:
            conexao_usuario.open()
            if not self._usa_ldaps and self._config.ldap_use_starttls:
                if not conexao_usuario.start_tls():
                    raise LDAPIndisponivelError("Falha ao negociar StartTLS com LDAP.")
            status_bind, resultado, _, _ = conexao_usuario.bind()
            if not status_bind:
                codigo = (resultado or {}).get("result")
                if codigo == 49:  # invalidCredentials
                    raise CredenciaisInvalidasError("Credenciais inválidas.")
                logger.warning(
                    "Bind LDAP recusado | codigo=%s descricao=%s",
                    codigo,
                    (resultado or {}).get("description", "desconhecido"),
                )
                raise CredenciaisInvalidasError("Credenciais inválidas.")
        except (LDAPInvalidCredentialsResult, LDAPBindError) as erro:
            raise CredenciaisInvalidasError("Credenciais inválidas.") from erro
        except (CredenciaisInvalidasError, LDAPIndisponivelError):
            raise
        except (LDAPSocketOpenError, LDAPStartTLSError, LDAPException, OSError) as erro:
            logger.error(
                "Falha de comunicação no bind de usuário LDAP | erro=%s",
                type(erro).__name__,
            )
            raise LDAPIndisponivelError("Serviço LDAP indisponível.") from erro
        finally:
            try:
                conexao_usuario.unbind()
            except Exception:
                pass

    def _mapear_perfis(self, grupos: list[str]) -> tuple[Perfil, ...]:
        grupos_normalizados = {g.strip().lower() for g in grupos if isinstance(g, str)}
        perfis: list[Perfil] = []
        if self._config.ldap_group_estudante.lower() in grupos_normalizados:
            perfis.append("estudante")
        if self._config.ldap_group_professor.lower() in grupos_normalizados:
            perfis.append("professor")
        return tuple(perfis)

    def autenticar(self, username: str, password: str) -> UsuarioAutenticado:
        """Autentica usuário no LDAP e retorna seus perfis derivados de grupos."""
        if not isinstance(username, str) or not username.strip() or not password:
            raise CredenciaisInvalidasError("Credenciais inválidas.")

        uid_limpo = username.strip()
        filtro_usuario = f"(&(objectClass=inetOrgPerson)(uid={escape_filter_chars(uid_limpo)}))"

        servidor = self._criar_servidor()
        conexao = self._abrir_conexao_servico(servidor)
        try:
            ok_busca, _, resposta_usuario, _ = conexao.search(
                search_base=self._config.ldap_users_dn,
                search_filter=filtro_usuario,
                search_scope=SUBTREE,
                attributes=["uid", "cn"],
            )
            entradas_usuario = [
                item for item in (resposta_usuario or [])
                if isinstance(item, dict) and item.get("type") == "searchResEntry"
            ]
            if not ok_busca or len(entradas_usuario) != 1:
                logger.info(
                    "Falha de autenticação LDAP: usuário não encontrado ou ambíguo | uid=%s",
                    _sanitizar_para_log(uid_limpo),
                )
                raise CredenciaisInvalidasError("Credenciais inválidas.")

            user_dn = str(entradas_usuario[0]["dn"])
            self._validar_bind_usuario(servidor, user_dn, password)

            filtro_grupos = f"(&(objectClass=groupOfNames)(member={escape_filter_chars(user_dn)}))"
            ok_grupos, _, resposta_grupos, _ = conexao.search(
                search_base=self._config.ldap_groups_dn,
                search_filter=filtro_grupos,
                search_scope=SUBTREE,
                attributes=["cn"],
            )
            if not ok_grupos:
                raise LDAPIndisponivelError("Falha ao consultar grupos LDAP.")

            grupos: list[str] = []
            for item in resposta_grupos or []:
                if not isinstance(item, dict) or item.get("type") != "searchResEntry":
                    continue
                atributos = item.get("attributes") or {}
                cn_val = atributos.get("cn")
                if isinstance(cn_val, list):
                    grupos.extend(str(v) for v in cn_val if v)
                elif isinstance(cn_val, str) and cn_val:
                    grupos.append(cn_val)

            perfis = self._mapear_perfis(grupos)
            if not perfis:
                logger.warning(
                    "Usuário autenticado no LDAP sem perfil autorizado | uid=%s",
                    _sanitizar_para_log(uid_limpo),
                )
                raise UsuarioSemPerfilError(
                    "Usuário autenticado não pertence a nenhum grupo autorizado."
                )

            logger.info(
                "Autenticação LDAP bem-sucedida | uid=%s perfis=%s",
                _sanitizar_para_log(uid_limpo),
                ",".join(perfis),
            )
            return UsuarioAutenticado(
                username=uid_limpo,
                perfis=perfis,
                dn=user_dn,
                grupos=tuple(sorted(set(grupos))),
            )
        except (CredenciaisInvalidasError, UsuarioSemPerfilError, LDAPIndisponivelError):
            raise
        except (LDAPSocketOpenError, LDAPException, OSError) as erro:
            logger.error("Erro LDAP durante autenticação | erro=%s", type(erro).__name__)
            raise LDAPIndisponivelError("Serviço LDAP indisponível.") from erro
        finally:
            try:
                conexao.unbind()
            except Exception:
                pass
