"""Testes unitários e de integração real para Redis, cache, sessões/listas, exportação JSON/PDF e readiness."""

import copy
import json
import logging
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from elasticsearch.exceptions import NotFoundError
from fastapi.testclient import TestClient
from PIL import Image
import pymupdf
from redis.exceptions import ConnectionError as RedisConnectionError

from api.auth.config import ConfiguracoesSeguranca
from api.auth.models import UsuarioAutenticado
from api.auth.rate_limit import LimitadorTaxaLogin
from api.auth.tokens import GerenciadorJWT
from api.cache import CacheConsultas
from api.exportacao import resolver_caminho_imagem_seguro
from api.main import criar_app
from api.redis_client import (
    ConfiguracoesRedis,
    carregar_configuracoes_redis,
    criar_cliente_redis,
    encerrar_cliente_redis,
)
from api.schemas import (
    EXEMPLO_QUESTAO_COM_IMAGENS,
    EXEMPLO_QUESTAO_DISCURSIVA,
    EXEMPLO_QUESTAO_OBJETIVA,
    QuestaoSchema,
)

EXECUTAR_TESTES_REDIS_REAL = os.getenv("RUN_LIVE_REDIS_TESTS") == "1"


class FakeRedis:
    """Stub leve de Redis em memória com suporte real a TTL, incr, delete e ping."""

    def __init__(self, *, disponivel: bool = True) -> None:
        self.disponivel = disponivel
        self._dados: dict[str, tuple[str, float | None]] = {}
        self.agora = time.monotonic()

    def avancar_tempo(self, segundos: float) -> None:
        self.agora += segundos

    def _garantir_disponivel(self) -> None:
        if not self.disponivel:
            raise RedisConnectionError("Redis simulado indisponível")

    def _limpar_se_expirada(self, chave: str) -> None:
        entrada = self._dados.get(chave)
        if entrada is not None and entrada[1] is not None and self.agora >= entrada[1]:
            del self._dados[chave]

    def ping(self) -> bool:
        self._garantir_disponivel()
        return True

    def get(self, chave: str) -> str | None:
        self._garantir_disponivel()
        self._limpar_se_expirada(chave)
        entrada = self._dados.get(chave)
        return entrada[0] if entrada is not None else None

    def set(self, chave: str, valor: str, ex: int | None = None, nx: bool = False) -> bool:
        self._garantir_disponivel()
        self._limpar_se_expirada(chave)
        if nx and chave in self._dados:
            return False
        expira_em = (self.agora + ex) if ex is not None else None
        self._dados[chave] = (str(valor), expira_em)
        return True

    def delete(self, *chaves: str) -> int:
        self._garantir_disponivel()
        removidas = 0
        for chave in chaves:
            if chave in self._dados:
                del self._dados[chave]
                removidas += 1
        return removidas

    def incr(self, chave: str) -> int:
        self._garantir_disponivel()
        self._limpar_se_expirada(chave)
        atual = int(self._dados[chave][0]) if chave in self._dados else 0
        novo = atual + 1
        expira_em = self._dados[chave][1] if chave in self._dados else None
        self._dados[chave] = (str(novo), expira_em)
        return novo

    def ttl(self, chave: str) -> int:
        self._garantir_disponivel()
        self._limpar_se_expirada(chave)
        if chave not in self._dados:
            return -2
        expira_em = self._dados[chave][1]
        if expira_em is None:
            return -1
        return max(1, int(expira_em - self.agora))

    def close(self) -> None:
        pass


