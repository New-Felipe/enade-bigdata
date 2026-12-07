"""Testes unitários e HTTP (TestClient) de autenticação LDAP, JWT e RBAC (Issue #51)."""

import base64
import json
import logging
import os
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import jwt
from fastapi.testclient import TestClient

from api.auth.config import ConfiguracoesSeguranca, carregar_configuracoes_seguranca
from api.auth.ldap_client import (
    AutenticadorLDAP,
    CredenciaisInvalidasError,
    LDAPIndisponivelError,
    UsuarioSemPerfilError,
    _sanitizar_para_log,
)
from api.auth.models import UsuarioAutenticado
from api.auth.rate_limit import LimitadorTaxaLogin, LimiteTentativasExcedidoError
from api.auth.tokens import GerenciadorJWT, TokenInvalidoError
from api.main import criar_app

RAIZ = Path(__file__).resolve().parents[1]
QUESTAO_OBJETIVA = json.loads(
    (RAIZ / "docs" / "exemplos" / "questao-objetiva.json").read_text(encoding="utf-8")
)
SEGREDO_TESTE = "segredo-super-seguro-enade-issue-51-com-mais-de-32-chars"


class _FakeLDAPAuthenticator:
    """Autenticador LDAP em memória para testes determinísticos de fluxo HTTP/RBAC."""

    def __init__(self) -> None:
        self.usuarios = {
            "estudante1": ("senha-est-123", ("estudante",)),
            "professor1": ("senha-prof-456", ("professor",)),
            "semgrupo": ("senha-sem-789", ()),
        }
        self.indisponivel = False

    def autenticar(self, username: str, password: str) -> UsuarioAutenticado:
        if self.indisponivel:
            raise LDAPIndisponivelError("Servidor LDAP fora do ar.")
        registro = self.usuarios.get(username)
        if registro is None or registro[0] != password:
            raise CredenciaisInvalidasError("Credenciais inválidas.")
        perfis = registro[1]
        if not perfis:
            raise UsuarioSemPerfilError("Usuário sem grupo autorizado.")
        return UsuarioAutenticado(username=username, perfis=perfis)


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


