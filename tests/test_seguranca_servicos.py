"""Testes unitários e de integração real da segurança serviço-a-serviço (Kafka GSSAPI e Elasticsearch TLS/Auth)."""

import json
import logging
import os
from pathlib import Path
import ssl
import unittest
from unittest.mock import Mock, patch
import urllib.error
import urllib.request

from elasticsearch.exceptions import AuthenticationException, AuthorizationException
from fastapi.testclient import TestClient

from api.auth.config import ConfiguracoesSeguranca
from api.auth.ldap_client import AutenticadorLDAP
from api.auth.rate_limit import LimitadorTaxaLogin
from api.auth.tokens import GerenciadorJWT
from api.config import ConfiguracoesAPI, carregar_configuracoes
from api.elasticsearch_client import criar_cliente_elasticsearch
from api.main import criar_app
from consumer.consumir_questoes import (
    _carregar_opcoes_elasticsearch,
    _carregar_opcoes_kafka_seguranca,
)
from consumer.indexacao import INDICE_QUESTOES
from producer.publicar_questao import carregar_opcoes_kafka_seguranca

RAIZ = Path(__file__).resolve().parents[1]
EXECUTAR_TESTES_REAIS = os.getenv("RUN_LIVE_SECURITY_TESTS") == "1"


class TestSegurancaServicosUnitario(unittest.TestCase):
    def test_config_elasticsearch_tls_auth_e_mascara_segredos_em_repr(self):
        with patch.dict(
            os.environ,
            {
                "ELASTICSEARCH_URL": "https://elasticsearch-sec:9200",
                "ELASTICSEARCH_CA_CERTS": "security/elasticsearch/secrets/ca.crt",
                "ELASTICSEARCH_VERIFY_CERTS": "true",
                "ELASTICSEARCH_USERNAME": "svc_api",
                "ELASTICSEARCH_PASSWORD": "SenhaSuperSecretaES!123",
                "ELASTICSEARCH_API_KEY": "ApiKeyUltraSecretaXYZ",
            },
            clear=True,
        ):
            cfg = carregar_configuracoes()
            self.assertEqual(cfg.elasticsearch_url, "https://elasticsearch-sec:9200")
            self.assertEqual(
                cfg.elasticsearch_ca_certs, "security/elasticsearch/secrets/ca.crt"
            )
            self.assertTrue(cfg.elasticsearch_verify_certs)
            self.assertEqual(cfg.elasticsearch_username, "svc_api")
            self.assertEqual(cfg.elasticsearch_password, "SenhaSuperSecretaES!123")
            self.assertEqual(cfg.elasticsearch_api_key, "ApiKeyUltraSecretaXYZ")

            texto_repr = repr(cfg)
            self.assertNotIn("SenhaSuperSecretaES!123", texto_repr)
            self.assertNotIn("ApiKeyUltraSecretaXYZ", texto_repr)

    def test_config_elasticsearch_rejeita_usuario_ou_senha_isolados(self):
        with patch.dict(
            os.environ,
            {"ELASTICSEARCH_USERNAME": "svc_api"},
            clear=True,
        ):
            with self.assertRaises(ValueError):
                carregar_configuracoes()

        with patch.dict(
            os.environ,
            {"ELASTICSEARCH_PASSWORD": "segredo-isolado"},
            clear=True,
        ):
            with self.assertRaises(ValueError):
                carregar_configuracoes()

    def test_criar_cliente_elasticsearch_passa_tls_auth_sem_vazar_segredos_em_logs(self):
        cfg = ConfiguracoesAPI(
            elasticsearch_url="https://127.0.0.1:9201",
            elasticsearch_ca_certs="security/elasticsearch/secrets/ca.crt",
            elasticsearch_verify_certs=True,
            elasticsearch_username="svc_api",
            elasticsearch_password="SenhaNuncaLogada!999",
        )
        with patch("api.elasticsearch_client.Elasticsearch") as es_cls:
            es_cls.return_value = Mock()
            with self.assertLogs("api.elasticsearch_client", level=logging.INFO) as logs:
                criar_cliente_elasticsearch(cfg)

            es_cls.assert_called_once_with(
                "https://127.0.0.1:9201",
                request_timeout=cfg.elasticsearch_request_timeout,
                max_retries=cfg.elasticsearch_max_retries,
                retry_on_timeout=cfg.elasticsearch_retry_on_timeout,
                verify_certs=True,
                ca_certs="security/elasticsearch/secrets/ca.crt",
                basic_auth=("svc_api", "SenhaNuncaLogada!999"),
            )
            self.assertNotIn("SenhaNuncaLogada!999", "\n".join(logs.output))

    def test_opcoes_kafka_kerberos_produtor_e_consumidor(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(carregar_opcoes_kafka_seguranca(), {})
            self.assertEqual(_carregar_opcoes_kafka_seguranca(), {})

        env_gssapi = {
            "KAFKA_SECURITY_PROTOCOL": "SASL_SSL",
            "KAFKA_SASL_MECHANISM": "GSSAPI",
            "KAFKA_SASL_KERBEROS_SERVICE_NAME": "kafka",
            "KAFKA_SSL_CAFILE": "/etc/kafka/tls/ca.crt",
        }
        esperado = {
            "security_protocol": "SASL_SSL",
            "sasl_mechanism": "GSSAPI",
            "sasl_kerberos_service_name": "kafka",
            "ssl_cafile": "/etc/kafka/tls/ca.crt",
        }
        with patch.dict(os.environ, env_gssapi, clear=True):
            self.assertEqual(carregar_opcoes_kafka_seguranca(), esperado)
            self.assertEqual(_carregar_opcoes_kafka_seguranca(), esperado)

    def test_opcoes_elasticsearch_consumidor_com_tls_verify_certs_e_validacao(self):
        with patch.dict(
            os.environ,
            {
                "ELASTICSEARCH_URL": "https://127.0.0.1:9201",
                "ELASTICSEARCH_CA_CERTS": "security/elasticsearch/secrets/ca.crt",
                "ELASTICSEARCH_VERIFY_CERTS": "true",
                "ELASTICSEARCH_API_KEY": "chave-teste",
            },
            clear=True,
        ):
            url, kwargs = _carregar_opcoes_elasticsearch()
            self.assertEqual(url, "https://127.0.0.1:9201")
            self.assertEqual(kwargs["ca_certs"], "security/elasticsearch/secrets/ca.crt")
            self.assertTrue(kwargs["verify_certs"])
            self.assertEqual(kwargs["api_key"], "chave-teste")

        with patch.dict(
            os.environ,
            {
                "ELASTICSEARCH_URL": "https://127.0.0.1:9201",
                "ELASTICSEARCH_VERIFY_CERTS": "talvez",
            },
            clear=True,
        ):
            with self.assertRaises(ValueError):
                _carregar_opcoes_elasticsearch()

        with patch.dict(
            os.environ,
            {
                "ELASTICSEARCH_URL": "https://127.0.0.1:9201",
                "ELASTICSEARCH_USERNAME": "svc_consumer",
            },
            clear=True,
        ):
            with self.assertRaises(ValueError):
                _carregar_opcoes_elasticsearch()


@unittest.skipUnless(
    EXECUTAR_TESTES_REAIS,
    "Defina RUN_LIVE_SECURITY_TESTS=1 com Elasticsearch seguro e OpenLDAP ativos.",
)
class TestIntegracaoElasticsearchSeguroReal(unittest.TestCase):
    def setUp(self):
        self.ca_cert = os.getenv(
            "ELASTICSEARCH_CA_CERTS",
            str(RAIZ / "security/elasticsearch/secrets/ca.crt"),
        )
        self.es_url = os.getenv("ELASTICSEARCH_SEC_URL", "https://127.0.0.1:9201")
        self.svc_user = os.environ["ELASTIC_API_USER"]
        self.svc_password = os.environ["ELASTIC_API_PASSWORD"]

    def test_elasticsearch_https_rejeita_sem_credenciais_e_aplica_menor_privilegio(self):
        ctx = ssl.create_default_context(cafile=self.ca_cert)
        with self.assertRaises(urllib.error.HTTPError) as ctx_err:
            urllib.request.urlopen(self.es_url, context=ctx, timeout=10)
        try:
            self.assertEqual(ctx_err.exception.code, 401)
        finally:
            ctx_err.exception.close()

        es_invalido = criar_cliente_elasticsearch(
            ConfiguracoesAPI(
                elasticsearch_url=self.es_url,
                elasticsearch_ca_certs=self.ca_cert,
                elasticsearch_username=self.svc_user,
                elasticsearch_password="senha-incorreta",
            )
        )
        try:
            with self.assertRaises(AuthenticationException):
                es_invalido.info()
        finally:
            es_invalido.close()

        es_svc = criar_cliente_elasticsearch(
            ConfiguracoesAPI(
                elasticsearch_url=self.es_url,
                elasticsearch_ca_certs=self.ca_cert,
                elasticsearch_username=self.svc_user,
                elasticsearch_password=self.svc_password,
            )
        )
        try:
            with self.assertRaises(AuthorizationException):
                es_svc.index(
                    index=INDICE_QUESTOES,
                    id="bloqueado-escrita",
                    document={"ano": 2023},
                )

            sec_cfg = ConfiguracoesSeguranca(
                ldap_url="ldaps://localhost:636",
                ldap_bind_password=os.environ["LDAP_BIND_PASSWORD"],
                ldap_ca_certs=str(RAIZ / "security/ldap/secrets/ca.crt"),
                ldap_use_starttls=False,
                jwt_secret_key=os.environ["JWT_SECRET_KEY"],
            )
            app = criar_app(
                cliente_es=es_svc,
                security_config=sec_cfg,
                ldap_authenticator=AutenticadorLDAP(sec_cfg),
                jwt_manager=GerenciadorJWT(sec_cfg.jwt_secret_key),
                login_rate_limiter=LimitadorTaxaLogin(20, 60),
            )
            client = TestClient(app)
            r_prof = client.post(
                "/api/auth/login",
                json={
                    "username": "professor1",
                    "password": os.environ["LDAP_TEST_PROFESSOR_PASSWORD"],
                },
            )
            self.assertEqual(r_prof.status_code, 200)
            hdr = {"Authorization": f"Bearer {r_prof.json()['access_token']}"}
            r_est = client.get("/api/estatisticas", headers=hdr)
            self.assertEqual(r_est.status_code, 200)
            self.assertGreaterEqual(r_est.json()["total_questoes"], 1)
        finally:
            es_svc.close()


if __name__ == "__main__":
    unittest.main()