class FakeElasticsearch:
    """Stub de Elasticsearch com catálogo de questões objetiva, discursiva e com imagens."""

    def __init__(self, *, disponivel: bool = True) -> None:
        self.disponivel = disponivel
        self.docs: dict[str, dict] = {
            EXEMPLO_QUESTAO_OBJETIVA["id"]: copy.deepcopy(EXEMPLO_QUESTAO_OBJETIVA),
            EXEMPLO_QUESTAO_DISCURSIVA["id"]: copy.deepcopy(EXEMPLO_QUESTAO_DISCURSIVA),
            EXEMPLO_QUESTAO_COM_IMAGENS["id"]: copy.deepcopy(EXEMPLO_QUESTAO_COM_IMAGENS),
        }
        self.search_calls = 0
        self.get_calls = 0

    def ping(self) -> bool:
        return self.disponivel

    def get(self, *, index: str, id: str) -> dict:
        self.get_calls += 1
        if id not in self.docs:
            raise NotFoundError(message="not found", meta=Mock(status=404), body={"found": False})
        return {"_id": id, "found": True, "_source": copy.deepcopy(self.docs[id])}

    def search(self, *, index: str, size: int = 10, **kwargs) -> dict:
        self.search_calls += 1
        if size == 0 and "aggs" in kwargs:
            return {
                "hits": {"total": {"value": len(self.docs)}, "hits": []},
                "aggregations": {
                    "por_ano": {"buckets": [{"key": 2023, "doc_count": 2}, {"key": 2021, "doc_count": 1}]},
                    "por_curso": {"buckets": [{"key": "Sistemas de Informação", "doc_count": 3}]},
                    "por_tipo": {"buckets": [{"key": "objetiva", "doc_count": 2}, {"key": "discursiva", "doc_count": 1}]},
                },
            }
        hits = [
            {
                "_id": qid,
                "_score": 1.0,
                "highlight": {"enunciado": [doc["enunciado"]]},
                "_source": copy.deepcopy(doc),
            }
            for qid, doc in list(self.docs.items())[:size]
        ]
        return {"hits": {"total": {"value": len(hits)}, "hits": hits}}


def _criar_ambiente_teste(
    *,
    fake_redis: FakeRedis | None = None,
    fake_es: FakeElasticsearch | None = None,
    redis_config: ConfiguracoesRedis | None = None,
):
    es = fake_es or FakeElasticsearch()
    rd = fake_redis if fake_redis is not None else FakeRedis()
    rcfg = redis_config or ConfiguracoesRedis(
        enabled=True,
        cache_enabled=True,
        cache_ttl_busca=60,
        cache_ttl_questao=60,
        cache_ttl_estatisticas=60,
        sessao_ttl=120,
        sessao_max_itens=3,
        exportacao_max_itens=3,
    )
    sec_cfg = ConfiguracoesSeguranca(
        ldap_url="ldaps://localhost:636",
        ldap_bind_password="senha-teste-bind-segura",
        jwt_secret_key="segredo-jwt-testes-complemento-issue50-minimo-32-chars",
        jwt_expire_seconds=900,
    )
    jwt_mgr = GerenciadorJWT(
        secret_key=sec_cfg.jwt_secret_key,
        issuer=sec_cfg.jwt_issuer,
        expire_seconds=sec_cfg.jwt_expire_seconds,
    )
    app = criar_app(
        cliente_es=es,
        security_config=sec_cfg,
        ldap_authenticator=Mock(),
        jwt_manager=jwt_mgr,
        login_rate_limiter=LimitadorTaxaLogin(20, 60),
        redis_config=rcfg,
        redis_client=rd,
    )
    tok_est1, _ = jwt_mgr.emitir_token(UsuarioAutenticado(username="estudante1", perfis=["estudante"]))
    tok_est2, _ = jwt_mgr.emitir_token(UsuarioAutenticado(username="estudante2", perfis=["estudante"]))
    tok_prof, _ = jwt_mgr.emitir_token(UsuarioAutenticado(username="professor1", perfis=["professor"]))
    return app, es, rd, {
        "estudante1": {"Authorization": f"Bearer {tok_est1}"},
        "estudante2": {"Authorization": f"Bearer {tok_est2}"},
        "professor1": {"Authorization": f"Bearer {tok_prof}"},
        "raw_est1": tok_est1,
    }


