"""Testes automatizados de integração do pipeline backend (Issue #54 — Fase 1).

Valida:
1. Publicador em lote de questões canônicas (`producer/publicar_lote_canonico.py`):
   - dry-run sobre exemplos oficiais;
   - rejeição fail-fast de JSON inválido e ID duplicado;
   - modo `--ignorar-invalidos`;
   - publicação com chave determinística (`id`), `acks="all"` e fechamento seguro.
2. Integração in-memory entre schema canônico (objetiva, discursiva, anulada e imagens),
   validador oficial, API REST autenticada (RBAC estudante/professor), sessões/listas
   com isolamento entre usuários, cache Redis simulado e exportação JSON/PDF.
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from PIL import Image

from api.auth.config import ConfiguracoesSeguranca
from api.auth.models import UsuarioAutenticado
from api.auth.rate_limit import LimitadorTaxaLogin
from api.auth.tokens import GerenciadorJWT
from api.cache import CacheConsultas
from api.main import criar_app
from api.redis_client import ConfiguracoesRedis
from api.sessoes import GerenciadorSessoesLista
from consumer.indexacao import indexar_questao
from producer.publicar_lote_canonico import (
    main as main_publicar_lote,
    publicar_lote_canonico,
)
from scripts.validar_modelo import CAMINHO_SCHEMA, validar_documento

RAIZ = Path(__file__).resolve().parents[1]
DIR_EXEMPLOS = RAIZ / "docs" / "exemplos"


class _FakeRedis:
    """Stub minimalista de Redis em memória para testes determinísticos de integração."""

    def __init__(self) -> None:
        self._dados: dict[str, str] = {}

    def ping(self) -> bool:
        return True

    def get(self, chave: str) -> str | None:
        return self._dados.get(chave)

    def set(self, chave: str, valor: str, ex: int | None = None, nx: bool = False) -> bool:
        if nx and chave in self._dados:
            return False
        self._dados[chave] = str(valor)
        return True

    def ttl(self, chave: str) -> int:
        return 3600 if chave in self._dados else -2

    def setex(self, chave: str, ttl: int, valor: str) -> bool:
        self._dados[chave] = str(valor)
        return True

    def incr(self, chave: str) -> int:
        atual = int(self._dados.get(chave, "0")) + 1
        self._dados[chave] = str(atual)
        return atual

    def delete(self, *chaves: str) -> int:
        removidos = 0
        for c in chaves:
            if c in self._dados:
                del self._dados[c]
                removidos += 1
        return removidos

    def expire(self, chave: str, ttl: int) -> bool:
        return chave in self._dados

    def close(self) -> None:
        pass


class _FakeElasticsearch:
    """Stub de Elasticsearch em memória compatível com `indexar_questao` e API REST."""

    def __init__(self) -> None:
        self.docs: dict[str, dict] = {}

    def ping(self) -> bool:
        return True

    def index(self, index: str, id: str, document: dict) -> dict:
        resultado = "updated" if id in self.docs else "created"
        self.docs[id] = dict(document)
        return {"_index": index, "_id": id, "result": resultado}

    def get(self, index: str, id: str) -> dict:
        if id not in self.docs:
            return {"_index": index, "_id": id, "found": False}
        return {"_index": index, "_id": id, "found": True, "_source": dict(self.docs[id])}

    def search(self, index: str, **kwargs) -> dict:
        body = kwargs.get("body") or kwargs
        if "aggs" in body:
            por_ano: dict[int, int] = {}
            por_curso: dict[str, int] = {}
            por_tipo: dict[str, int] = {}
            for doc in self.docs.values():
                por_ano[doc["ano"]] = por_ano.get(doc["ano"], 0) + 1
                por_curso[doc["curso"]] = por_curso.get(doc["curso"], 0) + 1
                por_tipo[doc["tipo_questao"]] = por_tipo.get(doc["tipo_questao"], 0) + 1
            return {
                "hits": {"total": {"value": len(self.docs), "relation": "eq"}, "hits": []},
                "aggregations": {
                    "por_ano": {
                        "buckets": [{"key": k, "doc_count": v} for k, v in sorted(por_ano.items())]
                    },
                    "por_curso": {
                        "buckets": [{"key": k, "doc_count": v} for k, v in sorted(por_curso.items())]
                    },
                    "por_tipo": {
                        "buckets": [{"key": k, "doc_count": v} for k, v in sorted(por_tipo.items())]
                    },
                },
            }

        query_text = ""
        try:
            query_text = body["query"]["bool"]["must"][0]["match"]["enunciado"]["query"].lower()
        except Exception:
            query_text = ""

        hits = []
        for qid, doc in self.docs.items():
            if not query_text or query_text in doc["enunciado"].lower():
                hits.append(
                    {
                        "_id": qid,
                        "_score": 1.5,
                        "_source": dict(doc),
                        "highlight": {"enunciado": [f"<em>{query_text}</em>"]},
                    }
                )
        return {
            "hits": {"total": {"value": len(hits), "relation": "eq"}, "hits": hits},
        }


class _FakeLDAP:
    def autenticar(self, username: str, password: str) -> UsuarioAutenticado:
        if username == "estudante1" and password == "est-pass":
            return UsuarioAutenticado(username="estudante1", perfis=("estudante",))
        if username == "professor1" and password == "prof-pass":
            return UsuarioAutenticado(username="professor1", perfis=("professor",))
        from api.auth.ldap_client import CredenciaisInvalidasError

        raise CredenciaisInvalidasError("Credenciais inválidas.")


class TestPublicadorLoteCanonico(unittest.TestCase):
    def test_dry_run_valida_exemplos_oficiais(self) -> None:
        relatorio = publicar_lote_canonico(DIR_EXEMPLOS, dry_run=True)
        self.assertTrue(relatorio["dry_run"])
        self.assertEqual(relatorio["total_arquivos"], 2)
        self.assertEqual(relatorio["validos"], 2)
        self.assertEqual(relatorio["invalidos"], 0)
        self.assertEqual(relatorio["publicados"], 0)

    def test_rejeita_lote_com_invalido_e_id_duplicado(self) -> None:
        exemplo = json.loads((DIR_EXEMPLOS / "questao-objetiva.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp)
            (pasta / "01_ok.json").write_text(json.dumps(exemplo), encoding="utf-8")
            (pasta / "02_duplicado.json").write_text(json.dumps(exemplo), encoding="utf-8")
            (pasta / "03_invalido.json").write_text('{"id": ""}', encoding="utf-8")

            factory = Mock()
            relatorio = publicar_lote_canonico(pasta, produtor_factory=factory)
            self.assertEqual(relatorio["total_arquivos"], 3)
            self.assertEqual(relatorio["validos"], 1)
            self.assertEqual(relatorio["invalidos"], 2)
            self.assertEqual(relatorio["publicados"], 0)
            factory.assert_not_called()

    def test_publica_lote_com_chave_deterministica_e_fecha_produtor(self) -> None:
        produtor_mock = Mock()
        envios: list[tuple[str, bytes, bytes]] = []

        def fake_send(topico: str, key: bytes, value: bytes):
            envios.append((topico, key, value))
            futuro = Mock()
            futuro.get.return_value = SimpleNamespace(
                topic=topico, partition=0, offset=len(envios) - 1
            )
            return futuro

        produtor_mock.send.side_effect = fake_send
        factory = Mock(return_value=produtor_mock)

        relatorio = publicar_lote_canonico(
            DIR_EXEMPLOS,
            topico="enade-questoes-teste",
            bootstrap_servers="127.0.0.1:39092",
            produtor_factory=factory,
        )

        self.assertEqual(relatorio["publicados"], 2)
        self.assertEqual(relatorio["falhas_envio"], 0)
        self.assertEqual(len(envios), 2)
        for topico, chave, valor in envios:
            self.assertEqual(topico, "enade-questoes-teste")
            doc = json.loads(valor.decode("utf-8"))
            self.assertEqual(chave.decode("utf-8"), doc["id"])
        produtor_mock.flush.assert_called_once()
        produtor_mock.close.assert_called_once()

    def test_ignorar_invalidos_publica_somente_validos(self) -> None:
        exemplo = json.loads((DIR_EXEMPLOS / "questao-discursiva.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp)
            (pasta / "01_valida.json").write_text(json.dumps(exemplo), encoding="utf-8")
            (pasta / "02_quebrada.json").write_text("{invalido", encoding="utf-8")

            produtor_mock = Mock()
            futuro = Mock()
            futuro.get.return_value = SimpleNamespace(topic="enade-questoes", partition=1, offset=0)
            produtor_mock.send.return_value = futuro

            relatorio = publicar_lote_canonico(
                pasta,
                ignorar_invalidos=True,
                produtor_factory=Mock(return_value=produtor_mock),
            )
            self.assertEqual(relatorio["validos"], 1)
            self.assertEqual(relatorio["invalidos"], 1)
            self.assertEqual(relatorio["publicados"], 1)
            self.assertEqual(relatorio["ids_publicados"], [exemplo["id"]])

    def test_diretorio_vazio_e_inexistente_tratados_com_seguranca(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pasta_vazia = Path(tmp)
            with self.assertRaises(FileNotFoundError):
                publicar_lote_canonico(pasta_vazia, dry_run=True)

            self.assertEqual(
                main_publicar_lote(["--diretorio", str(pasta_vazia), "--dry-run"]),
                1,
            )

            inexistente = pasta_vazia / "nao_existe"
            with self.assertRaises(FileNotFoundError):
                publicar_lote_canonico(inexistente, dry_run=True)
            self.assertEqual(
                main_publicar_lote(["--diretorio", str(inexistente), "--dry-run"]),
                1,
            )

    def test_falha_parcial_envio_registra_erro_fecha_produtor_e_cli_retorna_1(self) -> None:
        produtor_mock = Mock()
        chamadas = {"n": 0}

        def send_com_falha(topico: str, key: bytes, value: bytes):
            chamadas["n"] += 1
            futuro = Mock()
            if chamadas["n"] == 1:
                futuro.get.side_effect = RuntimeError("broker indisponivel temporariamente")
            else:
                futuro.get.return_value = SimpleNamespace(topic=topico, partition=0, offset=1)
            return futuro

        produtor_mock.send.side_effect = send_com_falha
        relatorio = publicar_lote_canonico(
            DIR_EXEMPLOS,
            produtor_factory=Mock(return_value=produtor_mock),
        )
        self.assertEqual(relatorio["publicados"], 1)
        self.assertEqual(relatorio["falhas_envio"], 1)
        self.assertEqual(len(relatorio["erros_envio"]), 1)
        produtor_mock.close.assert_called_once()

        with patch(
            "producer.publicar_lote_canonico.publicar_lote_canonico",
            return_value=relatorio,
        ):
            self.assertEqual(
                main_publicar_lote(["--diretorio", str(DIR_EXEMPLOS)]),
                1,
            )

    def test_opcoes_seguranca_kafka_gssapi_propagadas_para_produtor(self) -> None:
        produtor_mock = Mock()
        futuro = Mock()
        futuro.get.return_value = SimpleNamespace(topic="enade-questoes", partition=0, offset=0)
        produtor_mock.send.return_value = futuro
        factory = Mock(return_value=produtor_mock)

        env_seguro = {
            "KAFKA_SECURITY_PROTOCOL": "SASL_SSL",
            "KAFKA_SASL_MECHANISM": "GSSAPI",
            "KAFKA_SASL_KERBEROS_SERVICE_NAME": "kafka",
            "KAFKA_SSL_CAFILE": "/etc/kafka/tls/ca.crt",
        }
        with patch.dict(os.environ, env_seguro, clear=False):
            relatorio = publicar_lote_canonico(
                DIR_EXEMPLOS,
                bootstrap_servers="kafka-krb5:9094",
                produtor_factory=factory,
            )

        self.assertEqual(relatorio["publicados"], 2)
        factory.assert_called_once_with(
            bootstrap_servers="kafka-krb5:9094",
            acks="all",
            retries=3,
            security_protocol="SASL_SSL",
            sasl_mechanism="GSSAPI",
            sasl_kerberos_service_name="kafka",
            ssl_cafile="/etc/kafka/tls/ca.crt",
        )

    def test_ignorar_invalidos_com_zero_validos_retorna_exit_1(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp)
            (pasta / "01_ruim.json").write_text('{"id": ""}', encoding="utf-8")
            self.assertEqual(
                main_publicar_lote(
                    ["--diretorio", str(pasta), "--ignorar-invalidos", "--dry-run"]
                ),
                1,
            )

    def test_reexecucao_lote_preserva_idempotencia_final_no_elasticsearch(self) -> None:
        mensagens_kafka: list[bytes] = []
        produtor_mock = Mock()

        def fake_send(topico: str, key: bytes, value: bytes):
            mensagens_kafka.append(value)
            futuro = Mock()
            futuro.get.return_value = SimpleNamespace(
                topic=topico, partition=0, offset=len(mensagens_kafka) - 1
            )
            return futuro

        produtor_mock.send.side_effect = fake_send
        factory = Mock(return_value=produtor_mock)

        # Duas execuções do publicador geram 4 mensagens no Kafka (at-least-once),
        # mas a indexação por _id determinístico preserva exatamente 2 documentos finais.
        r1 = publicar_lote_canonico(DIR_EXEMPLOS, produtor_factory=factory)
        r2 = publicar_lote_canonico(DIR_EXEMPLOS, produtor_factory=factory)
        self.assertEqual(r1["publicados"], 2)
        self.assertEqual(r2["publicados"], 2)
        self.assertEqual(len(mensagens_kafka), 4)

        es_fake = _FakeElasticsearch()
        for raw in mensagens_kafka:
            indexar_questao(es_fake, json.loads(raw.decode("utf-8")))
        self.assertEqual(len(es_fake.docs), 2)


class TestPipelineIntegradoInMemory(unittest.TestCase):
    def test_fluxo_canonico_indexacao_api_cache_sessoes_exportacao_e_rbac(self) -> None:
        schema = json.loads(CAMINHO_SCHEMA.read_text(encoding="utf-8"))
        validador = Draft202012Validator(schema)

        q_obj = json.loads((DIR_EXEMPLOS / "questao-objetiva.json").read_text(encoding="utf-8"))
        q_disc = json.loads((DIR_EXEMPLOS / "questao-discursiva.json").read_text(encoding="utf-8"))

        with tempfile.TemporaryDirectory() as tmp:
            base_imgs = Path(tmp)
            pasta_imgs = base_imgs / "2023" / "sistemas_de_informacao" / "questoes_canonicas" / "imagens"
            pasta_imgs.mkdir(parents=True, exist_ok=True)
            img_path = pasta_imgs / "diagrama_teste.png"
            Image.new("RGB", (60, 40), color=(30, 90, 160)).save(img_path)

            q_obj["imagens_enunciado"] = ["imagens/diagrama_teste.png"]

            # 1. Validação canônica + indexação idempotente
            self.assertEqual(validar_documento(validador, q_obj), [])
            self.assertEqual(validar_documento(validador, q_disc), [])

            es_fake = _FakeElasticsearch()
            self.assertEqual(indexar_questao(es_fake, q_obj)["result"], "created")
            self.assertEqual(indexar_questao(es_fake, q_obj)["result"], "updated")
            self.assertEqual(indexar_questao(es_fake, q_disc)["result"], "created")
            self.assertEqual(len(es_fake.docs), 2)

            # 2. FastAPI + JWT/RBAC + Cache Redis + Sessões + Exportação JSON/PDF
            redis_fake = _FakeRedis()
            rcfg = ConfiguracoesRedis(
                enabled=True,
                cache_enabled=True,
                imagens_base_dir=str(base_imgs),
            )
            sec_cfg = ConfiguracoesSeguranca(
                ldap_url="ldaps://localhost:636",
                ldap_bind_password="test-bind-password",
                jwt_secret_key="x" * 40,
            )
            app = criar_app(
                cliente_es=es_fake,
                security_config=sec_cfg,
                ldap_authenticator=_FakeLDAP(),
                jwt_manager=GerenciadorJWT(secret_key=sec_cfg.jwt_secret_key),
                login_rate_limiter=LimitadorTaxaLogin(20, 60),
                redis_config=rcfg,
                redis_client=redis_fake,
                cache_consultas=CacheConsultas(redis_fake, rcfg),
                sessoes_manager=GerenciadorSessoesLista(redis_fake, rcfg),
            )
            client = TestClient(app)

            self.assertEqual(client.get("/health").status_code, 200)
            r_ready = client.get("/health/ready")
            self.assertEqual(r_ready.status_code, 200)
            self.assertEqual(r_ready.json()["status"], "ok")

            # Sem token -> 401
            self.assertEqual(client.get("/api/questoes", params={"termo": "bancos"}).status_code, 401)
            self.assertEqual(client.get("/api/estatisticas").status_code, 401)

            # Login estudante e professor
            tok_est = client.post(
                "/api/auth/login", json={"username": "estudante1", "password": "est-pass"}
            ).json()["access_token"]
            tok_prof = client.post(
                "/api/auth/login", json={"username": "professor1", "password": "prof-pass"}
            ).json()["access_token"]
            hdr_est = {"Authorization": f"Bearer {tok_est}"}
            hdr_prof = {"Authorization": f"Bearer {tok_prof}"}

            # Cache MISS -> HIT na busca
            r1 = client.get("/api/questoes", params={"termo": "banco"}, headers=hdr_est)
            r2 = client.get("/api/questoes", params={"termo": "banco"}, headers=hdr_est)
            self.assertEqual(r1.status_code, 200)
            self.assertEqual(r1.headers.get("X-Cache"), "MISS")
            self.assertEqual(r2.headers.get("X-Cache"), "HIT")

            # RBAC estatísticas e métricas de cache
            self.assertEqual(client.get("/api/estatisticas", headers=hdr_est).status_code, 403)
            self.assertEqual(client.get("/api/metricas/cache", headers=hdr_est).status_code, 403)
            r_est = client.get("/api/estatisticas", headers=hdr_prof)
            self.assertEqual(r_est.status_code, 200)
            self.assertEqual(r_est.json()["total_questoes"], 2)

            # Sessão/lista e isolamento entre usuários
            sess_est = client.post("/api/sessoes", headers=hdr_est).json()["session_id"]
            self.assertEqual(
                client.get(f"/api/sessoes/{sess_est}", headers=hdr_prof).status_code,
                403,
            )
            self.assertEqual(
                client.post(
                    "/api/lista/questoes",
                    json={"questao_id": q_obj["id"], "session_id": sess_est},
                    headers=hdr_est,
                ).status_code,
                200,
            )
            self.assertEqual(
                client.post(
                    "/api/lista/questoes",
                    json={"questao_id": q_disc["id"], "session_id": sess_est},
                    headers=hdr_est,
                ).status_code,
                200,
            )

            # Exportação JSON e PDF com RBAC de gabarito
            self.assertEqual(
                client.get(
                    "/api/lista/exportar/json",
                    params={"session_id": sess_est, "incluir_gabarito": "true"},
                    headers=hdr_est,
                ).status_code,
                403,
            )
            r_json_est = client.get(
                "/api/lista/exportar/json",
                params={"session_id": sess_est},
                headers=hdr_est,
            )
            self.assertEqual(r_json_est.status_code, 200)
            payload_est = r_json_est.json()
            self.assertFalse(payload_est["incluir_gabarito"])
            self.assertTrue(all(q["gabarito"] is None for q in payload_est["questoes"]))

            r_pdf_prof = client.post(
                "/api/exportar/pdf",
                json={"questao_ids": [q_obj["id"], q_disc["id"]], "incluir_gabarito": True},
                headers=hdr_prof,
            )
            self.assertEqual(r_pdf_prof.status_code, 200)
            self.assertTrue(r_pdf_prof.content.startswith(b"%PDF-"))


if __name__ == "__main__":
    unittest.main()
