"""Testes automatizados dos instrumentos de benchmark, estatísticas, CSVs e gráficos da Issue #53."""

import csv
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from benchmarks.issue53.bench_http_redis import _executar_bateria_http
from benchmarks.issue53.config import ConfiguracaoBenchmark
from benchmarks.issue53.estatisticas import (
    calcular_hit_rate,
    calcular_lag_total,
    calcular_percentil,
    calcular_throughput,
    calcular_variacao_percentual,
    resumir_latencias,
    segundos_para_ms,
)
from benchmarks.issue53.gerador_dados import (
    carregar_validador_canonico,
    gerar_lote_canonico,
    gerar_mensagens_invalidas,
)
from benchmarks.issue53.graficos import gerar_todos_graficos
from benchmarks.issue53.runner import consolidar_throughput, salvar_csv
from scripts.validar_modelo import validar_documento


class TestEstatisticasIssue53(unittest.TestCase):
    def test_percentis_interpolacao_linear_r7(self):
        amostra = [10.0, 20.0, 30.0, 40.0, 50.0]
        self.assertAlmostEqual(calcular_percentil(amostra, 0), 10.0)
        self.assertAlmostEqual(calcular_percentil(amostra, 50), 30.0)
        self.assertAlmostEqual(calcular_percentil(amostra, 95), 48.0)
        self.assertAlmostEqual(calcular_percentil(amostra, 99), 49.6)
        self.assertAlmostEqual(calcular_percentil(amostra, 100), 50.0)
        self.assertAlmostEqual(calcular_percentil([7.5], 95), 7.5)

    def test_validacoes_amostra_vazia_e_limites(self):
        with self.assertRaises(ValueError):
            calcular_percentil([], 50)
        with self.assertRaises(ValueError):
            calcular_percentil([1.0], 101)
        with self.assertRaises(ValueError):
            resumir_latencias("vazio", [], 1.0)
        with self.assertRaises(ValueError):
            segundos_para_ms(-0.1)
        with self.assertRaises(ValueError):
            calcular_throughput(10, 0.0)
        with self.assertRaises(ValueError):
            calcular_throughput(-1, 2.0)

    def test_conversao_throughput_lag_hit_rate_e_variacao(self):
        self.assertAlmostEqual(segundos_para_ms(0.0125), 12.5)
        self.assertAlmostEqual(calcular_throughput(200, 4.0), 50.0)

        lag_part, lag_total = calcular_lag_total({0: 50, 1: 40, 2: 30}, {0: 45, 1: 40, 2: -1})
        self.assertEqual(lag_part, {0: 5, 1: 0, 2: 30})
        self.assertEqual(lag_total, 35)

        ratio, pct = calcular_hit_rate(49, 1)
        self.assertAlmostEqual(ratio, 0.98)
        self.assertAlmostEqual(pct, 98.0)
        self.assertEqual(calcular_hit_rate(0, 0), (0.0, 0.0))

        self.assertAlmostEqual(calcular_variacao_percentual(10.0, 5.0), -50.0)

    def test_resumir_latencias_registra_erros_e_rps(self):
        res = resumir_latencias("teste", [4.0, 6.0, 8.0, 10.0], 2.0, erros=1)
        self.assertEqual(res.amostras_validas, 4)
        self.assertEqual(res.erros, 1)
        self.assertAlmostEqual(res.taxa_erro_pct, 20.0)
        self.assertAlmostEqual(res.rps, 2.0)
        self.assertAlmostEqual(res.p50_ms, 7.0)
        self.assertAlmostEqual(res.media_ms, 7.0)