class TestConfiguracaoRedis(unittest.TestCase):
    def test_carregar_configuracoes_redis_mascara_senha_e_valida_entradas(self):
        with patch.dict(
            os.environ,
            {
                "REDIS_URL": "rediss://:SenhaUltraSecreta!99@redis.enade.local:6380/2",
                "REDIS_PASSWORD": "SenhaExtraSecreta!88",
                "REDIS_SOCKET_TIMEOUT": "1.5",
                "REDIS_CONNECT_TIMEOUT": "1.0",
                "REDIS_KEY_PREFIX": "enade_test",
                "CACHE_TTL_BUSCA_SEGUNDOS": "120",
                "SESSAO_LISTA_TTL_SEGUNDOS": "900",
                "SESSAO_LISTA_MAX_ITENS": "25",
                "EXPORTACAO_MAX_ITENS": "30",
            },
            clear=True,
        ):
            cfg = carregar_configuracoes_redis()
            self.assertEqual(cfg.key_prefix, "enade_test")
            self.assertEqual(cfg.cache_ttl_busca, 120)
            self.assertEqual(cfg.sessao_ttl, 900)
            self.assertEqual(cfg.sessao_max_itens, 25)
            self.assertEqual(cfg.exportacao_max_itens, 30)
            self.assertNotIn("SenhaExtraSecreta!88", repr(cfg))

            with patch("api.redis_client.redis.Redis.from_url") as mock_from_url:
                mock_from_url.return_value = Mock()
                with self.assertLogs("api.redis_client", level=logging.INFO) as logs:
                    criar_cliente_redis(cfg)
                texto_logs = "\n".join(logs.output)
                self.assertNotIn("SenhaUltraSecreta!99", texto_logs)
                self.assertNotIn("SenhaExtraSecreta!88", texto_logs)

    def test_carregar_configuracoes_redis_rejeita_esquema_e_credencial_invalida(self):
        with patch.dict(os.environ, {"REDIS_URL": "http://localhost:6379"}, clear=True):
            with self.assertRaises(ValueError):
                carregar_configuracoes_redis()

        with patch.dict(os.environ, {"REDIS_USERNAME": "svc_redis"}, clear=True):
            with self.assertRaises(ValueError):
                carregar_configuracoes_redis()

        with patch.dict(os.environ, {"CACHE_TTL_BUSCA_SEGUNDOS": "0"}, clear=True):
            with self.assertRaises(ValueError):
                carregar_configuracoes_redis()


