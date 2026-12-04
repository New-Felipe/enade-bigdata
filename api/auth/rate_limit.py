"""Proteção simples contra força bruta em tentativas de login (Issue #51)."""

from collections import deque
from threading import Lock
import time


class LimiteTentativasExcedidoError(Exception):
    """Excedido o limite de tentativas de login na janela configurada."""


class LimitadorTaxaLogin:
    """Controla tentativas de login por janela deslizante em memória."""

    def __init__(
        self,
        max_tentativas: int = 5,
        janela_segundos: int = 60,
    ) -> None:
        self._max_tentativas = max_tentativas
        self._janela_segundos = janela_segundos
        self._max_por_ip = max(max_tentativas * 3, max_tentativas)
        self._tentativas_usuario: dict[tuple[str, str], deque[float]] = {}
        self._tentativas_ip: dict[str, deque[float]] = {}
        self._lock = Lock()

    def _limpar_expiradas(self, fila: deque[float], agora: float) -> None:
        limite = agora - self._janela_segundos
        while fila and fila[0] <= limite:
            fila.popleft()

    def verificar_permitido(self, cliente_ip: str, username: str) -> None:
        """Lança LimiteTentativasExcedidoError se a taxa foi excedida."""
        agora = time.monotonic()
        chave_usuario = (cliente_ip, username.lower())
        with self._lock:
            fila_usuario = self._tentativas_usuario.get(chave_usuario)
            if fila_usuario is not None:
                self._limpar_expiradas(fila_usuario, agora)
                if len(fila_usuario) >= self._max_tentativas:
                    raise LimiteTentativasExcedidoError(
                        "Muitas tentativas de autenticação. Tente novamente mais tarde."
                    )

            fila_ip = self._tentativas_ip.get(cliente_ip)
            if fila_ip is not None:
                self._limpar_expiradas(fila_ip, agora)
                if len(fila_ip) >= self._max_por_ip:
                    raise LimiteTentativasExcedidoError(
                        "Muitas tentativas de autenticação. Tente novamente mais tarde."
                    )

    def registrar_falha(self, cliente_ip: str, username: str) -> None:
        """Registra uma tentativa de autenticação malsucedida."""
        agora = time.monotonic()
        chave_usuario = (cliente_ip, username.lower())
        with self._lock:
            fila_usuario = self._tentativas_usuario.setdefault(chave_usuario, deque())
            self._limpar_expiradas(fila_usuario, agora)
            fila_usuario.append(agora)

            fila_ip = self._tentativas_ip.setdefault(cliente_ip, deque())
            self._limpar_expiradas(fila_ip, agora)
            fila_ip.append(agora)

    def registrar_sucesso(self, cliente_ip: str, username: str) -> None:
        """Limpa o histórico de falhas do par (IP, usuário) após login válido."""
        chave_usuario = (cliente_ip, username.lower())
        with self._lock:
            self._tentativas_usuario.pop(chave_usuario, None)
