"""Proteção contra força bruta em tentativas de login com memória limitada (Issue #51)."""

from collections import OrderedDict, deque
from threading import Lock
import time
from typing import Callable

DEFAULT_MAX_ENTRADAS_MEMORIA = 10_000


class LimiteTentativasExcedidoError(Exception):
    """Excedido o limite de tentativas de login na janela configurada."""


class LimitadorTaxaLogin:
    """Controla tentativas de login por janela deslizante em memória com limpeza e teto."""

    def __init__(
        self,
        max_tentativas: int = 5,
        janela_segundos: int = 60,
        max_entradas: int = DEFAULT_MAX_ENTRADAS_MEMORIA,
        relogio: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_tentativas < 1:
            raise ValueError("max_tentativas deve ser maior ou igual a 1.")
        if janela_segundos < 1:
            raise ValueError("janela_segundos deve ser maior ou igual a 1.")
        if max_entradas < 1:
            raise ValueError("max_entradas deve ser maior ou igual a 1.")

        self._max_tentativas = max_tentativas
        self._janela_segundos = janela_segundos
        self._max_por_ip = max(max_tentativas * 3, max_tentativas)
        self._max_entradas = max_entradas
        self._relogio = relogio
        self._tentativas_usuario: OrderedDict[tuple[str, str], deque[float]] = OrderedDict()
        self._tentativas_ip: OrderedDict[str, deque[float]] = OrderedDict()
        self._lock = Lock()

    def _limpar_expiradas(self, fila: deque[float], agora: float) -> None:
        limite = agora - self._janela_segundos
        while fila and fila[0] <= limite:
            fila.popleft()

    def _purgar_dicionario(
        self,
        mapa: OrderedDict,
        agora: float,
    ) -> None:
        """Remove chaves expiradas e garante que o total respeite `_max_entradas`."""
        chaves_remover = []
        for chave, fila in mapa.items():
            self._limpar_expiradas(fila, agora)
            if not fila:
                chaves_remover.append(chave)
        for chave in chaves_remover:
            mapa.pop(chave, None)

        while len(mapa) >= self._max_entradas:
            mapa.popitem(last=False)

    def total_chaves_ativas(self) -> tuple[int, int]:
        """Retorna (qtd_chaves_usuario, qtd_chaves_ip) atualmente mantidas em memória."""
        with self._lock:
            return len(self._tentativas_usuario), len(self._tentativas_ip)

    def verificar_permitido(self, cliente_ip: str, username: str) -> None:
        """Lança LimiteTentativasExcedidoError se a taxa foi excedida."""
        agora = self._relogio()
        chave_usuario = (cliente_ip, username.lower())
        with self._lock:
            fila_usuario = self._tentativas_usuario.get(chave_usuario)
            if fila_usuario is not None:
                self._limpar_expiradas(fila_usuario, agora)
                if not fila_usuario:
                    self._tentativas_usuario.pop(chave_usuario, None)
                elif len(fila_usuario) >= self._max_tentativas:
                    raise LimiteTentativasExcedidoError(
                        "Muitas tentativas de autenticação. Tente novamente mais tarde."
                    )

            fila_ip = self._tentativas_ip.get(cliente_ip)
            if fila_ip is not None:
                self._limpar_expiradas(fila_ip, agora)
                if not fila_ip:
                    self._tentativas_ip.pop(cliente_ip, None)
                elif len(fila_ip) >= self._max_por_ip:
                    raise LimiteTentativasExcedidoError(
                        "Muitas tentativas de autenticação. Tente novamente mais tarde."
                    )

    def registrar_falha(self, cliente_ip: str, username: str) -> None:
        """Registra uma tentativa de autenticação malsucedida com teto de memória."""
        agora = self._relogio()
        chave_usuario = (cliente_ip, username.lower())
        with self._lock:
            if (
                chave_usuario not in self._tentativas_usuario
                and len(self._tentativas_usuario) >= self._max_entradas
            ):
                self._purgar_dicionario(self._tentativas_usuario, agora)

            fila_usuario = self._tentativas_usuario.get(chave_usuario)
            if fila_usuario is None:
                fila_usuario = deque()
                self._tentativas_usuario[chave_usuario] = fila_usuario
            else:
                self._limpar_expiradas(fila_usuario, agora)
                self._tentativas_usuario.move_to_end(chave_usuario)
            fila_usuario.append(agora)

            if (
                cliente_ip not in self._tentativas_ip
                and len(self._tentativas_ip) >= self._max_entradas
            ):
                self._purgar_dicionario(self._tentativas_ip, agora)

            fila_ip = self._tentativas_ip.get(cliente_ip)
            if fila_ip is None:
                fila_ip = deque()
                self._tentativas_ip[cliente_ip] = fila_ip
            else:
                self._limpar_expiradas(fila_ip, agora)
                self._tentativas_ip.move_to_end(cliente_ip)
            fila_ip.append(agora)

    def registrar_sucesso(self, cliente_ip: str, username: str) -> None:
        """Limpa o histórico de falhas do par (IP, usuário) após login válido."""
        chave_usuario = (cliente_ip, username.lower())
        with self._lock:
            self._tentativas_usuario.pop(chave_usuario, None)
