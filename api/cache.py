"""Camada de cache de consultas no Redis com namespace, TTL, invalidação e métricas.

Estratégia de consistência e invalidação:
- Chaves determinísticas por namespace e versão lógica (epoch):
  `{prefix}:cache:v{epoch}:{recurso}:{hash_ou_id}`.
- Expiração garantida por TTL configurável (`CACHE_TTL_BUSCA_SEGUNDOS`,
  `CACHE_TTL_QUESTAO_SEGUNDOS`, `CACHE_TTL_ESTATISTICAS_SEGUNDOS`).
- Invalidação explícita O(1) via incremento atômico de `{prefix}:cache:epoch`
  (invalida buscas e estatísticas sem `KEYS *` bloqueante) combinada com
  remoção direta da chave de questão (`invalidar_questao`), acionável via
  endpoint autorizado (`POST /api/cache/invalidar`) ou gancho opcional pós-indexação
  do consumidor Kafka (`REDIS_INVALIDAR_NO_CONSUMO=true`).
- Consistência: quando somente o TTL está ativo (sem gatilho de invalidação no
  consumidor), o cache oferece consistência eventual limitada ao TTL configurado,
  não consistência absoluta.
- Segurança: o cache nunca substitui autenticação JWT nem autorização RBAC —
  as verificações de perfil ocorrem sempre antes de qualquer leitura de cache, e
  cada recurso possui namespace próprio.
"""

from dataclasses import dataclass
import hashlib
import json
import logging
import threading
from typing import Any

from redis.exceptions import RedisError

from api.redis_client import ConfiguracoesRedis, criar_cliente_redis, encerrar_cliente_redis

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class MetricasCache:
    """Snapshot de observabilidade básica do cache de consultas."""

    habilitado: bool
    hits: int
    misses: int
    bypass_errors: int
    invalidations: int
    hit_rate: float
    ttl_busca_segundos: int
    ttl_questao_segundos: int
    ttl_estatisticas_segundos: int