class TestGeradorDadosERunner(unittest.TestCase):
    def test_gerador_canonico_produz_documentos_unicos_e_validos_no_schema(self):
        docs = gerar_lote_canonico(60, numero_inicial=101, validar=True)
        self.assertEqual(len(docs), 60)
        ids = [d["id"] for d in docs]
        self.assertEqual(len(set(ids)), 60)
        validador = carregar_validador_canonico()
        for doc in docs:
            self.assertEqual(validar_documento(validador, doc), [])

        invalidas = gerar_mensagens_invalidas(3, 2)
        self.assertEqual(len(invalidas), 5)

    def test_tratamento_falha_http_e_timeout_na_bateria(self):
        class _RespFake:
            def __init__(self, status_code: int, xcache: str = "MISS"):
                self.status_code = status_code
                self.headers = {"X-Cache": xcache}

        chamadas = {"n": 0}

        class _ClientFake:
            def __init__(self, *args, **kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def get(self, caminho: str):
                chamadas["n"] += 1
                if chamadas["n"] == 2:
                    raise TimeoutError("timeout simulado")
                if chamadas["n"] == 3:
                    return _RespFake(503, "BYPASS")
                return _RespFake(200, "HIT")

        with patch("benchmarks.issue53.bench_http_redis.httpx.Client", _ClientFake):
            resumo, brutos = _executar_bateria_http(
                "http://127.0.0.1:18000",
                "/api/questoes?termo=banco",
                {"Authorization": "Bearer fake"},
                cenario="falhas_http",
                amostras=4,
                aquecimento=0,
                concorrencia=1,
                timeout_s=1.0,
            )

        self.assertEqual(resumo["amostras_validas"], 2)
        self.assertEqual(resumo["erros"], 2)
        self.assertAlmostEqual(resumo["taxa_erro_pct"], 50.0)
        self.assertEqual(len(brutos), 4)
        # Nenhum token é gravado nas linhas de evidência
        self.assertNotIn("Bearer fake", json.dumps(brutos))

    def test_exportacao_csv_consolidacao_e_geracao_7_graficos_em_dir_isolado(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp)
            with self.assertRaises(ValueError):
                salvar_csv(pasta / "vazio.csv", [])

            salvar_csv(
                pasta / "latencia_resumo.csv",
                [
                    {"cenario": "busca_com_resultados_v500_sem_cache", "p50_ms": 8.0, "p95_ms": 9.0, "p99_ms": 10.0},
                    {"cenario": "busca_com_resultados_v500_com_cache", "p50_ms": 4.0, "p95_ms": 5.0, "p99_ms": 6.0},
                ],
            )
            cons = consolidar_throughput(
                [
                    {
                        "volume": 50,
                        "publicados": 50,
                        "consumidos": 50,
                        "indexados": 50,
                        "erros": 0,
                        "duracao_publicacao_s": 0.2,
                        "duracao_consumo_s": 2.0,
                        "duracao_e2e_s": 2.5,
                        "throughput_produtor_docs_s": 250.0,
                        "throughput_consumidor_docs_s": 25.0,
                        "throughput_e2e_docs_s": 20.0,
                    }
                ]
            )
            salvar_csv(pasta / "throughput_consolidado.csv", cons)
            salvar_csv(
                pasta / "kafka_consumer_lag.csv",
                [
                    {"cenario": "c1", "tempo_s": 0.1, "offset_produzido": 10, "offset_confirmado": 0, "consumer_lag": 10},
                    {"cenario": "c1", "tempo_s": 1.0, "offset_produzido": 10, "offset_confirmado": 10, "consumer_lag": 0},
                ],
            )
            salvar_csv(
                pasta / "redis_cache_metricas.csv",
                [
                    {"cenario": "repetidas", "hits": 9, "misses": 1, "hit_rate_pct": 90.0},
                ],
            )
            salvar_csv(
                pasta / "resiliencia_timeline.csv",
                [
                    {"tempo_s": 1.0, "fase": "consumidor_interrompido", "consumer_lag": 20, "documentos_indexados": 10},
                    {"tempo_s": 3.0, "fase": "recuperacao", "consumer_lag": 0, "documentos_indexados": 30},
                ],
            )

            graficos = gerar_todos_graficos(pasta)
            self.assertEqual(len(graficos), 7)
            for g in graficos:
                self.assertTrue(g.is_file())
                self.assertGreater(g.stat().st_size, 1000)

    def test_separacao_execucoes_config(self):
        c1 = ConfiguracaoBenchmark(run_id="exec-a")
        c2 = ConfiguracaoBenchmark(run_id="exec-b")
        self.assertNotEqual(c1.para_dict_seguro()["run_id"], c2.para_dict_seguro()["run_id"])


class TestIntegridadeEvidenciasVersionadas(unittest.TestCase):
    """Auditoria independente automatizada: verifica coerência matemática dos CSVs versionados da Issue #53."""

    def test_evidencias_versionadas_conferem_matematicamente_e_sem_segredos(self):
        pasta = Path(__file__).resolve().parents[1] / "docs" / "evidencias" / "issue53"
        if not (pasta / "resumo_consolidado.json").exists():
            self.skipTest("Evidências da Issue #53 ainda não geradas.")

        resumo = json.loads((pasta / "resumo_consolidado.json").read_text(encoding="utf-8"))

        # 1. Confirma correspondência exata entre latencia_amostras_brutas.csv e latencia_resumo.csv
        with (pasta / "latencia_amostras_brutas.csv").open(encoding="utf-8") as f:
            brutas = list(csv.DictReader(f))
        with (pasta / "latencia_resumo.csv").open(encoding="utf-8") as f:
            resumos_lat = list(csv.DictReader(f))

        for row in resumos_lat:
            cen = row["cenario"]
            vals = [float(b["latencia_ms"]) for b in brutas if b["cenario"] == cen and int(b["status_http"]) == 200]
            self.assertEqual(len(vals), int(row["amostras_validas"]))
            self.assertAlmostEqual(calcular_percentil(vals, 50), float(row["p50_ms"]), places=2)
            self.assertAlmostEqual(calcular_percentil(vals, 95), float(row["p95_ms"]), places=2)
            self.assertAlmostEqual(calcular_percentil(vals, 99), float(row["p99_ms"]), places=2)

        # 2. Confirma fórmulas de hit_rate em redis_cache_metricas.csv
        with (pasta / "redis_cache_metricas.csv").open(encoding="utf-8") as f:
            for row in csv.DictReader(f):
                ratio, pct = calcular_hit_rate(int(row["hits"]), int(row["misses"]))
                self.assertAlmostEqual(ratio, float(row["hit_rate_ratio"]), places=5)
                self.assertAlmostEqual(pct, float(row["hit_rate_pct"]), places=2)

        # 2b. Confirma consistência entre throughput_bruto.csv e throughput_consolidado.csv
        with (pasta / "throughput_bruto.csv").open(encoding="utf-8") as f:
            tb = list(csv.DictReader(f))
        with (pasta / "throughput_consolidado.csv").open(encoding="utf-8") as f:
            tc = list(csv.DictReader(f))
        self.assertEqual(len(tb), 9)
        self.assertEqual(len(tc), 3)
        for row in tc:
            vol = int(row["volume"])
            sub = [x for x in tb if int(x["volume"]) == vol]
            self.assertEqual(len(sub), 3)
            media_e2e = sum(float(x["throughput_e2e_docs_s"]) for x in sub) / len(sub)
            self.assertAlmostEqual(media_e2e, float(row["throughput_e2e_medio_docs_s"]), places=2)

        # 3. Confirma existência física dos 7 gráficos PNG
        for rel in resumo["graficos"]:
            caminho_g = pasta / Path(rel.replace("\\", "/"))
            self.assertTrue(caminho_g.is_file(), f"Gráfico ausente: {caminho_g}")
            self.assertTrue(caminho_g.read_bytes().startswith(b"\x89PNG"))

        # 4. Confirma ausência de tokens Bearer ou senhas nos arquivos de evidência
        for arq in pasta.glob("*.json"):
            txt = arq.read_text(encoding="utf-8")
            self.assertNotIn("Bearer ", txt)
            self.assertNotIn("eyJ", txt)


if __name__ == "__main__":
    unittest.main()
