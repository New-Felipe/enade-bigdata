"""Funções estatísticas e métricas de desempenho/confiabilidade para a Issue #53.

Método de percentis:
- Interpolação linear (NIST / Hyndman-Fan tipo R-7, equivalente a
  `numpy.percentile(..., method="linear")`), documentado para reprodutibilidade.
"""

from dataclasses import asdict, dataclass
import math
import statistics
from typing import Iterable, Mapping


def calcular_percentil(valores: Iterable[float], percentil: float) -> float:
    """Calcula o percentil `p` (0..100) por interpolação linear R-7."""
    if not 0.0 <= percentil <= 100.0:
        raise ValueError("Percentil deve estar no intervalo [0, 100].")

    ordenados = sorted(float(v) for v in valores)
    if not ordenados:
        raise ValueError("Não é possível calcular percentil de amostra vazia.")

    n = len(ordenados)
    if n == 1:
        return ordenados[0]

    indice = (percentil / 100.0) * (n - 1)
    inferior = math.floor(indice)
    superior = math.ceil(indice)
    if inferior == superior:
        return ordenados[inferior]

    frac = indice - inferior
    return ordenados[inferior] + frac * (ordenados[superior] - ordenados[inferior])


def segundos_para_ms(segundos: float) -> float:
    """Converte intervalo de segundos para milissegundos."""
    if not math.isfinite(segundos) or segundos < 0:
        raise ValueError("Duração em segundos deve ser finita e não negativa.")
    return segundos * 1000.0


def calcular_throughput(documentos_processados: int, duracao_segundos: float) -> float:
    """Calcula throughput em documentos por segundo (`documentos / duracao_s`)."""
    if documentos_processados < 0:
        raise ValueError("Quantidade de documentos não pode ser negativa.")
    if not math.isfinite(duracao_segundos) or duracao_segundos <= 0:
        raise ValueError("Duração em segundos deve ser finita e maior que zero.")
    return documentos_processados / duracao_segundos


def calcular_hit_rate(hits: int, misses: int) -> tuple[float, float]:
    """Calcula `hit_rate = hits / (hits + misses)` sem incluir bypass no denominador.

    Retorna `(razao_0_a_1, percentual_0_a_100)`.
    """
    if hits < 0 or misses < 0:
        raise ValueError("Contadores de hits e misses não podem ser negativos.")
    total = hits + misses
    if total == 0:
        return 0.0, 0.0
    razao = hits / total
    return round(razao, 6), round(razao * 100.0, 2)


def calcular_lag_total(
    offsets_fim: Mapping[int, int],
    offsets_confirmados: Mapping[int, int],
) -> tuple[dict[int, int], int]:
    """Calcula lag por partição (`max(0, end_offset - committed_offset)`) e lag total."""
    lag_por_particao: dict[int, int] = {}
    for particao, fim in sorted(offsets_fim.items()):
        confirmado = offsets_confirmados.get(particao, 0)
        if confirmado < 0:
            confirmado = 0
        lag_por_particao[int(particao)] = max(0, int(fim) - int(confirmado))
    return lag_por_particao, sum(lag_por_particao.values())


def calcular_variacao_percentual(valor_base: float, valor_comparado: float) -> float:
    """Calcula variação percentual `((comparado - base) / base) * 100`."""
    if not math.isfinite(valor_base) or valor_base <= 0:
        raise ValueError("Valor base deve ser finito e maior que zero.")
    return round(((valor_comparado - valor_base) / valor_base) * 100.0, 2)


@dataclass(frozen=True)
class ResumoLatencia:
    """Resumo estatístico padronizado de um cenário de latência HTTP."""

    cenario: str
    amostras_validas: int
    erros: int
    taxa_erro_pct: float
    duracao_total_s: float
    rps: float
    min_ms: float
    max_ms: float
    media_ms: float
    mediana_ms: float
    p50_ms: float
    p95_ms: float
    p99_ms: float
    desvio_padrao_ms: float

    def para_dict(self) -> dict[str, object]:
        return asdict(self)


def resumir_latencias(
    cenario: str,
    amostras_ms: Iterable[float],
    duracao_total_s: float,
    *,
    erros: int = 0,
) -> ResumoLatencia:
    """Gera estatísticas completas para uma lista de latências válidas em milissegundos."""
    lista = [float(x) for x in amostras_ms]
    if not lista:
        raise ValueError(f"Cenário '{cenario}' não possui amostras válidas de latência.")
    if not math.isfinite(duracao_total_s) or duracao_total_s <= 0:
        raise ValueError("Duração total deve ser finita e maior que zero.")
    if erros < 0:
        raise ValueError("Número de erros não pode ser negativo.")

    total_tentativas = len(lista) + erros
    p50 = calcular_percentil(lista, 50)
    desvio = statistics.stdev(lista) if len(lista) >= 2 else 0.0

    return ResumoLatencia(
        cenario=cenario,
        amostras_validas=len(lista),
        erros=erros,
        taxa_erro_pct=round((erros / total_tentativas) * 100.0, 2) if total_tentativas else 0.0,
        duracao_total_s=round(duracao_total_s, 4),
        rps=round(len(lista) / duracao_total_s, 2),
        min_ms=round(min(lista), 3),
        max_ms=round(max(lista), 3),
        media_ms=round(statistics.mean(lista), 3),
        mediana_ms=round(statistics.median(lista), 3),
        p50_ms=round(p50, 3),
        p95_ms=round(calcular_percentil(lista, 95), 3),
        p99_ms=round(calcular_percentil(lista, 99), 3),
        desvio_padrao_ms=round(desvio, 3),
    )