class TestSegurancaJWTConfigRateLimit(unittest.TestCase):
    def test_jwt_rejeita_segredo_curto(self):
        with self.assertRaises(ValueError):
            GerenciadorJWT(secret_key="curto-demais")

    def test_jwt_emite_valida_e_nao_expoe_senha(self):
        gerenciador = GerenciadorJWT(
            secret_key=SEGREDO_TESTE,
            issuer="enade-api-test",
            expire_seconds=120,
        )
        usuario = UsuarioAutenticado(username="estudante1", perfis=("estudante",))
        token, expira = gerenciador.emitir_token(usuario)
        self.assertEqual(expira, 120)

        payload_raw = jwt.decode(
            token,
            SEGREDO_TESTE,
            algorithms=["HS256"],
            issuer="enade-api-test",
        )
        self.assertEqual(payload_raw["sub"], "estudante1")
        self.assertEqual(payload_raw["roles"], ["estudante"])
        self.assertIn("exp", payload_raw)
        self.assertIn("iat", payload_raw)
        self.assertNotIn("password", payload_raw)
        self.assertNotIn("senha", payload_raw)

        validado = gerenciador.validar_token(token)
        self.assertEqual(validado.username, "estudante1")
        self.assertEqual(validado.perfis, ("estudante",))

    def test_jwt_rejeita_expirado_adulterado_alg_none_e_issuer_invalido(self):
        gerenciador = GerenciadorJWT(
            secret_key=SEGREDO_TESTE,
            issuer="enade-api-test",
            expire_seconds=60,
        )
        agora = int(time.time())

        # Token expirado
        token_expirado = jwt.encode(
            {
                "sub": "professor1",
                "roles": ["professor"],
                "iss": "enade-api-test",
                "iat": agora - 120,
                "exp": agora - 10,
            },
            SEGREDO_TESTE,
            algorithm="HS256",
        )
        with self.assertRaises(TokenInvalidoError):
            gerenciador.validar_token(token_expirado)

        # Token assinado com outro segredo (adulterado)
        token_outra_chave = jwt.encode(
            {
                "sub": "professor1",
                "roles": ["professor"],
                "iss": "enade-api-test",
                "iat": agora,
                "exp": agora + 60,
            },
            "outro-segredo-completamente-diferente-32-bytes",
            algorithm="HS256",
        )
        with self.assertRaises(TokenInvalidoError):
            gerenciador.validar_token(token_outra_chave)

        # Token alg: none
        header_none = (
            base64.urlsafe_b64encode(
                json.dumps({"alg": "none", "typ": "JWT"}).encode("utf-8")
            )
            .decode("ascii")
            .rstrip("=")
        )
        payload_none = (
            base64.urlsafe_b64encode(
                json.dumps(
                    {
                        "sub": "professor1",
                        "roles": ["professor"],
                        "iss": "enade-api-test",
                        "iat": agora,
                        "exp": agora + 60,
                    }
                ).encode("utf-8")
            )
            .decode("ascii")
            .rstrip("=")
        )
        token_alg_none = f"{header_none}.{payload_none}."
        with self.assertRaises(TokenInvalidoError):
            gerenciador.validar_token(token_alg_none)

        # Token com algoritmo divergente (HS512)
        token_hs512 = jwt.encode(
            {
                "sub": "professor1",
                "roles": ["professor"],
                "iss": "enade-api-test",
                "iat": agora,
                "exp": agora + 60,
            },
            SEGREDO_TESTE,
            algorithm="HS512",
        )
        with self.assertRaises(TokenInvalidoError):
            gerenciador.validar_token(token_hs512)

        # Token com issuer diferente
        token_outro_iss = jwt.encode(
            {
                "sub": "professor1",
                "roles": ["professor"],
                "iss": "outro-emissor",
                "iat": agora,
                "exp": agora + 60,
            },
            SEGREDO_TESTE,
            algorithm="HS256",
        )
        with self.assertRaises(TokenInvalidoError):
            gerenciador.validar_token(token_outro_iss)

        # Token com perfil inexistente
        token_perfil_invalido = jwt.encode(
            {
                "sub": "professor1",
                "roles": ["admin_falso"],
                "iss": "enade-api-test",
                "iat": agora,
                "exp": agora + 60,
            },
            SEGREDO_TESTE,
            algorithm="HS256",
        )
        with self.assertRaises(TokenInvalidoError):
            gerenciador.validar_token(token_perfil_invalido)

    def test_config_rejeita_ldap_sem_tls_e_jwt_sem_segredo(self):
        with patch.dict(
            os.environ,
            {
                "LDAP_URL": "ldap://openldap:389",
                "LDAP_USE_STARTTLS": "false",
                "JWT_SECRET_KEY": SEGREDO_TESTE,
            },
            clear=True,
        ):
            with self.assertRaises(ValueError):
                carregar_configuracoes_seguranca()

        with patch.dict(
            os.environ,
            {
                "LDAP_URL": "ldaps://openldap:636",
            },
            clear=True,
        ):
            with self.assertRaises(ValueError):
                carregar_configuracoes_seguranca()

        cfg_insegura = ConfiguracoesSeguranca(
            ldap_url="ldap://openldap:389",
            ldap_use_starttls=False,
            ldap_allow_insecure_test=False,
            jwt_secret_key=SEGREDO_TESTE,
        )
        with self.assertRaises(ValueError):
            AutenticadorLDAP(cfg_insegura)

    def test_rate_limit_bloqueia_tentativas_e_limpa_no_sucesso(self):
        limitador = LimitadorTaxaLogin(max_tentativas=2, janela_segundos=60)
        limitador.verificar_permitido("10.0.0.1", "estudante1")
        limitador.registrar_falha("10.0.0.1", "estudante1")
        limitador.verificar_permitido("10.0.0.1", "estudante1")
        limitador.registrar_falha("10.0.0.1", "estudante1")
        with self.assertRaises(LimiteTentativasExcedidoError):
            limitador.verificar_permitido("10.0.0.1", "estudante1")

        limitador.registrar_sucesso("10.0.0.1", "estudante1")
        limitador.verificar_permitido("10.0.0.1", "estudante1")

    def test_rate_limit_expira_remove_entradas_e_limita_memoria_com_muitas_identidades(self):
        relogio_atual = [100.0]
        limitador = LimitadorTaxaLogin(
            max_tentativas=2,
            janela_segundos=30,
            max_entradas=10,
            relogio=lambda: relogio_atual[0],
        )

        # Limite por IP com usuários distintos (max_por_ip = 2 * 3 = 6)
        for i in range(6):
            limitador.registrar_falha("10.1.1.1", f"user{i}")
        with self.assertRaises(LimiteTentativasExcedidoError):
            limitador.verificar_permitido("10.1.1.1", "user_novo")

        # Avança relógio além da janela -> entradas expiram e são removidas
        relogio_atual[0] = 135.0
        limitador.verificar_permitido("10.1.1.1", "user0")
        limitador.verificar_permitido("10.1.1.1", "user_novo")

        # Muitas identidades/IPs distintos nunca ultrapassam max_entradas (sem vazamento)
        for idx in range(50):
            limitador.registrar_falha(f"192.168.1.{idx}", f"atacante_{idx}")
        qtd_usr, qtd_ip = limitador.total_chaves_ativas()
        self.assertLessEqual(qtd_usr, 10)
        self.assertLessEqual(qtd_ip, 10)

    def test_variaveis_ambiente_alteram_ttl_jwt_rate_limit_e_batem_com_env_example(self):
        env_base = {
            "LDAP_URL": "ldaps://localhost:636",
            "LDAP_BIND_PASSWORD": "senha-servico-teste-valida",
            "JWT_SECRET_KEY": SEGREDO_TESTE,
            "JWT_ACCESS_TOKEN_EXPIRE_SECONDS": "180",
            "AUTH_LOGIN_MAX_ATTEMPTS": "2",
            "AUTH_LOGIN_WINDOW_SECONDS": "45",
            "AUTH_TRUSTED_PROXIES": "10.0.0.10, 10.0.0.11",
        }
        with patch.dict(os.environ, env_base, clear=True):
            cfg = carregar_configuracoes_seguranca()
            self.assertEqual(cfg.jwt_expire_seconds, 180)
            self.assertEqual(cfg.login_max_attempts, 2)
            self.assertEqual(cfg.login_window_seconds, 45)
            self.assertEqual(cfg.trusted_proxies, ("10.0.0.10", "10.0.0.11"))

            gerenciador = GerenciadorJWT(
                secret_key=cfg.jwt_secret_key,
                issuer=cfg.jwt_issuer,
                expire_seconds=cfg.jwt_expire_seconds,
            )
            token, expira = gerenciador.emitir_token(
                UsuarioAutenticado(username="estudante1", perfis=("estudante",))
            )
            self.assertEqual(expira, 180)
            payload = jwt.decode(
                token, SEGREDO_TESTE, algorithms=["HS256"], issuer=cfg.jwt_issuer
            )
            self.assertEqual(payload["exp"] - payload["iat"], 180)

        # Valores inválidos e ausentes obrigatórios são rejeitados
        casos_invalidos = [
            {**env_base, "JWT_ACCESS_TOKEN_EXPIRE_SECONDS": "10"},
            {**env_base, "JWT_ACCESS_TOKEN_EXPIRE_SECONDS": "abc"},
            {**env_base, "AUTH_LOGIN_MAX_ATTEMPTS": "0"},
            {**env_base, "AUTH_LOGIN_WINDOW_SECONDS": "0"},
            {**env_base, "LDAP_BIND_PASSWORD": ""},
            {k: v for k, v in env_base.items() if k != "JWT_SECRET_KEY"},
        ]
        for env_invalido in casos_invalidos:
            with self.subTest(env_invalido=sorted(env_invalido.keys())):
                with patch.dict(os.environ, env_invalido, clear=True):
                    with self.assertRaises(ValueError):
                        carregar_configuracoes_seguranca()

        # .env.example documenta exatamente os nomes corretos e nenhum nome divergente
        env_example = (RAIZ / ".env.example").read_text(encoding="utf-8")
        chaves_doc = {
            linha.split("=", 1)[0].strip()
            for linha in env_example.splitlines()
            if linha.strip() and not linha.strip().startswith("#") and "=" in linha
        }
        for obrigatoria in (
            "JWT_SECRET_KEY",
            "JWT_ISSUER",
            "JWT_ACCESS_TOKEN_EXPIRE_SECONDS",
            "AUTH_LOGIN_MAX_ATTEMPTS",
            "AUTH_LOGIN_WINDOW_SECONDS",
            "AUTH_TRUSTED_PROXIES",
            "LDAP_BIND_PASSWORD",
        ):
            self.assertIn(obrigatoria, chaves_doc)
        for obsoleta in ("JWT_EXPIRE_SECONDS", "LOGIN_MAX_ATTEMPTS", "LOGIN_WINDOW_SECONDS"):
            self.assertNotIn(obsoleta, chaves_doc)

    def test_startup_fail_fast_rejeita_config_invalida_e_aceita_config_valida(self):
        with patch.dict(os.environ, {}, clear=True):
            app_sem_config = criar_app(cliente_es=_mock_elasticsearch())
            with self.assertRaises(ValueError) as ctx_err:
                with TestClient(app_sem_config):
                    pass
            self.assertNotIn(SEGREDO_TESTE, str(ctx_err.exception))

        env_valido = {
            "LDAP_URL": "ldaps://localhost:636",
            "LDAP_BIND_PASSWORD": "senha-servico-startup-valida",
            "JWT_SECRET_KEY": SEGREDO_TESTE,
            "JWT_ACCESS_TOKEN_EXPIRE_SECONDS": "120",
            "AUTH_LOGIN_MAX_ATTEMPTS": "4",
            "AUTH_LOGIN_WINDOW_SECONDS": "30",
        }
        with patch.dict(os.environ, env_valido, clear=True):
            app_valida = criar_app(cliente_es=_mock_elasticsearch())
            with TestClient(app_valida) as client:
                self.assertEqual(client.get("/health").status_code, 200)
                self.assertEqual(app_valida.state.jwt_manager.expire_seconds, 120)

    def test_sanitizacao_log_ldap_remove_quebras_de_linha(self):
        sanitizado = _sanitizar_para_log("estudante1\r\nFAKE_LOG=true\t\x00")
        self.assertNotIn("\n", sanitizado)
        self.assertNotIn("\r", sanitizado)
        self.assertNotIn("\x00", sanitizado)