class TestCacheConsultasAPI(unittest.TestCase):
    def test_cache_hit_miss_ttl_invalidacao_e_metricas(self):
        app, es, rd, hdrs = _criar_ambiente_teste()
        with TestClient(app) as client:
            # 1. Busca: MISS -> HIT
            r1 = client.get("/api/questoes?termo=banco", headers=hdrs["estudante1"])
            self.assertEqual(r1.status_code, 200)
            self.assertEqual(r1.headers.get("X-Cache"), "MISS")
            self.assertEqual(es.search_calls, 1)

            r2 = client.get("/api/questoes?termo=banco", headers=hdrs["estudante1"])
            self.assertEqual(r2.status_code, 200)
            self.assertEqual(r2.headers.get("X-Cache"), "HIT")
            self.assertEqual(es.search_calls, 1)
            self.assertEqual(r1.json(), r2.json())

            # 2. Consulta por ID: MISS -> HIT
            qid = EXEMPLO_QUESTAO_OBJETIVA["id"]
            g1 = client.get(f"/api/questoes/{qid}", headers=hdrs["estudante1"])
            g2 = client.get(f"/api/questoes/{qid}", headers=hdrs["estudante1"])
            self.assertEqual(g1.headers.get("X-Cache"), "MISS")
            self.assertEqual(g2.headers.get("X-Cache"), "HIT")
            self.assertEqual(es.get_calls, 1)

            # 3. Estatísticas: MISS -> HIT para professor, MAS 403 para estudante e 401 sem token!
            e1 = client.get("/api/estatisticas", headers=hdrs["professor1"])
            e2 = client.get("/api/estatisticas", headers=hdrs["professor1"])
            self.assertEqual(e1.status_code, 200)
            self.assertEqual(e1.headers.get("X-Cache"), "MISS")
            self.assertEqual(e2.headers.get("X-Cache"), "HIT")

            self.assertEqual(client.get("/api/estatisticas", headers=hdrs["estudante1"]).status_code, 403)
            self.assertEqual(client.get("/api/estatisticas").status_code, 401)

            # 4. Expiração por TTL força novo MISS (search_calls: r1 + e1 + r3 = 3)
            rd.avancar_tempo(65)
            r3 = client.get("/api/questoes?termo=banco", headers=hdrs["estudante1"])
            self.assertEqual(r3.headers.get("X-Cache"), "MISS")
            self.assertEqual(es.search_calls, 3)

            # 5. Invalidação explícita (somente professor)
            self.assertEqual(client.post("/api/cache/invalidar").status_code, 401)
            self.assertEqual(
                client.post("/api/cache/invalidar", headers=hdrs["estudante1"]).status_code,
                403,
            )
            inv = client.post(
                "/api/cache/invalidar",
                json={"questao_id": qid},
                headers=hdrs["professor1"],
            )
            self.assertEqual(inv.status_code, 200)
            self.assertTrue(inv.json()["invalidado"])
            self.assertGreaterEqual(inv.json()["novo_epoch"], 2)

            r4 = client.get("/api/questoes?termo=banco", headers=hdrs["estudante1"])
            self.assertEqual(r4.headers.get("X-Cache"), "MISS")
            self.assertEqual(es.search_calls, 4)

            # 6. Métricas básicas (somente professor)
            self.assertEqual(client.get("/api/metricas/cache").status_code, 401)
            self.assertEqual(
                client.get("/api/metricas/cache", headers=hdrs["estudante1"]).status_code,
                403,
            )
            m = client.get("/api/metricas/cache", headers=hdrs["professor1"])
            self.assertEqual(m.status_code, 200)
            dados_m = m.json()
            self.assertEqual(dados_m["hits"], 3)
            self.assertEqual(dados_m["misses"], 5)
            self.assertEqual(dados_m["invalidations"], 1)
            self.assertGreater(dados_m["hit_rate"], 0.0)

    def test_fallback_transparente_quando_redis_indisponivel(self):
        rd = FakeRedis(disponivel=False)
        app, es, _, hdrs = _criar_ambiente_teste(fake_redis=rd)
        with TestClient(app) as client:
            r = client.get("/api/questoes?termo=banco", headers=hdrs["estudante1"])
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.headers.get("X-Cache"), "BYPASS")
            self.assertEqual(es.search_calls, 1)

            m = client.get("/api/metricas/cache", headers=hdrs["professor1"]).json()
            self.assertGreaterEqual(m["bypass_errors"], 1)


