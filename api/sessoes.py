"""Gerenciamento de sessões e listas persistentes de questões no Redis.

Regras de segurança:
- A identidade do proprietário provém exclusivamente do JWT validado
  (`UsuarioAutenticado.username`); o token JWT bruto nunca é usado como chave.
- Identificadores de sessão são gerados com 256 bits de entropia
  (`secrets.token_urlsafe(32)`).
- Toda leitura ou mutação de sessão explícita verifica correspondência do
  proprietário com comparação em tempo constante (`hmac.compare_digest`),
  bloqueando acesso cruzado entre usuários.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import hmac
import json
import logging
import re
import secrets
import threading
from typing import Any, Callable

from redis.exceptions import RedisError, WatchError

from api.auth.models import UsuarioAutenticado
from api.redis_client import ConfiguracoesRedis

logger = logging.getLogger(__name__)

PADRAO_SESSION_ID = re.compile(r"^[A-Za-z0-9_-]{20,128}$")
MAX_TENTATIVAS_CAS = 15


class ErroSessao(Exception):
    """Erro base do módulo de sessões e listas."""


class RedisIndisponivelError(ErroSessao):
    """Redis desabilitado ou temporariamente indisponível."""


class SessaoInvalidaError(ErroSessao):
    """Identificador de sessão com formato inválido."""


class SessaoNaoEncontradaError(ErroSessao):
    """Sessão inexistente ou expirada."""


class AcessoNegadoSessaoError(ErroSessao):
    """Tentativa de acesso a sessão pertencente a outro usuário."""


class LimiteListaExcedidoError(ErroSessao):
    """Tentativa de ultrapassar o limite máximo de questões na lista."""


class QuestaoNaoEstaNaListaError(ErroSessao):
    """Questão solicitada para remoção não consta na lista do usuário."""


@dataclass(frozen=True)
class EstadoSessaoLista:
    """Representação estruturada de uma sessão e sua lista persistente."""

    session_id: str
    usuario: str
    questoes: list[str]
    criada_em: str
    atualizada_em: str
    ttl_segundos: int
    limite_itens: int


def _agora_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _hash_usuario(username: str) -> str:
    return hashlib.sha256(username.encode("utf-8")).hexdigest()


def validar_formato_session_id(session_id: str) -> str:
    valor = (session_id or "").strip()
    if not PADRAO_SESSION_ID.fullmatch(valor):
        raise SessaoInvalidaError("Identificador de sessão inválido.")
    return valor


class GerenciadorSessoesLista:
    """Persiste sessões e listas de questões por usuário no Redis com TTL."""

    def __init__(
        self,
        cliente_redis: Any,
        config: ConfiguracoesRedis | None = None,
    ) -> None:
        self._redis = cliente_redis
        self._config = config or ConfiguracoesRedis()
        self._fallback_lock = threading.Lock()

    def _exigir_redis(self) -> Any:
        if not self._config.enabled or self._redis is None:
            raise RedisIndisponivelError(
                "Serviço de sessões temporariamente indisponível."
            )
        return self._redis

    def _chave_sessao(self, session_id: str) -> str:
        return f"{self._config.key_prefix}:sessao:{session_id}"

    def _chave_sessao_ativa_usuario(self, username: str) -> str:
        return f"{self._config.key_prefix}:usuario:{_hash_usuario(username)}:sessao_ativa"

    def _ler_payload_sessao(self, session_id: str) -> tuple[dict[str, Any], int]:
        redis_cli = self._exigir_redis()
        sid = validar_formato_session_id(session_id)
        chave = self._chave_sessao(sid)
        try:
            bruto = redis_cli.get(chave)
            ttl = redis_cli.ttl(chave)
        except (RedisError, OSError) as erro:
            logger.error("Falha ao consultar sessão no Redis | erro=%s", type(erro).__name__)
            raise RedisIndisponivelError(
                "Serviço de sessões temporariamente indisponível."
            ) from erro

        if bruto is None:
            raise SessaoNaoEncontradaError("Sessão não encontrada ou expirada.")

        try:
            dados = json.loads(bruto)
            if not isinstance(dados, dict) or not isinstance(dados.get("owner"), str):
                raise ValueError("Payload de sessão corrompido.")
        except (TypeError, ValueError) as erro:
            raise SessaoNaoEncontradaError("Sessão não encontrada ou expirada.") from erro

        ttl_efetivo = int(ttl) if isinstance(ttl, int) and ttl > 0 else self._config.sessao_ttl
        return dados, ttl_efetivo

    def _verificar_proprietario(
        self,
        dados: dict[str, Any],
        usuario: UsuarioAutenticado,
    ) -> None:
        dono = str(dados.get("owner", ""))
        if not hmac.compare_digest(dono, usuario.username):
            logger.warning(
                "Tentativa de acesso cruzado a sessão bloqueada | solicitante=%s",
                usuario.username,
            )
            raise AcessoNegadoSessaoError(
                "Acesso negado à sessão solicitada."
            )

    def _salvar_payload_sessao(
        self,
        session_id: str,
        dados: dict[str, Any],
        usuario: UsuarioAutenticado,
        *,
        atualizar_ativa: bool = True,
    ) -> EstadoSessaoLista:
        redis_cli = self._exigir_redis()
        ttl = self._config.sessao_ttl
        chave = self._chave_sessao(session_id)
        chave_usuario = self._chave_sessao_ativa_usuario(usuario.username)
        serializado = json.dumps(dados, ensure_ascii=False, separators=(",", ":"))
        try:
            redis_cli.set(chave, serializado, ex=ttl)
            if atualizar_ativa:
                redis_cli.set(chave_usuario, session_id, ex=ttl)
        except (RedisError, OSError) as erro:
            logger.error("Falha ao persistir sessão no Redis | erro=%s", type(erro).__name__)
            raise RedisIndisponivelError(
                "Serviço de sessões temporariamente indisponível."
            ) from erro

        return EstadoSessaoLista(
            session_id=session_id,
            usuario=usuario.username,
            questoes=list(dados.get("questoes", [])),
            criada_em=str(dados["criada_em"]),
            atualizada_em=str(dados["atualizada_em"]),
            ttl_segundos=ttl,
            limite_itens=self._config.sessao_max_itens,
        )

    def criar_sessao(self, usuario: UsuarioAutenticado) -> EstadoSessaoLista:
        """Cria uma nova sessão com identificador criptograficamente aleatório."""
        self._exigir_redis()
        agora = _agora_iso()
        session_id = secrets.token_urlsafe(32)
        dados = {
            "session_id": session_id,
            "owner": usuario.username,
            "questoes": [],
            "criada_em": agora,
            "atualizada_em": agora,
        }
        return self._salvar_payload_sessao(session_id, dados, usuario, atualizar_ativa=True)

    def obter_ou_criar_sessao_ativa(
        self,
        usuario: UsuarioAutenticado,
        *,
        session_id: str | None = None,
    ) -> EstadoSessaoLista:
        """Recupera sessão explícita validando proprietário, ou obtém/cria sessão ativa."""
        if session_id is not None:
            return self.obter_sessao(session_id, usuario)

        redis_cli = self._exigir_redis()
        chave_usuario = self._chave_sessao_ativa_usuario(usuario.username)
        try:
            sid_ativo = redis_cli.get(chave_usuario)
        except (RedisError, OSError) as erro:
            logger.error("Falha ao recuperar sessão ativa | erro=%s", type(erro).__name__)
            raise RedisIndisponivelError(
                "Serviço de sessões temporariamente indisponível."
            ) from erro

        if sid_ativo:
            try:
                return self.obter_sessao(str(sid_ativo), usuario)
            except (SessaoNaoEncontradaError, SessaoInvalidaError):
                pass

        return self.criar_sessao(usuario)

    def obter_sessao(
        self,
        session_id: str,
        usuario: UsuarioAutenticado,
    ) -> EstadoSessaoLista:
        """Recupera uma sessão específica garantindo isolamento entre usuários."""
        dados, ttl_efetivo = self._ler_payload_sessao(session_id)
        self._verificar_proprietario(dados, usuario)
        return EstadoSessaoLista(
            session_id=str(dados.get("session_id", session_id)),
            usuario=usuario.username,
            questoes=list(dados.get("questoes", [])),
            criada_em=str(dados.get("criada_em", "")),
            atualizada_em=str(dados.get("atualizada_em", "")),
            ttl_segundos=ttl_efetivo,
            limite_itens=self._config.sessao_max_itens,
        )

    def encerrar_sessao(
        self,
        session_id: str,
        usuario: UsuarioAutenticado,
    ) -> None:
        """Remove uma sessão pertencente ao usuário autenticado."""
        dados, _ = self._ler_payload_sessao(session_id)
        self._verificar_proprietario(dados, usuario)
        sid = validar_formato_session_id(session_id)
        redis_cli = self._exigir_redis()
        chave = self._chave_sessao(sid)
        chave_usuario = self._chave_sessao_ativa_usuario(usuario.username)
        try:
            redis_cli.delete(chave)
            if redis_cli.get(chave_usuario) == sid:
                redis_cli.delete(chave_usuario)
        except (RedisError, OSError) as erro:
            logger.error("Falha ao encerrar sessão no Redis | erro=%s", type(erro).__name__)
            raise RedisIndisponivelError(
                "Serviço de sessões temporariamente indisponível."
            ) from erro

    def _mutar_sessao_atomica(
        self,
        session_id: str,
        usuario: UsuarioAutenticado,
        mutador: Callable[[dict[str, Any]], Any],
        *,
        atualizar_ativa: bool,
    ) -> tuple[EstadoSessaoLista, Any]:
        """Executa leitura-modificação-gravação atômica via WATCH/MULTI/EXEC no Redis.

        Previne lost updates, duplicação indevida e violação de limite sob concorrência.
        """
        redis_cli = self._exigir_redis()
        sid = validar_formato_session_id(session_id)
        chave = self._chave_sessao(sid)
        chave_usuario = self._chave_sessao_ativa_usuario(usuario.username)
        ttl = self._config.sessao_ttl

        pipeline_fn = getattr(redis_cli, "pipeline", None)
        if callable(pipeline_fn):
            for _ in range(MAX_TENTATIVAS_CAS):
                try:
                    with pipeline_fn() as pipe:
                        pipe.watch(chave)
                        bruto = pipe.get(chave)
                        if bruto is None:
                            pipe.unwatch()
                            raise SessaoNaoEncontradaError("Sessão não encontrada ou expirada.")
                        try:
                            dados = json.loads(bruto)
                            if not isinstance(dados, dict) or not isinstance(dados.get("owner"), str):
                                raise ValueError("Payload de sessão corrompido.")
                        except (TypeError, ValueError) as erro:
                            pipe.unwatch()
                            raise SessaoNaoEncontradaError("Sessão não encontrada ou expirada.") from erro

                        self._verificar_proprietario(dados, usuario)
                        resultado_mutacao = mutador(dados)
                        dados["atualizada_em"] = _agora_iso()
                        serializado = json.dumps(dados, ensure_ascii=False, separators=(",", ":"))

                        pipe.multi()
                        pipe.set(chave, serializado, ex=ttl)
                        if atualizar_ativa:
                            pipe.set(chave_usuario, sid, ex=ttl)
                        pipe.execute()

                        estado = EstadoSessaoLista(
                            session_id=sid,
                            usuario=usuario.username,
                            questoes=list(dados.get("questoes", [])),
                            criada_em=str(dados["criada_em"]),
                            atualizada_em=str(dados["atualizada_em"]),
                            ttl_segundos=ttl,
                            limite_itens=self._config.sessao_max_itens,
                        )
                        return estado, resultado_mutacao
                except WatchError:
                    continue
                except ErroSessao:
                    raise
                except (RedisError, OSError) as erro:
                    logger.error("Falha transacional no Redis | erro=%s", type(erro).__name__)
                    raise RedisIndisponivelError(
                        "Serviço de sessões temporariamente indisponível."
                    ) from erro

            logger.error("Conflito concorrente persistente ao atualizar sessão no Redis.")
            raise RedisIndisponivelError(
                "Serviço de sessões temporariamente indisponível."
            )

        with self._fallback_lock:
            dados, _ = self._ler_payload_sessao(sid)
            self._verificar_proprietario(dados, usuario)
            resultado_mutacao = mutador(dados)
            dados["atualizada_em"] = _agora_iso()
            estado = self._salvar_payload_sessao(
                sid,
                dados,
                usuario,
                atualizar_ativa=atualizar_ativa,
            )
            return estado, resultado_mutacao

    def _obter_sid_ativo_existente(self, usuario: UsuarioAutenticado) -> str | None:
        redis_cli = self._exigir_redis()
        chave_usuario = self._chave_sessao_ativa_usuario(usuario.username)
        try:
            sid_ativo = redis_cli.get(chave_usuario)
        except (RedisError, OSError) as erro:
            logger.error("Falha ao recuperar sessão ativa | erro=%s", type(erro).__name__)
            raise RedisIndisponivelError(
                "Serviço de sessões temporariamente indisponível."
            ) from erro
        return str(sid_ativo) if sid_ativo else None

    def adicionar_questao(
        self,
        usuario: UsuarioAutenticado,
        questao_id: str,
        *,
        session_id: str | None = None,
    ) -> tuple[EstadoSessaoLista, bool]:
        """Adiciona uma questão à lista persistente com atomicidade, deduplicação e limite de itens."""
        estado_base = self.obter_ou_criar_sessao_ativa(usuario, session_id=session_id)

        def _mutar(dados: dict[str, Any]) -> bool:
            questoes = list(dados.get("questoes", []))
            if questao_id in questoes:
                return False
            if len(questoes) >= self._config.sessao_max_itens:
                raise LimiteListaExcedidoError(
                    f"Limite máximo de {self._config.sessao_max_itens} questões na lista atingido."
                )
            questoes.append(questao_id)
            dados["questoes"] = questoes
            return True

        return self._mutar_sessao_atomica(
            estado_base.session_id,
            usuario,
            _mutar,
            atualizar_ativa=(session_id is None),
        )

    def remover_questao(
        self,
        usuario: UsuarioAutenticado,
        questao_id: str,
        *,
        session_id: str | None = None,
    ) -> EstadoSessaoLista:
        """Remove uma questão da lista persistente do usuário de forma atômica."""
        if session_id is not None:
            sid_alvo = validar_formato_session_id(session_id)
        else:
            sid_alvo = self._obter_sid_ativo_existente(usuario)
            if not sid_alvo:
                raise QuestaoNaoEstaNaListaError("Questão não encontrada na lista atual.")

        def _mutar(dados: dict[str, Any]) -> None:
            questoes = list(dados.get("questoes", []))
            if questao_id not in questoes:
                raise QuestaoNaoEstaNaListaError("Questão não encontrada na lista atual.")
            questoes.remove(questao_id)
            dados["questoes"] = questoes

        estado, _ = self._mutar_sessao_atomica(
            sid_alvo,
            usuario,
            _mutar,
            atualizar_ativa=(session_id is None),
        )
        return estado

    def limpar_lista(
        self,
        usuario: UsuarioAutenticado,
        *,
        session_id: str | None = None,
    ) -> EstadoSessaoLista:
        """Remove todas as questões da lista do usuário mantendo a sessão ativa."""
        estado_base = self.obter_ou_criar_sessao_ativa(usuario, session_id=session_id)

        def _mutar(dados: dict[str, Any]) -> None:
            dados["questoes"] = []

        estado, _ = self._mutar_sessao_atomica(
            estado_base.session_id,
            usuario,
            _mutar,
            atualizar_ativa=(session_id is None),
        )
        return estado