class TestAuthRBACAPI(unittest.TestCase):
    def setUp(self):
        self.cliente_es = _mock_elasticsearch()
        self.ldap_fake = _FakeLDAPAuthenticator()
        self.security_config = ConfiguracoesSeguranca(
            jwt_secret_key=SEGREDO_TESTE,
            jwt_issuer="enade-api-test",
            jwt_expire_seconds=300,
            login_max_attempts=3,
            login_window_seconds=60,
        )
        self.jwt_manager = GerenciadorJWT(
            secret_key=self.security_config.jwt_secret_key,
            issuer=self.security_config.jwt_issuer,
            expire_seconds=self.security_config.jwt_expire_seconds,
        )
        self.rate_limiter = LimitadorTaxaLogin(max_tentativas=3, janela_segundos=60)
        self.app = criar_app(
            cliente_es=self.cliente_es,
            security_config=self.security_config,
            ldap_authenticator=self.ldap_fake,
            jwt_manager=self.jwt_manager,
            login_rate_limiter=self.rate_limiter,
        )
        self.client = TestClient(self.app, raise_server_exceptions=False)

    def _fazer_login(self, username: str, password: str) -> str:
        resp = self.client.post(
            "/api/auth/login",
            json={"username": username, "password": password},
        )
        self.assertEqual(resp.status_code, 200, resp.text)
        return resp.json()["access_token"]

    def test_health_permanece_publico_sem_token(self):
        resp = self.client.get("/health")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), {"status": "ok", "service": "enade-api"})

    def test_rotas_protegidas_retornam_401_sem_token_ou_com_token_invalido(self):
        rotas = [
            ("/api/auth/me", {}),
            ("/api/questoes", {"termo": "banco"}),
            (f"/api/questoes/{QUESTAO_OBJETIVA['id']}", {}),
            (
                f"/api/questoes/{QUESTAO_OBJETIVA['id']}/imagens/exemplo.png",
                {},
            ),
            ("/api/estatisticas", {}),
        ]
        for rota, params in rotas:
            with self.subTest(rota=rota, caso="sem_token"):
                resp = self.client.get(rota, params=params)
                self.assertEqual(resp.status_code, 401)
                self.assertEqual(resp.headers.get("www-authenticate"), "Bearer")

            with self.subTest(rota=rota, caso="token_malformado"):
                resp = self.client.get(
                    rota,
                    params=params,
                    headers={"Authorization": "Bearer token.invalido.aqui"},
                )
                self.assertEqual(resp.status_code, 401)

    def test_login_valido_estudante_e_rbac_matriz_completa(self):
        resp_login = self.client.post(
            "/api/auth/login",
            json={"username": "estudante1", "password": "senha-est-123"},
        )
        self.assertEqual(resp_login.status_code, 200)
        dados = resp_login.json()
        self.assertEqual(dados["token_type"], "bearer")
        self.assertEqual(dados["username"], "estudante1")
        self.assertEqual(dados["perfis"], ["estudante"])
        self.assertEqual(dados["expires_in"], 300)

        headers = {"Authorization": f"Bearer {dados['access_token']}"}

        # /api/auth/me
        resp_me = self.client.get("/api/auth/me", headers=headers)
        self.assertEqual(resp_me.status_code, 200)
        self.assertEqual(
            resp_me.json(), {"username": "estudante1", "perfis": ["estudante"]}
        )

        # Estudante PODE buscar questões
        resp_busca = self.client.get(
            "/api/questoes", params={"termo": "banco"}, headers=headers
        )
        self.assertEqual(resp_busca.status_code, 200)
        self.assertEqual(resp_busca.json()["total"], 1)

        # Estudante PODE consultar questão por ID
        resp_id = self.client.get(
            f"/api/questoes/{QUESTAO_OBJETIVA['id']}", headers=headers
        )
        self.assertEqual(resp_id.status_code, 200)
        self.assertEqual(resp_id.json()["id"], QUESTAO_OBJETIVA["id"])

        # Estudante NÃO PODE acessar estatísticas (HTTP 403)
        resp_est = self.client.get("/api/estatisticas", headers=headers)
        self.assertEqual(resp_est.status_code, 403)

        # Tentativa de escalação de privilégio via header/query do cliente é ignorada
        resp_escalacao = self.client.get(
            "/api/estatisticas",
            params={"role": "professor", "perfil": "professor"},
            headers={
                **headers,
                "X-Role": "professor",
                "X-User-Roles": "professor",
            },
        )
        self.assertEqual(resp_escalacao.status_code, 403)

    def test_login_valido_professor_acessa_todos_endpoints_incluindo_estatisticas(self):
        token = self._fazer_login("professor1", "senha-prof-456")
        headers = {"Authorization": f"Bearer {token}"}

        resp_me = self.client.get("/api/auth/me", headers=headers)
        self.assertEqual(resp_me.status_code, 200)
        self.assertEqual(
            resp_me.json(), {"username": "professor1", "perfis": ["professor"]}
        )

        resp_busca = self.client.get(
            "/api/questoes", params={"termo": "banco"}, headers=headers
        )
        self.assertEqual(resp_busca.status_code, 200)

        resp_id = self.client.get(
            f"/api/questoes/{QUESTAO_OBJETIVA['id']}", headers=headers
        )
        self.assertEqual(resp_id.status_code, 200)

        resp_est = self.client.get("/api/estatisticas", headers=headers)
        self.assertEqual(resp_est.status_code, 200)
        self.assertEqual(resp_est.json()["total_questoes"], 1)

    def test_login_falhas_credenciais_sem_grupo_indisponivel_e_rate_limit(self):
        # Senha errada -> 401
        r1 = self.client.post(
            "/api/auth/login",
            json={"username": "estudante1", "password": "senha-errada-nao-logar"},
        )
        self.assertEqual(r1.status_code, 401)

        # Usuário inexistente -> 401 (mesma resposta sem enumeração)
        r2 = self.client.post(
            "/api/auth/login",
            json={"username": "nao_existe", "password": "qualquer-senha"},
        )
        self.assertEqual(r2.status_code, 401)
        self.assertEqual(r1.json()["detail"], r2.json()["detail"])

        # Usuário autenticado sem grupo autorizado -> 403
        r3 = self.client.post(
            "/api/auth/login",
            json={"username": "semgrupo", "password": "senha-sem-789"},
        )
        self.assertEqual(r3.status_code, 403)

        # LDAP indisponível -> 503
        self.ldap_fake.indisponivel = True
        r4 = self.client.post(
            "/api/auth/login",
            json={"username": "professor1", "password": "senha-prof-456"},
        )
        self.assertEqual(r4.status_code, 503)
        self.ldap_fake.indisponivel = False

        # Rate limit após 3 falhas consecutivas do mesmo usuário -> 429
        for _ in range(2):
            resp_f = self.client.post(
                "/api/auth/login",
                json={"username": "estudante1", "password": "errada"},
            )
            self.assertEqual(resp_f.status_code, 401)
        resp_bloqueado = self.client.post(
            "/api/auth/login",
            json={"username": "estudante1", "password": "senha-est-123"},
        )
        self.assertEqual(resp_bloqueado.status_code, 429)

    def test_logs_nunca_expõem_senha_ou_segredo_jwt(self):
        senha_secreta = "SenhaUltraSecretaNaoPodeAparecerEmLog!999"
        with self.assertLogs("api.auth", level=logging.DEBUG) as logs:
            self.client.post(
                "/api/auth/login",
                json={"username": "estudante1", "password": senha_secreta},
            )
            self.client.post(
                "/api/auth/login",
                json={"username": "estudante1", "password": senha_secreta},
            )
            self.client.post(
                "/api/auth/login",
                json={"username": "estudante1", "password": senha_secreta},
            )
            self.client.post(
                "/api/auth/login",
                json={"username": "estudante1", "password": senha_secreta},
            )

        texto_logs = "\n".join(logs.output)
        self.assertNotIn(senha_secreta, texto_logs)
        self.assertNotIn(SEGREDO_TESTE, texto_logs)

    def test_xff_ignorado_sem_proxy_confiavel_e_respeitado_com_proxy_confiavel(self):
        # Sem proxy confiável configurado, X-Forwarded-For forjado não burla o rate limit
        for idx in range(3):
            resp = self.client.post(
                "/api/auth/login",
                json={"username": "estudante1", "password": "errada"},
                headers={"X-Forwarded-For": f"203.0.113.{idx + 1}"},
            )
            self.assertEqual(resp.status_code, 401)
        resp_bloqueado = self.client.post(
            "/api/auth/login",
            json={"username": "estudante1", "password": "errada"},
            headers={"X-Forwarded-For": "203.0.113.99"},
        )
        self.assertEqual(resp_bloqueado.status_code, 429)

        # Com 'testclient' configurado como proxy confiável, IPs reais distintos são isolados
        cfg_proxy = ConfiguracoesSeguranca(
            jwt_secret_key=SEGREDO_TESTE,
            jwt_issuer="enade-api-test",
            jwt_expire_seconds=300,
            login_max_attempts=2,
            login_window_seconds=60,
            trusted_proxies=("testclient",),
        )
        app_proxy = criar_app(
            cliente_es=self.cliente_es,
            security_config=cfg_proxy,
            ldap_authenticator=self.ldap_fake,
            jwt_manager=self.jwt_manager,
            login_rate_limiter=LimitadorTaxaLogin(max_tentativas=2, janela_segundos=60),
        )
        client_proxy = TestClient(app_proxy, raise_server_exceptions=False)
        for _ in range(2):
            self.assertEqual(
                client_proxy.post(
                    "/api/auth/login",
                    json={"username": "estudante1", "password": "errada"},
                    headers={"X-Forwarded-For": "198.51.100.10"},
                ).status_code,
                401,
            )
        # Mesmo IP real é bloqueado (429), mas outro IP real atrás do proxy continua permitido (401)
        self.assertEqual(
            client_proxy.post(
                "/api/auth/login",
                json={"username": "estudante1", "password": "errada"},
                headers={"X-Forwarded-For": "198.51.100.10"},
            ).status_code,
            429,
        )
        self.assertEqual(
            client_proxy.post(
                "/api/auth/login",
                json={"username": "estudante1", "password": "errada"},
                headers={"X-Forwarded-For": "198.51.100.20"},
            ).status_code,
            401,
        )

    def test_openapi_documenta_bearer_auth_e_rotas_autenticacao(self):
        spec = self.client.get("/openapi.json").json()
        schemes = spec["components"]["securitySchemes"]
        self.assertIn("BearerAuth", schemes)
        self.assertEqual(schemes["BearerAuth"]["type"], "http")
        self.assertEqual(schemes["BearerAuth"]["scheme"], "bearer")

        self.assertIn("/api/auth/login", spec["paths"])
        self.assertIn("/api/auth/me", spec["paths"])
        self.assertNotIn("security", spec["paths"]["/health"]["get"])
        self.assertNotIn("security", spec["paths"]["/api/auth/login"]["post"])

        for rota in ("/api/auth/me", "/api/questoes", "/api/questoes/{questao_id}", "/api/estatisticas"):
            op = spec["paths"][rota]["get"]
            self.assertIn({"BearerAuth": []}, op.get("security", []))
            self.assertIn("401", op["responses"])


if __name__ == "__main__":
    unittest.main()