class TestSessoesEListasPersistentes(unittest.TestCase):
    def test_ciclo_completo_lista_deduplicacao_limite_isolamento_e_expiracao(self):
        app, _, rd, hdrs = _criar_ambiente_teste()
        q1 = EXEMPLO_QUESTAO_OBJETIVA["id"]
        q2 = EXEMPLO_QUESTAO_DISCURSIVA["id"]
        q3 = EXEMPLO_QUESTAO_COM_IMAGENS["id"]

        with TestClient(app) as client:
            # Sem autenticação -> 401
            self.assertEqual(client.get("/api/lista").status_code, 401)
            self.assertEqual(client.post("/api/sessoes").status_code, 401)

            # Cria sessão aleatória (nunca usa o JWT bruto como chave)
            s_resp = client.post("/api/sessoes", headers=hdrs["estudante1"])
            self.assertEqual(s_resp.status_code, 201)
            sid = s_resp.json()["session_id"]
            self.assertNotIn(hdrs["raw_est1"], sid)
            for chave_redis in rd._dados.keys():
                self.assertNotIn(hdrs["raw_est1"], chave_redis)

            # Adiciona questão, testa deduplicação e questão inexistente
            a1 = client.post(
                "/api/lista/questoes",
                json={"questao_id": q1, "session_id": sid},
                headers=hdrs["estudante1"],
            )
            self.assertEqual(a1.status_code, 200)
            self.assertTrue(a1.json()["adicionada"])
            self.assertEqual(a1.json()["questoes"], [q1])

            a1_dup = client.post(
                "/api/lista/questoes",
                json={"questao_id": q1, "session_id": sid},
                headers=hdrs["estudante1"],
            )
            self.assertEqual(a1_dup.status_code, 200)
            self.assertFalse(a1_dup.json()["adicionada"])
            self.assertEqual(a1_dup.json()["questoes"], [q1])

            self.assertEqual(
                client.post(
                    "/api/lista/questoes",
                    json={"questao_id": "enade-inexistente-2023-ce-obj-q99", "session_id": sid},
                    headers=hdrs["estudante1"],
                ).status_code,
                404,
            )

            # Isolamento entre usuários: estudante2 e professor1 recebem 403 ao tentar acessar sid de estudante1
            self.assertEqual(
                client.get(f"/api/sessoes/{sid}", headers=hdrs["estudante2"]).status_code,
                403,
            )
            self.assertEqual(
                client.post(
                    "/api/lista/questoes",
                    json={"questao_id": q2, "session_id": sid},
                    headers=hdrs["professor1"],
                ).status_code,
                403,
            )
            self.assertEqual(
                client.delete(f"/api/sessoes/{sid}", headers=hdrs["estudante2"]).status_code,
                403,
            )

            # Recupera lista hidratada e testa limite (max=3)
            client.post("/api/lista/questoes", json={"questao_id": q2, "session_id": sid}, headers=hdrs["estudante1"])
            client.post("/api/lista/questoes", json={"questao_id": q3, "session_id": sid}, headers=hdrs["estudante1"])

            lista = client.get(
                f"/api/lista?session_id={sid}&incluir_questoes=true",
                headers=hdrs["estudante1"],
            )
            self.assertEqual(lista.status_code, 200)
            self.assertEqual(lista.json()["total"], 3)
            self.assertEqual(len(lista.json()["itens"]), 3)

            # Tentar ultrapassar limite -> 422
            es_doc_extra = copy.deepcopy(EXEMPLO_QUESTAO_OBJETIVA)
            es_doc_extra["id"] = "enade-sistemas-de-informacao-2023-ce-obj-q04"
            es_doc_extra["numero_questao"] = 4
            app.state.es_client.docs[es_doc_extra["id"]] = es_doc_extra
            excesso = client.post(
                "/api/lista/questoes",
                json={"questao_id": es_doc_extra["id"], "session_id": sid},
                headers=hdrs["estudante1"],
            )
            self.assertEqual(excesso.status_code, 422)

            # Remoção válida e remoção de item ausente (404)
            rem = client.delete(
                f"/api/lista/questoes/{q2}?session_id={sid}",
                headers=hdrs["estudante1"],
            )
            self.assertEqual(rem.status_code, 200)
            self.assertEqual(rem.json()["questoes"], [q1, q3])
            self.assertEqual(
                client.delete(
                    f"/api/lista/questoes/{q2}?session_id={sid}",
                    headers=hdrs["estudante1"],
                ).status_code,
                404,
            )

            # Expiração por TTL -> 404
            rd.avancar_tempo(125)
            self.assertEqual(
                client.get(f"/api/sessoes/{sid}", headers=hdrs["estudante1"]).status_code,
                404,
            )

            # Redis indisponível -> 503
            rd.disponivel = False
            self.assertEqual(
                client.get("/api/lista", headers=hdrs["estudante1"]).status_code,
                503,
            )


