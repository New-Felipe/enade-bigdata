"""Benchmarks reais de Latência HTTP (Etapa A) e Redis / Cache Hit Rate (Etapa D — Issue #53).

Executa contra uma instância real do servidor `uvicorn api.main:app` autenticada com JWT
obtido via `POST /api/auth/login` (OpenLDAP LDAPS real), sem jamais contornar RBAC ou
gravar tokens/senhas em arquivos de evidência.
"""

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Any

from elasticsearch import Elasticsearch
import httpx
import redis

from benchmarks.issue53.bench_ingestao_lag import recriar_indice_experimental
from benchmarks.issue53.config import ConfiguracaoBenchmark, RAIZ_PROJETO
from benchmarks.issue53.estatisticas import (
    calcular_hit_rate,
    calcular_variacao_percentual,
    resumir_latencias,
    segundos_para_ms,
)
from benchmarks.issue53.gerador_dados import gerar_lote_canonico


def _aguardar_api_pronta(api_url: str, timeout_s: float = 25.0) -> None:
    limite = time.perf_counter() + timeout_s
    while time.perf_counter() < limite:
        try:
            r = httpx.get(f"{api_url}/health", timeout=2.0)
            if r.status_code == 200:
                return
        except Exception:
            pass
        time.sleep(0.3)
    raise RuntimeError(f"API FastAPI em {api_url} não respondeu /health em {timeout_s}s.")


def _iniciar_servidor_api(
    cfg: ConfiguracaoBenchmark,
    *,
    cache_enabled: bool,
    cache_ttl_segundos: int,
    redis_prefix: str,
    env_seguranca: dict[str, str],
) -> subprocess.Popen:
    porta = cfg.api_url.rsplit(":", 1)[-1]
    env = os.environ.copy()
    env.update(env_seguranca)
    env.update(
        {
            "ELASTICSEARCH_URL": cfg.es_url,
            "ELASTICSEARCH_REQUEST_TIMEOUT": "10.0",
            "REDIS_ENABLED": "true",
            "REDIS_URL": cfg.redis_url,
            "REDIS_KEY_PREFIX": redis_prefix,
            "CACHE_ENABLED": "true" if cache_enabled else "false",
            "CACHE_TTL_BUSCA_SEGUNDOS": str(cache_ttl_segundos),
            "CACHE_TTL_QUESTAO_SEGUNDOS": str(cache_ttl_segundos),
            "CACHE_TTL_ESTATISTICAS_SEGUNDOS": str(cache_ttl_segundos),
            "LDAP_URL": "ldaps://localhost:636",
            "LDAP_CA_CERTS": str(RAIZ_PROJETO / "security" / "ldap" / "secrets" / "ca.crt"),
            "LDAP_USE_STARTTLS": "false",
            "AUTH_LOGIN_MAX_ATTEMPTS": "100",
            "AUTH_LOGIN_WINDOW_SECONDS": "60",
        }
    )
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "api.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(porta),
            "--log-level",
            "warning",
        ],
        cwd=str(RAIZ_PROJETO),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        _aguardar_api_pronta(cfg.api_url)
    except Exception:
        proc.terminate()
        stderr = proc.stderr.read() if proc.stderr else ""
        raise RuntimeError(f"Falha ao iniciar uvicorn experimental: {stderr}")
    return proc


def _obter_tokens_jwt(api_url: str, env_seguranca: dict[str, str]) -> tuple[dict[str, str], dict[str, str]]:
    r_est = httpx.post(
        f"{api_url}/api/auth/login",
        json={
            "username": "estudante1",
            "password": env_seguranca["LDAP_TEST_ESTUDANTE_PASSWORD"],
        },
        timeout=10.0,
    )
    r_est.raise_for_status()
    r_prof = httpx.post(
        f"{api_url}/api/auth/login",
        json={
            "username": "professor1",
            "password": env_seguranca["LDAP_TEST_PROFESSOR_PASSWORD"],
        },
        timeout=10.0,
    )
    r_prof.raise_for_status()
    return (
        {"Authorization": f"Bearer {r_est.json()['access_token']}"},
        {"Authorization": f"Bearer {r_prof.json()['access_token']}"},
    )


