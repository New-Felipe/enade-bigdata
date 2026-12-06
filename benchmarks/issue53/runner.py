"""Orquestrador CLI dos experimentos reais de desempenho e resiliência da Issue #53."""

import argparse
import csv
import json
from pathlib import Path
import statistics
import sys
from typing import Any

from benchmarks.issue53.bench_http_redis import executar_benchmarks_http_e_redis
from benchmarks.issue53.bench_ingestao_lag import executar_benchmark_ingestao_e_lag
from benchmarks.issue53.bench_resiliencia import executar_experimento_resiliencia
from benchmarks.issue53.config import (
    ConfiguracaoBenchmark,
    DIR_EVIDENCIAS_PADRAO,
    coletar_inventario_ambiente,
)
from benchmarks.issue53.graficos import gerar_todos_graficos


def salvar_csv(caminho: Path, linhas: list[dict[str, Any]]) -> None:
    if not linhas:
        raise ValueError(f"Tentativa de gravar CSV vazio em {caminho}.")
    caminho.parent.mkdir(parents=True, exist_ok=True)
    chaves: list[str] = []
    for linha in linhas:
        for k in linha.keys():
            if k not in chaves:
                chaves.append(k)
    with caminho.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=chaves)
        writer.writeheader()
        writer.writerows(linhas)


def consolidar_throughput(linhas: list[dict[str, Any]]) -> list[dict[str, Any]]:
    volumes = sorted({int(r["volume"]) for r in linhas})
    consolidado: list[dict[str, Any]] = []
    for vol in volumes:
        sub = [r for r in linhas if int(r["volume"]) == vol]
        consolidado.append(
            {
                "volume": vol,
                "repeticoes": len(sub),
                "publicados_medio": round(statistics.mean(r["publicados"] for r in sub), 2),
                "consumidos_medio": round(statistics.mean(r["consumidos"] for r in sub), 2),
                "indexados_medio": round(statistics.mean(r["indexados"] for r in sub), 2),
                "erros_total": sum(int(r["erros"]) for r in sub),
                "duracao_publicacao_media_s": round(statistics.mean(r["duracao_publicacao_s"] for r in sub), 4),
                "duracao_consumo_media_s": round(statistics.mean(r["duracao_consumo_s"] for r in sub), 4),
                "duracao_e2e_media_s": round(statistics.mean(r["duracao_e2e_s"] for r in sub), 4),
                "throughput_produtor_medio_docs_s": round(statistics.mean(r["throughput_produtor_docs_s"] for r in sub), 2),
                "throughput_consumidor_medio_docs_s": round(statistics.mean(r["throughput_consumidor_docs_s"] for r in sub), 2),
                "throughput_e2e_medio_docs_s": round(statistics.mean(r["throughput_e2e_docs_s"] for r in sub), 2),
            }
        )
    return consolidado


def carregar_env_seguranca(env_file: Path) -> dict[str, str]:
    chaves_permitidas = {
        "LDAP_BIND_PASSWORD",
        "LDAP_TEST_ESTUDANTE_PASSWORD",
        "LDAP_TEST_PROFESSOR_PASSWORD",
        "JWT_SECRET_KEY",
    }
    resultado: dict[str, str] = {}
    if env_file.exists():
        for linha in env_file.read_text(encoding="utf-8").splitlines():
            linha = linha.strip()
            if not linha or linha.startswith("#") or "=" not in linha:
                continue
            k, v = linha.split("=", 1)
            k = k.strip()
            if k in chaves_permitidas:
                resultado[k] = v.strip()
    for k in chaves_permitidas:
        if k not in resultado:
            raise RuntimeError(f"Variável obrigatória de autenticação ausente para benchmark real: {k}")
    return resultado


def main() -> int:
    parser = argparse.ArgumentParser(description="Runner experimental da Issue #53.")
    parser.add_argument("--run-id", default="r1")
    parser.add_argument("--volumes", nargs="+", type=int, default=[50, 200, 500])
    parser.add_argument("--repeticoes", type=int, default=3)
    parser.add_argument("--amostras-http", type=int, default=300)
    parser.add_argument("--aquecimento-http", type=int, default=20)
    parser.add_argument("--concorrencia-paralela", type=int, default=8)
    parser.add_argument("--kafka-bootstrap", default="127.0.0.1:39092")
    parser.add_argument("--es-url", default="http://127.0.0.1:19200")
    parser.add_argument("--redis-url", default="redis://127.0.0.1:26379/0")
    parser.add_argument("--api-url", default="http://127.0.0.1:18000")
    parser.add_argument("--env-file", required=True, help="Arquivo .env com credenciais LDAP/JWT locais (nunca gravado nos resultados).")
    parser.add_argument("--output-dir", default=str(DIR_EVIDENCIAS_PADRAO))
    args = parser.parse_args()

    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cfg = ConfiguracaoBenchmark(
        run_id=args.run_id,
        volumes=tuple(args.volumes),
        repeticoes=args.repeticoes,
        amostras_http=args.amostras_http,
        aquecimento_http=args.aquecimento_http,
        concorrencia_http_paralela=args.concorrencia_paralela,
        kafka_bootstrap=args.kafka_bootstrap,
        es_url=args.es_url,
        redis_url=args.redis_url,
        api_url=args.api_url,
        output_dir=out_dir,
    )
    env_seguranca = carregar_env_seguranca(Path(args.env_file))

    print("[1/5] Coletando inventário experimental...")
    inventario = coletar_inventario_ambiente(cfg)
    (out_dir / "config_experimento.json").write_text(
        json.dumps(inventario, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print("[2/5] Executando Etapas B (Throughput 50/200/500 x 3) e C (Consumer Lag real)...")
    thr_bruto, lag_timeline = executar_benchmark_ingestao_e_lag(cfg)
    thr_consolidado = consolidar_throughput(thr_bruto)
    salvar_csv(out_dir / "throughput_bruto.csv", thr_bruto)
    salvar_csv(out_dir / "throughput_consolidado.csv", thr_consolidado)
    salvar_csv(out_dir / "kafka_consumer_lag.csv", lag_timeline)

    print("[3/5] Executando Etapa E (Resiliência controlada, DLQ, Idempotência e pausa ES isolado)...")
    resil_resumo, resil_timeline = executar_experimento_resiliencia(cfg)
    salvar_csv(out_dir / "resiliencia_resumo.csv", [resil_resumo])
    salvar_csv(out_dir / "resiliencia_timeline.csv", resil_timeline)

    print("[4/5] Executando Etapas A (Latência HTTP real com JWT) e D (Redis Cache Hit Rate)...")
    lat_resumo, lat_brutas, redis_metricas = executar_benchmarks_http_e_redis(cfg, env_seguranca)
    salvar_csv(out_dir / "latencia_resumo.csv", lat_resumo)
    salvar_csv(out_dir / "latencia_amostras_brutas.csv", lat_brutas)
    salvar_csv(out_dir / "redis_cache_metricas.csv", redis_metricas)

    print("[5/5] Gerando os 7 gráficos técnicos (PNG 300 DPI)...")
    graficos = gerar_todos_graficos(out_dir)

    consolidado_json = {
        "inventario": inventario,
        "throughput_consolidado": thr_consolidado,
        "latencia_resumo": lat_resumo,
        "redis_cache_metricas": redis_metricas,
        "resiliencia_resumo": resil_resumo,
        "graficos": [str(g.relative_to(out_dir)) for g in graficos],
    }
    (out_dir / "resumo_consolidado.json").write_text(
        json.dumps(consolidado_json, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"CONCLUIDO: evidencias salvas em {out_dir} ({len(graficos)} graficos).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