class TestExportacaoJsonEPdf(unittest.TestCase):
    def test_exportacao_json_e_pdf_com_imagens_rbac_e_protecao_path_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta_img = Path(tmp) / "imagens"
            pasta_img.mkdir(parents=True, exist_ok=True)
            img_enunc = pasta_img / "enade-2021-ce-obj-q33-enunciado.png"
            img_alt = pasta_img / "questao_33_A.png"
            Image.new("RGB", (120, 60), color=(30, 90, 160)).save(img_enunc)
            Image.new("RGB", (80, 40), color=(20, 140, 70)).save(img_alt)

            # Teste direto de proteção contra path traversal
            q_img = QuestaoSchema.model_validate(EXEMPLO_QUESTAO_COM_IMAGENS)
            self.assertIsNotNone(
                resolver_caminho_imagem_seguro(
                    "imagens/enade-2021-ce-obj-q33-enunciado.png", q_img, tmp
                )
            )
            for malicioso in [
                "../../etc/passwd",
                "..\\segredo.png",
                "/etc/passwd",
                "C:\\Windows\\win.ini",
                "imagens/ok.png\x00.txt",
                "imagens/script.py",
            ]:
                self.assertIsNone(resolver_caminho_imagem_seguro(malicioso, q_img, tmp))

            rcfg = ConfiguracoesRedis(
                enabled=True,
                sessao_max_itens=5,
                exportacao_max_itens=5,
                imagens_base_dir=tmp,
            )
            app, _, _, hdrs = _criar_ambiente_teste(redis_config=rcfg)
            q_obj = EXEMPLO_QUESTAO_OBJETIVA["id"]
            q_disc = EXEMPLO_QUESTAO_DISCURSIVA["id"]
            q_com_img = EXEMPLO_QUESTAO_COM_IMAGENS["id"]

            with TestClient(app) as client:
                # Sem autenticação -> 401
                self.assertEqual(client.get("/api/lista/exportar/json").status_code, 401)
                self.assertEqual(client.get("/api/lista/exportar/pdf").status_code, 401)

                # Popula lista do estudante1
                for qid in (q_obj, q_disc, q_com_img):
                    self.assertEqual(
                        client.post(
                            "/api/lista/questoes",
                            json={"questao_id": qid},
                            headers=hdrs["estudante1"],
                        ).status_code,
                        200,
                    )

                # Estudante exporta JSON (gabarito omitido por padrão)
                r_json_est = client.get("/api/lista/exportar/json", headers=hdrs["estudante1"])
                self.assertEqual(r_json_est.status_code, 200)
                self.assertIn("attachment; filename=", r_json_est.headers.get("Content-Disposition", ""))
                corpo_est = r_json_est.json()
                self.assertFalse(corpo_est["incluir_gabarito"])
                self.assertEqual(corpo_est["total_questoes"], 3)
                self.assertTrue(all(q["gabarito"] is None for q in corpo_est["questoes"]))

                # Estudante tentando solicitar gabarito oficial -> 403
                self.assertEqual(
                    client.get(
                        "/api/lista/exportar/json?incluir_gabarito=true",
                        headers=hdrs["estudante1"],
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    client.get(
                        "/api/lista/exportar/pdf?incluir_gabarito=true",
                        headers=hdrs["estudante1"],
                    ).status_code,
                    403,
                )

                # Estudante exporta PDF sem gabarito (com imagens incorporadas!)
                r_pdf_est = client.get("/api/lista/exportar/pdf", headers=hdrs["estudante1"])
                self.assertEqual(r_pdf_est.status_code, 200)
                self.assertEqual(r_pdf_est.headers["content-type"], "application/pdf")
                self.assertTrue(r_pdf_est.content.startswith(b"%PDF-"))
                with pymupdf.open(stream=r_pdf_est.content, filetype="pdf") as doc_pdf:
                    texto_pdf = "\n".join(p.get_text() for p in doc_pdf)
                    total_imgs = sum(len(p.get_images()) for p in doc_pdf)
                self.assertIn(q_obj, texto_pdf)
                self.assertIn(q_disc, texto_pdf)
                self.assertIn("[ANULADA]", texto_pdf)
                self.assertNotIn("Gabarito Oficial Consolidado", texto_pdf)
                self.assertNotIn(str(tmp), texto_pdf)  # Nunca expõe caminho interno!
                self.assertGreaterEqual(total_imgs, 2)

                # Professor exporta JSON e PDF com gabarito oficial consolidado
                r_json_prof = client.post(
                    "/api/exportar/json",
                    json={"questao_ids": [q_obj, q_disc, q_com_img]},
                    headers=hdrs["professor1"],
                )
                self.assertEqual(r_json_prof.status_code, 200)
                self.assertTrue(r_json_prof.json()["incluir_gabarito"])
                self.assertEqual(r_json_prof.json()["questoes"][0]["gabarito"], "B")

                r_pdf_prof = client.post(
                    "/api/exportar/pdf",
                    json={"questao_ids": [q_obj, q_disc, q_com_img], "incluir_gabarito": True},
                    headers=hdrs["professor1"],
                )
                self.assertEqual(r_pdf_prof.status_code, 200)
                with pymupdf.open(stream=r_pdf_prof.content, filetype="pdf") as doc_prof:
                    texto_prof = "\n".join(p.get_text() for p in doc_prof)
                self.assertIn("Gabarito Oficial Consolidado", texto_prof)
                self.assertIn(f"{q_obj}: B", texto_prof)
                self.assertIn(f"{q_com_img}: ANULADA", texto_prof)

                # Entradas inválidas, lista vazia e acesso cruzado à sessão de outro usuário
                self.assertEqual(
                    client.post(
                        "/api/exportar/json",
                        json={"questao_ids": []},
                        headers=hdrs["professor1"],
                    ).status_code,
                    422,
                )
                self.assertEqual(
                    client.post(
                        "/api/exportar/pdf",
                        json={"questao_ids": ["../../invalido"]},
                        headers=hdrs["professor1"],
                    ).status_code,
                    422,
                )
                sid_est1 = client.get("/api/lista", headers=hdrs["estudante1"]).json()["session_id"]
                self.assertEqual(
                    client.get(
                        f"/api/lista/exportar/pdf?session_id={sid_est1}",
                        headers=hdrs["estudante2"],
                    ).status_code,
                    403,
                )


class TestReadinessDependencias(unittest.TestCase):
    def test_health_preservado_e_health_ready_reflete_es_e_redis(self):
        rd = FakeRedis(disponivel=True)
        es = FakeElasticsearch(disponivel=True)
        app, _, _, _ = _criar_ambiente_teste(fake_redis=rd, fake_es=es)

        with TestClient(app) as client:
            r_ok = client.get("/health/ready")
            self.assertEqual(r_ok.status_code, 200)
            self.assertEqual(
                r_ok.json(),
                {
                    "status": "ok",
                    "service": "enade-api",
                    "dependencies": {
                        "elasticsearch": {"status": "ok"},
                        "redis": {"status": "ok"},
                    },
                },
            )

            # Redis cai -> /health permanece 200, /health/ready retorna 503 degradado
            rd.disponivel = False
            self.assertEqual(client.get("/health").status_code, 200)
            r_rd = client.get("/health/ready")
            self.assertEqual(r_rd.status_code, 503)
            self.assertEqual(r_rd.json()["status"], "degraded")
            self.assertEqual(r_rd.json()["dependencies"]["elasticsearch"]["status"], "ok")
            self.assertEqual(r_rd.json()["dependencies"]["redis"]["status"], "unavailable")

            # Elasticsearch cai -> /health/ready retorna 503 degradado
            rd.disponivel = True
            es.disponivel = False
            r_es = client.get("/health/ready")
            self.assertEqual(r_es.status_code, 503)
            self.assertEqual(r_es.json()["dependencies"]["elasticsearch"]["status"], "unavailable")
            self.assertEqual(r_es.json()["dependencies"]["redis"]["status"], "ok")

            # Conta ES de menor privilégio (ping()=False na raiz /, mas count() no índice funciona) -> 200
            es.count = lambda *, index: {"count": 3}
            r_lp = client.get("/health/ready")
            self.assertEqual(r_lp.status_code, 200)
            self.assertEqual(r_lp.json()["status"], "ok")


@unittest.skipUnless(
    EXECUTAR_TESTES_REDIS_REAL,
    "Defina RUN_LIVE_REDIS_TESTS=1 com Redis isolado ativo (REDIS_TEST_URL).",
)
class TestIntegracaoRedisReal(unittest.TestCase):
    def test_fluxo_real_redis_cache_ttl_sessao_e_exportacao(self):
        redis_url = os.getenv("REDIS_TEST_URL", "redis://127.0.0.1:16379/0")
        rcfg = ConfiguracoesRedis(
            enabled=True,
            url=redis_url,
            key_prefix=f"enade_it_{int(time.time())}",
            cache_enabled=True,
            cache_ttl_busca=2,
            cache_ttl_questao=5,
            cache_ttl_estatisticas=5,
            sessao_ttl=30,
            sessao_max_itens=10,
            exportacao_max_itens=10,
        )
        cliente_real = criar_cliente_redis(rcfg)
        self.assertIsNotNone(cliente_real)
        try:
            self.assertTrue(cliente_real.ping())
            app, es, _, hdrs = _criar_ambiente_teste(redis_config=rcfg, fake_redis=cliente_real)
            with TestClient(app) as client:
                # Readiness 200 real
                self.assertEqual(client.get("/health/ready").status_code, 200)

                # Cache MISS -> HIT -> expira em 2s -> MISS real
                r1 = client.get("/api/questoes?termo=banco", headers=hdrs["estudante1"])
                r2 = client.get("/api/questoes?termo=banco", headers=hdrs["estudante1"])
                self.assertEqual(r1.headers.get("X-Cache"), "MISS")
                self.assertEqual(r2.headers.get("X-Cache"), "HIT")
                self.assertEqual(es.search_calls, 1)

                time.sleep(2.3)
                r3 = client.get("/api/questoes?termo=banco", headers=hdrs["estudante1"])
                self.assertEqual(r3.headers.get("X-Cache"), "MISS")
                self.assertEqual(es.search_calls, 2)

                # Sessão real + persistência + exportação PDF real
                qid = EXEMPLO_QUESTAO_OBJETIVA["id"]
                add = client.post(
                    "/api/lista/questoes",
                    json={"questao_id": qid},
                    headers=hdrs["professor1"],
                )
                self.assertEqual(add.status_code, 200)
                sid = add.json()["session_id"]

                # Outro usuário bloqueado no Redis real
                self.assertEqual(
                    client.get(f"/api/sessoes/{sid}", headers=hdrs["estudante1"]).status_code,
                    403,
                )

                # Exportação PDF real
                pdf_resp = client.get("/api/lista/exportar/pdf", headers=hdrs["professor1"])
                self.assertEqual(pdf_resp.status_code, 200)
                self.assertTrue(pdf_resp.content.startswith(b"%PDF-"))
        finally:
            encerrar_cliente_redis(cliente_real)


if __name__ == "__main__":
    unittest.main()