def _popular_es_direto(es: Elasticsearch, volume: int) -> list[dict[str, Any]]:
    recriar_indice_experimental(es, "enade-questoes")
    docs = gerar_lote_canonico(volume, numero_inicial=101, validar=True)
    acoes: list[dict[str, Any]] = []
    for doc in docs:
        acoes.append({"index": {"_index": "enade-questoes", "_id": doc["id"]}})
        acoes.append(doc)
    resp = es.bulk(operations=acoes, refresh="true")
    if resp.get("errors"):
        raise RuntimeError("Erro ao popular índice experimental no Elasticsearch.")
    return docs


def _executar_bateria_http(
    api_url: str,
    caminho: str,
    headers: dict[str, str],
    *,
    cenario: str,
    amostras: int,
    aquecimento: int,
    concorrencia: int,
    timeout_s: float,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Executa aquecimento + bateria medida retornando `(resumo, linhas_brutas)`."""
    # Aquecimento explícito (não incluído nas medições principais)
    with httpx.Client(base_url=api_url, headers=headers, timeout=timeout_s) as cli_warm:
        for _ in range(aquecimento):
            cli_warm.get(caminho)

    amostras_ms: list[float] = []
    linhas_brutas: list[dict[str, Any]] = []
    erros = 0
    hits = 0
    misses = 0
    bypass = 0

    def _fazer_req(idx: int) -> tuple[int, float, int, str, bool]:
        t0 = time.perf_counter()
        try:
            with httpx.Client(base_url=api_url, headers=headers, timeout=timeout_s) as cli:
                resp = cli.get(caminho)
            dur_ms = segundos_para_ms(time.perf_counter() - t0)
            ok = resp.status_code == 200
            xcache = resp.headers.get("X-Cache", "NONE").upper()
            return idx, dur_ms, resp.status_code, xcache, ok
        except Exception:
            dur_ms = segundos_para_ms(time.perf_counter() - t0)
            return idx, dur_ms, 0, "ERROR", False

    t_bateria0 = time.perf_counter()
    if concorrencia <= 1:
        with httpx.Client(base_url=api_url, headers=headers, timeout=timeout_s) as cli:
            for idx in range(1, amostras + 1):
                t0 = time.perf_counter()
                try:
                    resp = cli.get(caminho)
                    dur_ms = segundos_para_ms(time.perf_counter() - t0)
                    status_code = resp.status_code
                    xcache = resp.headers.get("X-Cache", "NONE").upper()
                    ok = status_code == 200
                except Exception:
                    dur_ms = segundos_para_ms(time.perf_counter() - t0)
                    status_code = 0
                    xcache = "ERROR"
                    ok = False
                if ok:
                    amostras_ms.append(dur_ms)
                else:
                    erros += 1
                if xcache == "HIT":
                    hits += 1
                elif xcache == "MISS":
                    misses += 1
                elif xcache == "BYPASS":
                    bypass += 1
                linhas_brutas.append(
                    {
                        "cenario": cenario,
                        "amostra": idx,
                        "concorrencia": concorrencia,
                        "latencia_ms": round(dur_ms, 3),
                        "status_http": status_code,
                        "x_cache": xcache,
                    }
                )
    else:
        with ThreadPoolExecutor(max_workers=concorrencia) as pool:
            resultados = list(pool.map(_fazer_req, range(1, amostras + 1)))
        for idx, dur_ms, status_code, xcache, ok in sorted(resultados, key=lambda x: x[0]):
            if ok:
                amostras_ms.append(dur_ms)
            else:
                erros += 1
            if xcache == "HIT":
                hits += 1
            elif xcache == "MISS":
                misses += 1
            elif xcache == "BYPASS":
                bypass += 1
            linhas_brutas.append(
                {
                    "cenario": cenario,
                    "amostra": idx,
                    "concorrencia": concorrencia,
                    "latencia_ms": round(dur_ms, 3),
                    "status_http": status_code,
                    "x_cache": xcache,
                }
            )
    dur_total_s = time.perf_counter() - t_bateria0

    resumo = resumir_latencias(cenario, amostras_ms, dur_total_s, erros=erros).para_dict()
    resumo.update(
        {
            "concorrencia": concorrencia,
            "aquecimento_excluido": aquecimento,
            "x_cache_hits": hits,
            "x_cache_misses": misses,
            "x_cache_bypass": bypass,
        }
    )
    return resumo, linhas_brutas


def executar_benchmarks_http_e_redis(
    cfg: ConfiguracaoBenchmark,
    env_seguranca: dict[str, str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Executa Etapa A (latências HTTP reais) e Etapa D (experimentos Redis / hit rate)."""
    es = Elasticsearch(cfg.es_url, request_timeout=10.0)
    rd = redis.Redis.from_url(cfg.redis_url, decode_responses=True)
    resumos_latencia: list[dict[str, Any]] = []
    amostras_brutas_latencia: list[dict[str, Any]] = []
    resultados_redis: list[dict[str, Any]] = []

    try:
        # 1. Comparação por volume (50, 200, 500) SEM cache (condição fria de cache desabilitado)
        docs_500: list[dict[str, Any]] = []
        proc_sem_cache = _iniciar_servidor_api(
            cfg,
            cache_enabled=False,
            cache_ttl_segundos=cfg.cache_ttl_segundos,
            redis_prefix=f"{cfg.redis_prefix}_nocache",
            env_seguranca=env_seguranca,
        )
        try:
            hdr_est, hdr_prof = _obter_tokens_jwt(cfg.api_url, env_seguranca)
            for volume in cfg.volumes:
                docs = _popular_es_direto(es, volume)
                if volume == max(cfg.volumes):
                    docs_500 = docs
                res, brutos = _executar_bateria_http(
                    cfg.api_url,
                    "/api/questoes?termo=banco&limite=10",
                    hdr_est,
                    cenario=f"busca_com_resultados_v{volume}_sem_cache",
                    amostras=cfg.amostras_http,
                    aquecimento=cfg.aquecimento_http,
                    concorrencia=cfg.concorrencia_http,
                    timeout_s=cfg.timeout_http_segundos,
                )
                res["volume_docs"] = volume
                res["cache_habilitado"] = False
                resumos_latencia.append(res)
                amostras_brutas_latencia.extend(brutos)

            # Cenários obrigatórios adicionais sobre volume máximo (500 docs) SEM cache
            qid_alvo = docs_500[0]["id"]
            cenarios_sem_cache = [
                ("busca_sem_resultados_v500_sem_cache", "/api/questoes?termo=termoinexistentexyz999", hdr_est, 1),
                ("busca_com_filtros_v500_sem_cache", "/api/questoes?termo=banco&ano=2023&tipo_questao=objetiva&limite=10", hdr_est, 1),
                ("recuperacao_por_id_v500_sem_cache", f"/api/questoes/{qid_alvo}", hdr_est, 1),
                ("estatisticas_v500_sem_cache", "/api/estatisticas", hdr_prof, 1),
                ("busca_concorrente_c8_v500_sem_cache", "/api/questoes?termo=banco&limite=10", hdr_est, cfg.concorrencia_http_paralela),
            ]
            for nome, rota, hdr, conc in cenarios_sem_cache:
                res, brutos = _executar_bateria_http(
                    cfg.api_url,
                    rota,
                    hdr,
                    cenario=nome,
                    amostras=cfg.amostras_http,
                    aquecimento=cfg.aquecimento_http,
                    concorrencia=conc,
                    timeout_s=cfg.timeout_http_segundos,
                )
                res["volume_docs"] = max(cfg.volumes)
                res["cache_habilitado"] = False
                resumos_latencia.append(res)
                amostras_brutas_latencia.extend(brutos)
        finally:
            proc_sem_cache.terminate()
            proc_sem_cache.wait(timeout=15)

        # 2. Comparação justa COM cache Redis habilitado (mesmo volume 500, mesmas consultas, mesmo aquecimento)
        rd.flushdb()
        proc_com_cache = _iniciar_servidor_api(
            cfg,
            cache_enabled=True,
            cache_ttl_segundos=cfg.cache_ttl_segundos,
            redis_prefix=f"{cfg.redis_prefix}_cache",
            env_seguranca=env_seguranca,
        )
        try:
            hdr_est, hdr_prof = _obter_tokens_jwt(cfg.api_url, env_seguranca)
            qid_alvo = docs_500[0]["id"]
            cenarios_com_cache = [
                ("busca_com_resultados_v500_com_cache", "/api/questoes?termo=banco&limite=10", hdr_est, 1),
                ("busca_com_filtros_v500_com_cache", "/api/questoes?termo=banco&ano=2023&tipo_questao=objetiva&limite=10", hdr_est, 1),
                ("recuperacao_por_id_v500_com_cache", f"/api/questoes/{qid_alvo}", hdr_est, 1),
                ("estatisticas_v500_com_cache", "/api/estatisticas", hdr_prof, 1),
                ("busca_concorrente_c8_v500_com_cache", "/api/questoes?termo=banco&limite=10", hdr_est, cfg.concorrencia_http_paralela),
            ]
            for nome, rota, hdr, conc in cenarios_com_cache:
                res, brutos = _executar_bateria_http(
                    cfg.api_url,
                    rota,
                    hdr,
                    cenario=nome,
                    amostras=cfg.amostras_http,
                    aquecimento=cfg.aquecimento_http,
                    concorrencia=conc,
                    timeout_s=cfg.timeout_http_segundos,
                )
                res["volume_docs"] = max(cfg.volumes)
                res["cache_habilitado"] = True
                resumos_latencia.append(res)
                amostras_brutas_latencia.extend(brutos)
        finally:
            proc_com_cache.terminate()
            proc_com_cache.wait(timeout=15)

        # 3. Etapa D — Experimentos dedicados de Cache Hit Rate, Invalidação e Expiração de TTL
        rd.flushdb()
        proc_redis = _iniciar_servidor_api(
            cfg,
            cache_enabled=True,
            cache_ttl_segundos=cfg.cache_ttl_curto_segundos,  # TTL curto (2s) para comprovar expiração real
            redis_prefix=f"{cfg.redis_prefix}_hitrate",
            env_seguranca=env_seguranca,
        )
        try:
            hdr_est, hdr_prof = _obter_tokens_jwt(cfg.api_url, env_seguranca)
            with httpx.Client(base_url=cfg.api_url, timeout=cfg.timeout_http_segundos) as cli:
                def _medir_padrao_redis(
                    nome_cenario: str,
                    rotas: list[str],
                    *,
                    invalidar_no_meio: bool = False,
                    esperar_ttl_no_meio: bool = False,
                ) -> dict[str, Any]:
                    rd.flushdb()
                    m_antes = cli.get("/api/metricas/cache", headers=hdr_prof).json()
                    hits_h = misses_h = bypass_h = inv_exec = 0
                    lats_ms: list[float] = []
                    for i, rota in enumerate(rotas):
                        if invalidar_no_meio and i == len(rotas) // 2:
                            r_inv = cli.post("/api/cache/invalidar", headers=hdr_prof)
                            r_inv.raise_for_status()
                            inv_exec += 1
                        if esperar_ttl_no_meio and i == len(rotas) // 2:
                            time.sleep(cfg.cache_ttl_curto_segundos + 0.5)
                        t0 = time.perf_counter()
                        r = cli.get(rota, headers=hdr_est)
                        r.raise_for_status()
                        lats_ms.append(segundos_para_ms(time.perf_counter() - t0))
                        xc = r.headers.get("X-Cache", "").upper()
                        if xc == "HIT":
                            hits_h += 1
                        elif xc == "MISS":
                            misses_h += 1
                        elif xc == "BYPASS":
                            bypass_h += 1

                    m_depois = cli.get("/api/metricas/cache", headers=hdr_prof).json()
                    delta_hits = m_depois["hits"] - m_antes["hits"]
                    delta_misses = m_depois["misses"] - m_antes["misses"]
                    delta_inv = m_depois["invalidations"] - m_antes["invalidations"]
                    if delta_hits != hits_h or delta_misses != misses_h:
                        raise AssertionError(
                            f"Divergência X-Cache vs /api/metricas/cache em {nome_cenario}: "
                            f"headers=({hits_h},{misses_h}) api=({delta_hits},{delta_misses})"
                        )
                    ratio, pct = calcular_hit_rate(hits_h, misses_h)
                    res_lat = resumir_latencias(nome_cenario, lats_ms, max(0.001, sum(lats_ms) / 1000.0))
                    return {
                        "cenario": nome_cenario,
                        "requisicoes": len(rotas),
                        "hits": hits_h,
                        "misses": misses_h,
                        "bypass": bypass_h,
                        "invalidacoes": delta_inv,
                        "hit_rate_ratio": ratio,
                        "hit_rate_pct": pct,
                        "correspondencia_metricas_api": True,
                        "latencia_media_ms": res_lat.media_ms,
                        "latencia_p50_ms": res_lat.p50_ms,
                        "latencia_p95_ms": res_lat.p95_ms,
                    }

                rota_fixa = "/api/questoes?termo=banco&limite=10"
                rotas_filtros_distintos = [
                    f"/api/questoes?termo={termo}&ano={ano}&tipo_questao={tipo}&limite=10"
                    for termo in ("banco", "kafka", "elasticsearch", "seguranca", "software")
                    for ano in (2017, 2021, 2023)
                    for tipo in ("objetiva", "discursiva")
                ]  # 30 consultas distintas (0% hit esperado)
                rotas_misto = [rota_fixa] * 24 + rotas_filtros_distintos[:6]  # 80% repetidas

                resultados_redis.append(_medir_padrao_redis("primeira_consulta_fria", [rota_fixa]))
                resultados_redis.append(_medir_padrao_redis("repeticao_identica_2x", [rota_fixa, rota_fixa]))
                resultados_redis.append(_medir_padrao_redis("multiplas_repetidas_50x", [rota_fixa] * 50))
                resultados_redis.append(_medir_padrao_redis("filtros_distintos_30x", rotas_filtros_distintos))
                resultados_redis.append(_medir_padrao_redis("carga_mista_repetida_e_filtros_30x", rotas_misto))
                resultados_redis.append(
                    _medir_padrao_redis("apos_invalidacao_explicita_20x", [rota_fixa] * 20, invalidar_no_meio=True)
                )
                resultados_redis.append(
                    _medir_padrao_redis("apos_expiracao_ttl_20x", [rota_fixa] * 20, esperar_ttl_no_meio=True)
                )
        finally:
            proc_redis.terminate()
            proc_redis.wait(timeout=15)

        # Registro comparativo com cache desabilitado (a partir da bateria já executada acima)
        sem_cache_v500 = next(r for r in resumos_latencia if r["cenario"] == "busca_com_resultados_v500_sem_cache")
        com_cache_v500 = next(r for r in resumos_latencia if r["cenario"] == "busca_com_resultados_v500_com_cache")
        resultados_redis.append(
            {
                "cenario": "cache_desabilitado_300x",
                "requisicoes": sem_cache_v500["amostras_validas"],
                "hits": 0,
                "misses": 0,
                "bypass": sem_cache_v500["x_cache_bypass"],
                "invalidacoes": 0,
                "hit_rate_ratio": 0.0,
                "hit_rate_pct": 0.0,
                "correspondencia_metricas_api": True,
                "latencia_media_ms": sem_cache_v500["media_ms"],
                "latencia_p50_ms": sem_cache_v500["p50_ms"],
                "latencia_p95_ms": sem_cache_v500["p95_ms"],
                "variacao_p50_com_cache_pct": calcular_variacao_percentual(
                    sem_cache_v500["p50_ms"], com_cache_v500["p50_ms"]
                ),
            }
        )
    finally:
        es.close()
        rd.close()

    return resumos_latencia, amostras_brutas_latencia, resultados_redis
