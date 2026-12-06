"""Testes de integração REAIS: FastAPI -> AutenticadorLDAP -> OpenLDAP (TLS/StartTLS)."""

import json
import os
from pathlib import Path
import unittest
from unittest.mock import Mock

from fastapi.testclient import TestClient

from api.auth.config import ConfiguracoesSeguranca
from api.auth.ldap_client import AutenticadorLDAP, CredenciaisInvalidasError
from api.auth.rate_limit import LimitadorTaxaLogin
from api.auth.tokens import GerenciadorJWT
from api.main import criar_app

RAIZ = Path(__file__).resolve().parents[1]
QUESTAO_OBJETIVA = json.loads(
    (RAIZ / "docs" / "exemplos" / "questao-objetiva.json").read_text(encoding="utf-8")
)

EXECUTAR_TESTES_REAIS = os.getenv("RUN_LIVE_SECURITY_TESTS") == "1"


def _mock_elasticsearch() -> Mock:
    cliente = Mock()
    cliente.search.return_value = {
        "hits": {
            "total": {"value": 1, "relation": "eq"},
            "hits": [
                {
                    "_id": QUESTAO_OBJETIVA["id"],
                    "_score": 1.0,
                    "_source": dict(QUESTAO_OBJETIVA),
                    "highlight": {"enunciado": ["<em>banco</em>"]},
                }
            ],
        },
        "aggregations": {
            "por_ano": {"buckets": [{"key": 2023, "doc_count": 1}]},
            "por_curso": {
                "buckets": [{"key": "Sistemas de Informação", "doc_count": 1}]
            },
            "por_tipo": {"buckets": [{"key": "objetiva", "doc_count": 1}]},
        },
    }
    cliente.get.return_value = {
        "_id": QUESTAO_OBJETIVA["id"],
        "found": True,
        "_source": dict(QUESTAO_OBJETIVA),
    }
    return cliente


@unittest.skipUnless(
    EXECUTAR_TESTES_REAIS,
    "Defina RUN_LIVE_SECURITY_TESTS=1 com OpenLDAP ativo para executar testes reais de LDAP.",
)
class TestIntegracaoLDAPReal(unittest.TestCase):
    def setUp(self):
        self.ca_cert = os.getenv("LDAP_CA_CERTS", str(RAIZ / "security/ldap/secrets/ca.crt"))
        self.bind_password = os.environ["LDAP_BIND_PASSWORD"]
        self.est_password = os.environ["LDAP_TEST_ESTUDANTE_PASSWORD"]
        self.prof_password = os.environ["LDAP_TEST_PROFESSOR_PASSWORD"]
        self.jwt_secret = os.environ["JWT_SECRET_KEY"]

    def _criar_client(self, ldap_url: str, use_starttls: bool) -> TestClient:
        sec_cfg = ConfiguracoesSeguranca(
            ldap_url=ldap_url,
            ldap_base_dn="dc=enade,dc=local",
            ldap_users_dn="ou=users,dc=enade,dc=local",
            ldap_groups_dn="ou=groups,dc=enade,dc=local",
            ldap_bind_dn="uid=svc-api,ou=services,dc=enade,dc=local",
            ldap_bind_password=self.bind_password,
            ldap_ca_certs=self.ca_cert,
            ldap_use_starttls=use_starttls,
            jwt_secret_key=self.jwt_secret,
            jwt_issuer="enade-api-live-test",
            jwt_expire_seconds=300,
        )
        app = criar_app(
            cliente_es=_mock_elasticsearch(),
            security_config=sec_cfg,
            ldap_authenticator=AutenticadorLDAP(sec_cfg),
            jwt_manager=GerenciadorJWT(
                secret_key=sec_cfg.jwt_secret_key,
                issuer=sec_cfg.jwt_issuer,
                expire_seconds=sec_cfg.jwt_expire_seconds,
            ),
            login_rate_limiter=LimitadorTaxaLogin(max_tentativas=20, janela_segundos=60),
        )
        return TestClient(app, raise_server_exceptions=False)

    def test_fluxo_completo_ldaps_e_starttls_com_rbac_real(self):
        for modo, url, starttls in (
            ("LDAPS-636", "ldaps://localhost:636", False),
            ("StartTLS-389", "ldap://localhost:389", True),
        ):
            with self.subTest(modo=modo):
                client = self._criar_client(url, starttls)

                # 1. Estudante autentica no OpenLDAP real -> busca e ID ok, estatísticas 403
                r_est = client.post(
                    "/api/auth/login",
                    json={"username": "estudante1", "password": self.est_password},
                )
                self.assertEqual(r_est.status_code, 200, r_est.text)
                self.assertEqual(r_est.json()["perfis"], ["estudante"])
                hdr_est = {"Authorization": f"Bearer {r_est.json()['access_token']}"}
                self.assertEqual(
                    client.get("/api/questoes", params={"termo": "banco"}, headers=hdr_est).status_code,
                    200,
                )
                self.assertEqual(
                    client.get(f"/api/questoes/{QUESTAO_OBJETIVA['id']}", headers=hdr_est).status_code,
                    200,
                )
                self.assertEqual(
                    client.get("/api/estatisticas", headers=hdr_est).status_code,
                    403,
                )

                # 2. Professor autentica no OpenLDAP real -> acesso completo incluindo estatísticas
                r_prof = client.post(
                    "/api/auth/login",
                    json={"username": "professor1", "password": self.prof_password},
                )
                self.assertEqual(r_prof.status_code, 200, r_prof.text)
                self.assertEqual(r_prof.json()["perfis"], ["professor"])
                hdr_prof = {"Authorization": f"Bearer {r_prof.json()['access_token']}"}
                self.assertEqual(
                    client.get("/api/estatisticas", headers=hdr_prof).status_code,
                    200,
                )

                # 3. Senha errada e usuário inexistente -> 401
                self.assertEqual(
                    client.post(
                        "/api/auth/login",
                        json={"username": "estudante1", "password": "senha-errada"},
                    ).status_code,
                    401,
                )
                self.assertEqual(
                    client.post(
                        "/api/auth/login",
                        json={"username": "usuario_inexistente", "password": self.est_password},
                    ).status_code,
                    401,
                )
                # 4. Injeção LDAP bloqueada na camada HTTP (422) e na camada LDAP (escape)
                self.assertEqual(
                    client.post(
                        "/api/auth/login",
                        json={"username": "*)(uid=*", "password": self.est_password},
                    ).status_code,
                    422,
                )
                with self.assertRaises(CredenciaisInvalidasError):
                    client.app.state.ldap_authenticator.autenticar(
                        "*)(uid=*", self.est_password
                    )


if __name__ == "__main__":
    unittest.main()