class CacheConsultas:
    """Gerencia leitura, escrita, invalidação e métricas de cache no Redis."""

    def __init__(
        self,
        cliente_redis: Any,
        config: ConfiguracoesRedis | None = None,
    ) -> None:
        self._redis = cliente_redis
        self._config = config or ConfiguracoesRedis()
        self._lock = threading.Lock()
        self._hits = 0
        self._misses = 0
        self._bypass_errors = 0
        self._invalidations = 0

    @property
    def habilitado(self) -> bool:
        return bool(self._config.enabled and self._config.cache_enabled and self._redis is not None)

    @property
    def chave_epoch(self) -> str:
        return f"{self._config.key_prefix}:cache:epoch"

    def _obter_epoch(self) -> int:
        bruto = self._redis.get(self.chave_epoch)
        if bruto is None:
            return 1
        try:
            valor = int(bruto)
            return valor if valor >= 1 else 1
        except (TypeError, ValueError):
            return 1

    def gerar_chave_busca(
        self,
        *,
        termo: str,
        ano: int | None,
        curso: str | None,
        tipo_questao: str | None,
        limite: int,
        epoch: int | None = None,
    ) -> str:
        """Gera chave determinística e namespaced para busca de questões."""
        versao = epoch if epoch is not None else self._obter_epoch()
        payload = {
            "termo": termo.strip(),
            "ano": ano,
            "curso": curso.strip() if isinstance(curso, str) else None,
            "tipo_questao": tipo_questao,
            "limite": limite,
        }
        digest = hashlib.sha256(
            json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        return f"{self._config.key_prefix}:cache:v{versao}:busca:{digest}"

    def gerar_chave_questao(
        self,
        questao_id: str,
        *,
        epoch: int | None = None,
    ) -> str:
        """Gera chave determinística e namespaced para questão individual."""
        versao = epoch if epoch is not None else self._obter_epoch()
        return f"{self._config.key_prefix}:cache:v{versao}:questao:{questao_id}"

    def gerar_chave_estatisticas(
        self,
        *,
        escopo_perfil: str = "professor",
        epoch: int | None = None,
    ) -> str:
        """Gera chave namespaced separada por escopo de permissão para estatísticas."""
        versao = epoch if epoch is not None else self._obter_epoch()
        return f"{self._config.key_prefix}:cache:v{versao}:estatisticas:{escopo_perfil}"

    def _registrar_hit(self) -> None:
        with self._lock:
            self._hits += 1

    def _registrar_miss(self) -> None:
        with self._lock:
            self._misses += 1

    def _registrar_erro(self) -> None:
        with self._lock:
            self._bypass_errors += 1

    def _registrar_invalidacao(self) -> None:
        with self._lock:
            self._invalidations += 1

    def obter_json(self, chave: str) -> tuple[dict[str, Any] | None, str]:
        """Recupera payload JSON do cache.

        Retorna `(dados, status)` onde `status` é `"HIT"`, `"MISS"` ou `"BYPASS"`.
        """
        if not self.habilitado:
            return None, "BYPASS"

        try:
            bruto = self._redis.get(chave)
        except (RedisError, OSError) as erro:
            self._registrar_erro()
            logger.warning(
                "Cache Redis indisponível na leitura | erro=%s",
                type(erro).__name__,
            )
            return None, "BYPASS"

        if bruto is None:
            self._registrar_miss()
            return None, "MISS"

        try:
            dados = json.loads(bruto)
            if not isinstance(dados, dict):
                self._registrar_miss()
                return None, "MISS"
        except (TypeError, ValueError):
            self._registrar_miss()
            return None, "MISS"

        self._registrar_hit()
        return dados, "HIT"

    def armazenar_json(self, chave: str, payload: dict[str, Any], ttl_segundos: int) -> bool:
        """Armazena payload JSON com TTL obrigatório, tolerando indisponibilidade do Redis."""
        if not self.habilitado:
            return False

        try:
            serializado = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
            self._redis.set(chave, serializado, ex=ttl_segundos)
            return True
        except (RedisError, OSError, TypeError, ValueError) as erro:
            self._registrar_erro()
            logger.warning(
                "Cache Redis indisponível na escrita | erro=%s",
                type(erro).__name__,
            )
            return False

    def obter_busca(
        self,
        *,
        termo: str,
        ano: int | None,
        curso: str | None,
        tipo_questao: str | None,
        limite: int,
    ) -> tuple[dict[str, Any] | None, str, str | None]:
        """Consulta cache de busca e retorna `(dados, status, chave)`."""
        if not self.habilitado:
            return None, "BYPASS", None
        try:
            chave = self.gerar_chave_busca(
                termo=termo,
                ano=ano,
                curso=curso,
                tipo_questao=tipo_questao,
                limite=limite,
            )
        except (RedisError, OSError) as erro:
            self._registrar_erro()
            logger.warning("Falha ao resolver versão do cache | erro=%s", type(erro).__name__)
            return None, "BYPASS", None
        dados, status_cache = self.obter_json(chave)
        return dados, status_cache, chave

    def armazenar_busca(self, chave: str | None, payload: dict[str, Any]) -> bool:
        if not chave:
            return False
        return self.armazenar_json(chave, payload, self._config.cache_ttl_busca)

    def obter_questao(self, questao_id: str) -> tuple[dict[str, Any] | None, str, str | None]:
        if not self.habilitado:
            return None, "BYPASS", None
        try:
            chave = self.gerar_chave_questao(questao_id)
        except (RedisError, OSError) as erro:
            self._registrar_erro()
            logger.warning("Falha ao resolver versão do cache | erro=%s", type(erro).__name__)
            return None, "BYPASS", None
        dados, status_cache = self.obter_json(chave)
        return dados, status_cache, chave

    def armazenar_questao(self, chave: str | None, payload: dict[str, Any]) -> bool:
        if not chave:
            return False
        return self.armazenar_json(chave, payload, self._config.cache_ttl_questao)

    def obter_estatisticas(
        self,
        *,
        escopo_perfil: str = "professor",
    ) -> tuple[dict[str, Any] | None, str, str | None]:
        if not self.habilitado:
            return None, "BYPASS", None
        try:
            chave = self.gerar_chave_estatisticas(escopo_perfil=escopo_perfil)
        except (RedisError, OSError) as erro:
            self._registrar_erro()
            logger.warning("Falha ao resolver versão do cache | erro=%s", type(erro).__name__)
            return None, "BYPASS", None
        dados, status_cache = self.obter_json(chave)
        return dados, status_cache, chave

    def armazenar_estatisticas(self, chave: str | None, payload: dict[str, Any]) -> bool:
        if not chave:
            return False
        return self.armazenar_json(chave, payload, self._config.cache_ttl_estatisticas)

    def invalidar_questao(self, questao_id: str) -> int:
        """Remove a questão específica e avança o epoch global para invalidar buscas/estatísticas."""
        if not self.habilitado:
            return 0
        try:
            epoch_atual = self._obter_epoch()
            chave_item = self.gerar_chave_questao(questao_id, epoch=epoch_atual)
            self._redis.delete(chave_item)
            if self._redis.get(self.chave_epoch) is None:
                self._redis.set(self.chave_epoch, "1", nx=True)
            novo_epoch = int(self._redis.incr(self.chave_epoch))
            self._registrar_invalidacao()
            logger.info(
                "Cache invalidado após atualização de questão | questao_id=%s novo_epoch=%d",
                questao_id,
                novo_epoch,
            )
            return novo_epoch
        except (RedisError, OSError) as erro:
            self._registrar_erro()
            logger.warning(
                "Falha ao invalidar cache de questão | erro=%s",
                type(erro).__name__,
            )
            return 0

    def invalidar_tudo(self) -> int:
        """Invalida atomicamente todas as entradas de cache incrementando o epoch."""
        if not self.habilitado:
            return 0
        try:
            if self._redis.get(self.chave_epoch) is None:
                self._redis.set(self.chave_epoch, "1", nx=True)
            novo_epoch = int(self._redis.incr(self.chave_epoch))
            self._registrar_invalidacao()
            logger.info("Cache de consultas invalidado globalmente | novo_epoch=%d", novo_epoch)
            return novo_epoch
        except (RedisError, OSError) as erro:
            self._registrar_erro()
            logger.warning(
                "Falha ao invalidar cache global | erro=%s",
                type(erro).__name__,
            )
            return 0

    def obter_metricas(self) -> MetricasCache:
        """Retorna métricas acumuladas de cache para observabilidade e benchmarks."""
        with self._lock:
            hits = self._hits
            misses = self._misses
            bypass_errors = self._bypass_errors
            invalidations = self._invalidations
        total = hits + misses
        hit_rate = round(hits / total, 4) if total > 0 else 0.0
        return MetricasCache(
            habilitado=self.habilitado,
            hits=hits,
            misses=misses,
            bypass_errors=bypass_errors,
            invalidations=invalidations,
            hit_rate=hit_rate,
            ttl_busca_segundos=self._config.cache_ttl_busca,
            ttl_questao_segundos=self._config.cache_ttl_questao,
            ttl_estatisticas_segundos=self._config.cache_ttl_estatisticas,
        )


def invalidar_cache_apos_indexacao(
    questao_id: str,
    config: ConfiguracoesRedis | None = None,
) -> bool:
    """Gancho opcional e tolerante a falhas para invalidação pelo consumidor Kafka.

    Nunca propaga exceção de Redis para não comprometer o commit de offsets Kafka.
    """
    cliente = None
    try:
        cliente = criar_cliente_redis(config)
        if cliente is None:
            return False
        cache = CacheConsultas(cliente, config)
        return cache.invalidar_questao(questao_id) > 0
    except Exception as erro:
        logger.warning(
            "Invalidação de cache pós-indexação ignorada (best-effort) | erro=%s",
            type(erro).__name__,
        )
        return False
    finally:
        encerrar_cliente_redis(cliente)
