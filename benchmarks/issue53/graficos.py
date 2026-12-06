"""Geração dos 7 gráficos técnicos (PNG 300 DPI) diretamente a partir dos CSVs medidos."""

import csv
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt


def _ler_csv(caminho: Path) -> list[dict[str, str]]:
    if not caminho.exists():
        raise FileNotFoundError(f"Arquivo de dados obrigatório não encontrado: {caminho}")
    with caminho.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def gerar_todos_graficos(dir_evidencias: Path) -> list[Path]:
    """Gera os 7 gráficos exigidos na Issue #53 a partir dos CSVs consolidados."""
    dir_graficos = dir_evidencias / "graficos"
    dir_graficos.mkdir(parents=True, exist_ok=True)
    gerados: list[Path] = []

    plt.rcParams.update(
        {
            "figure.dpi": 150,
            "savefig.dpi": 300,
            "axes.grid": True,
            "grid.alpha": 0.3,
            "font.size": 9.5,
        }
    )

    # 1. Latência p50, p95 e p99 por cenário
    lat_rows = _ler_csv(dir_evidencias / "latencia_resumo.csv")
    rotulos = [r["cenario"].replace("_v500", "").replace("_", "\n") for r in lat_rows]
    p50 = [float(r["p50_ms"]) for r in lat_rows]
    p95 = [float(r["p95_ms"]) for r in lat_rows]
    p99 = [float(r["p99_ms"]) for r in lat_rows]
    x = list(range(len(lat_rows)))
    w = 0.27

    fig, ax = plt.subplots(figsize=(14, 5.5))
    ax.bar([i - w for i in x], p50, width=w, label="p50 (ms)", color="#2563eb")
    ax.bar(x, p95, width=w, label="p95 (ms)", color="#f59e0b")
    ax.bar([i + w for i in x], p99, width=w, label="p99 (ms)", color="#dc2626")
    ax.set_xticks(x)
    ax.set_xticklabels(rotulos, fontsize=7.5)
    ax.set_ylabel("Latência (ms)")
    ax.set_title("Latência HTTP (p50, p95 e p99) por Cenário — FastAPI + Elasticsearch + Redis")
    ax.legend()
    fig.tight_layout()
    p1 = dir_graficos / "01_latencia_percentis.png"
    fig.savefig(p1)
    plt.close(fig)
    gerados.append(p1)

    # 2. Throughput por volume (média das repetições)
    thr_rows = _ler_csv(dir_evidencias / "throughput_consolidado.csv")
    vols = [int(r["volume"]) for r in thr_rows]
    tp_prod = [float(r["throughput_produtor_medio_docs_s"]) for r in thr_rows]
    tp_cons = [float(r["throughput_consumidor_medio_docs_s"]) for r in thr_rows]
    tp_e2e = [float(r["throughput_e2e_medio_docs_s"]) for r in thr_rows]
    xv = list(range(len(vols)))

    fig, ax = plt.subplots(figsize=(9.5, 5))
    ax.bar([i - w for i in xv], tp_prod, width=w, label="Produtor Kafka (docs/s)", color="#0284c7")
    ax.bar(xv, tp_cons, width=w, label="Consumidor + ES (docs/s)", color="#16a34a")
    ax.bar([i + w for i in xv], tp_e2e, width=w, label="Ponta a ponta c/ refresh (docs/s)", color="#7c3aed")
    for i, val in enumerate(tp_e2e):
        ax.text(i + w, val + max(tp_prod) * 0.015, f"{val:.1f}", ha="center", va="bottom", fontsize=8)
    ax.set_xticks(xv)
    ax.set_xticklabels([f"{v} docs" for v in vols])
    ax.set_ylabel("Throughput (documentos / segundo)")
    ax.set_title("Throughput de Ingestão por Volume (Média de 3 Repetições)")
    ax.legend()
    fig.tight_layout()
    p2 = dir_graficos / "02_throughput_volumes.png"
    fig.savefig(p2)
    plt.close(fig)
    gerados.append(p2)

    # 3. Consumer Lag ao longo do tempo (2 cenários lado a lado)
    lag_rows = _ler_csv(dir_evidencias / "kafka_consumer_lag.csv")
    cenarios_lag = sorted({r["cenario"] for r in lag_rows})
    fig, axes = plt.subplots(1, max(1, len(cenarios_lag)), figsize=(12, 4.8), squeeze=False)
    for idx, cen in enumerate(cenarios_lag):
        sub = [r for r in lag_rows if r["cenario"] == cen]
        ts = [float(r["tempo_s"]) for r in sub]
        op = [int(r["offset_produzido"]) for r in sub]
        oc = [int(r["offset_confirmado"]) for r in sub]
        lg = [int(r["consumer_lag"]) for r in sub]
        ax = axes[0][idx]
        ax.plot(ts, op, label="Offset produzido", color="#0284c7", linewidth=1.8)
        ax.plot(ts, oc, label="Offset confirmado", color="#16a34a", linewidth=1.8)
        ax.fill_between(ts, lg, color="#dc2626", alpha=0.22, label="Consumer lag")
        ax.plot(ts, lg, color="#dc2626", linestyle="--", linewidth=1.5)
        ax.set_xlabel("Tempo decorrido (s)")
        ax.set_ylabel("Mensagens / Offsets")
        ax.set_title(cen.replace("_", " ").capitalize())
        ax.legend(fontsize=8)
    fig.suptitle("Evolução Temporal de Offsets e Consumer Lag no Apache Kafka", y=1.02)
    fig.tight_layout()
    p3 = dir_graficos / "03_kafka_consumer_lag.png"
    fig.savefig(p3, bbox_inches="tight")
    plt.close(fig)
    gerados.append(p3)

    # 4. Hits e Misses Redis
    rd_rows = [r for r in _ler_csv(dir_evidencias / "redis_cache_metricas.csv") if r["cenario"] != "cache_desabilitado_300x"]
    r_labels = [r["cenario"].replace("_", "\n") for r in rd_rows]
    hits = [int(r["hits"]) for r in rd_rows]
    misses = [int(r["misses"]) for r in rd_rows]
    xr = list(range(len(rd_rows)))

    fig, ax = plt.subplots(figsize=(11, 4.8))
    ax.bar([i - 0.18 for i in xr], hits, width=0.36, label="Cache Hits", color="#16a34a")
    ax.bar([i + 0.18 for i in xr], misses, width=0.36, label="Cache Misses", color="#ea580c")
    ax.set_xticks(xr)
    ax.set_xticklabels(r_labels, fontsize=8)
    ax.set_ylabel("Quantidade de requisições")
    ax.set_title("Redis — Cache Hits vs. Cache Misses por Cenário")
    ax.legend()
    fig.tight_layout()
    p4 = dir_graficos / "04_redis_hits_misses.png"
    fig.savefig(p4)
    plt.close(fig)
    gerados.append(p4)

    # 5. Hit Rate (%) por cenário Redis
    hit_rates = [float(r["hit_rate_pct"]) for r in rd_rows]
    fig, ax = plt.subplots(figsize=(11, 4.5))
    barras = ax.bar(xr, hit_rates, color="#2563eb", width=0.55)
    for bar, val in zip(barras, hit_rates):
        ax.text(bar.get_x() + bar.get_width() / 2, val + 1.5, f"{val:.1f}%", ha="center", va="bottom", fontsize=8.5)
    ax.set_ylim(0, 112)
    ax.set_xticks(xr)
    ax.set_xticklabels(r_labels, fontsize=8)
    ax.set_ylabel("Cache Hit Rate (%)")
    ax.set_title("Taxa de Acertos do Cache Redis — hits / (hits + misses)")
    fig.tight_layout()
    p5 = dir_graficos / "05_redis_hit_rate.png"
    fig.savefig(p5)
    plt.close(fig)
    gerados.append(p5)

    # 6. Comparação de Latência Com Cache vs Sem Cache (mesmas consultas, 500 docs)
    pares = [
        ("Busca c/ resultados\n(c=1)", "busca_com_resultados_v500_sem_cache", "busca_com_resultados_v500_com_cache"),
        ("Busca c/ filtros\n(c=1)", "busca_com_filtros_v500_sem_cache", "busca_com_filtros_v500_com_cache"),
        ("Recuperação por ID\n(c=1)", "recuperacao_por_id_v500_sem_cache", "recuperacao_por_id_v500_com_cache"),
        ("Estatísticas\n(c=1)", "estatisticas_v500_sem_cache", "estatisticas_v500_com_cache"),
        ("Busca concorrente\n(c=8)", "busca_concorrente_c8_v500_sem_cache", "busca_concorrente_c8_v500_com_cache"),
    ]
    mapa_lat = {r["cenario"]: r for r in lat_rows}
    pares_validos = [(lbl, mapa_lat[s], mapa_lat[c]) for lbl, s, c in pares if s in mapa_lat and c in mapa_lat]
    xp = list(range(len(pares_validos)))

    fig, axes = plt.subplots(1, 2, figsize=(12.5, 4.8))
    for ax, metrica, titulo in (
        (axes[0], "p50_ms", "Latência p50 (ms) — Sem Cache vs. Com Cache"),
        (axes[1], "p95_ms", "Latência p95 (ms) — Sem Cache vs. Com Cache"),
    ):
        v_sem = [float(s[metrica]) for _, s, _ in pares_validos]
        v_com = [float(c[metrica]) for _, _, c in pares_validos]
        b1 = ax.bar([i - 0.19 for i in xp], v_sem, width=0.38, label="Sem cache (ES)", color="#dc2626")
        b2 = ax.bar([i + 0.19 for i in xp], v_com, width=0.38, label="Com cache (Redis)", color="#16a34a")
        for b, v in list(zip(b1, v_sem)) + list(zip(b2, v_com)):
            ax.text(b.get_x() + b.get_width() / 2, v + 0.25, f"{v:.1f}", ha="center", va="bottom", fontsize=7.5)
        ax.set_xticks(xp)
        ax.set_xticklabels([lbl for lbl, _, _ in pares_validos], fontsize=8)
        ax.set_ylabel("Latência (ms)")
        ax.set_title(titulo)
        ax.legend(fontsize=8)
    fig.tight_layout()
    p6 = dir_graficos / "06_latencia_com_vs_sem_cache.png"
    fig.savefig(p6)
    plt.close(fig)
    gerados.append(p6)

    # 7. Recuperação após interrupção do consumidor (Timeline de Resiliência)
    res_rows = _ler_csv(dir_evidencias / "resiliencia_timeline.csv")
    ts_r = [float(r["tempo_s"]) for r in res_rows]
    lag_r = [int(r["consumer_lag"]) for r in res_rows]
    idx_r = [max(0, int(r["documentos_indexados"])) for r in res_rows]

    fig, ax1 = plt.subplots(figsize=(11, 5))
    ax1.plot(ts_r, lag_r, color="#dc2626", marker="o", markersize=3.5, linewidth=2, label="Consumer Lag (msgs)")
    ax1.fill_between(ts_r, lag_r, color="#dc2626", alpha=0.15)
    ax1.set_xlabel("Tempo decorrido (s)")
    ax1.set_ylabel("Consumer Lag (mensagens)", color="#dc2626")
    ax1.tick_params(axis="y", labelcolor="#dc2626")

    ax2 = ax1.twinx()
    ax2.plot(ts_r, idx_r, color="#16a34a", marker="s", markersize=3.5, linewidth=2, label="Docs indexados no ES")
    ax2.set_ylabel("Documentos indexados no Elasticsearch", color="#16a34a")
    ax2.tick_params(axis="y", labelcolor="#16a34a")

    # Marcações de eventos críticos
    for fase_alvo, cor, rotulo in (
        ("consumidor_interrompido", "#991b1b", "Interrupção consumidor"),
        ("recuperacao", "#1d4ed8", "Reinício consumidor"),
        ("falha_temporaria_es_isolado", "#9333ea", "Pausa ES isolado"),
    ):
        matches = [float(r["tempo_s"]) for r in res_rows if r["fase"] == fase_alvo]
        if matches:
            ax1.axvline(matches[0], color=cor, linestyle=":", linewidth=1.6, label=rotulo)

    h1, l1 = ax1.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax1.legend(h1 + h2, l1 + l2, loc="upper left", fontsize=8)
    ax1.set_title("Resiliência — Evolução do Lag e Recuperação Após Interrupção Controlada")
    fig.tight_layout()
    p7 = dir_graficos / "07_resiliencia_recuperacao.png"
    fig.savefig(p7)
    plt.close(fig)
    gerados.append(p7)

    return gerados
