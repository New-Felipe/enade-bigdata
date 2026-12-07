"""Testes automatizados da API REST ENADE Big Data (Issue #50)."""

import copy
import json
import os
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from elastic_transport import (
    ApiResponseMeta,
    ConnectionError as ESConnectionError,
    ObjectApiResponse,
)
from elasticsearch.exceptions import ApiError, NotFoundError
from api.routes import _nome_imagem_valido
from api.schemas import EXEMPLO_QUESTAO_COM_IMAGENS
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from api.auth.config import ConfiguracoesSeguranca
from api.auth.models import UsuarioAutenticado
from api.auth.tokens import GerenciadorJWT
from api.config import (
    DEFAULT_ELASTICSEARCH_MAX_RETRIES,
    DEFAULT_ELASTICSEARCH_REQUEST_TIMEOUT,
    DEFAULT_ELASTICSEARCH_RETRY_ON_TIMEOUT,
    DEFAULT_ELASTICSEARCH_URL,
    carregar_configuracoes,
    sanitizar_url,
)
from api.main import criar_app
from api.schemas import AlternativaSchema, QuestaoSchema
from consumer.indexacao import INDICE_QUESTOES
from scripts.validar_modelo import validar_documento

RAIZ = Path(__file__).resolve().parents[1]
CAMINHO_SCHEMA = RAIZ / "docs" / "schemas" / "questao.schema.json"
CAMINHO_OBJETIVA = RAIZ / "docs" / "exemplos" / "questao-objetiva.json"
CAMINHO_DISCURSIVA = RAIZ / "docs" / "exemplos" / "questao-discursiva.json"


def _carregar_json(caminho: Path) -> dict:
    return json.loads(caminho.read_text(encoding="utf-8"))


def _criar_not_found_error(body: dict | None = None) -> NotFoundError:
    meta = Mock()
    meta.status = 404
    meta.headers = {}
    meta.duration = 0.01
    meta.http_version = "1.1"
    meta.node = Mock()
    payload = body if body is not None else {"found": False}
    return NotFoundError("not_found", meta=meta, body=payload)


def _criar_api_error_500() -> ApiError:
    meta = Mock()
    meta.status = 500
    meta.headers = {}
    meta.duration = 0.01
    meta.http_version = "1.1"
    meta.node = Mock()
    return ApiError(
        "internal_server_error",
        meta=meta,
        body={"error": {"type": "exception", "reason": "detalhe interno secreto"}},
    )


class TestAPIEnade(unittest.TestCase):
    def setUp(self):
        self.questao_objetiva = _carregar_json(CAMINHO_OBJETIVA)
        self.questao_discursiva = _carregar_json(CAMINHO_DISCURSIVA)
        self.cliente_es = Mock()
        self.security_config = ConfiguracoesSeguranca(
            jwt_secret_key="chave-teste-enade-issue51-com-mais-de-32-bytes",
            jwt_issuer="enade-api-test",
            jwt_expire_seconds=600,
        )
        self.jwt_manager = GerenciadorJWT(
            secret_key=self.security_config.jwt_secret_key,
            issuer=self.security_config.jwt_issuer,
            expire_seconds=self.security_config.jwt_expire_seconds,
        )
        token_professor, _ = self.jwt_manager.emitir_token(
            UsuarioAutenticado(
                username="professor_teste",
                perfis=("professor",),
            )
        )
        self.app = criar_app(
            cliente_es=self.cliente_es,
            security_config=self.security_config,
            jwt_manager=self.jwt_manager,
        )
        self.client = TestClient(
            self.app,
            raise_server_exceptions=False,
            headers={"Authorization": f"Bearer {token_professor}"},
        )


    def test_imagem_questao_inexistente_retorna_404(self):
        """Não permite acessar imagens de questões inexistentes."""
        self.cliente_es.get.side_effect = _criar_not_found_error()

        resposta = self.client.get(
            "/api/questoes/questao-inexistente/imagens/exemplo.png"
        )

        self.assertEqual(resposta.status_code, 404)
        self.cliente_es.get.assert_called_once()


    def test_imagem_autorizada_retorna_200(self):
        """Entrega uma imagem vinculada a uma questão existente."""
        from api.schemas import EXEMPLO_QUESTAO_COM_IMAGENS

        questao = {
            **EXEMPLO_QUESTAO_COM_IMAGENS,
            "id": "enade-formacao-geral-2017-fg-obj-q01",
            "ano": 2017,
            "imagens_enunciado": ["imagens/questao_01_graficos.png"],
        }

        self.cliente_es.get.return_value = {
            "_id": questao["id"],
            "found": True,
            "_source": questao,
        }

        resposta = self.client.get(
            "/api/questoes/enade-formacao-geral-2017-fg-obj-q01"
            "/imagens/questao_01_graficos.png"
        )

        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.headers["content-type"], "image/png")
        self.assertTrue(resposta.content)
        self.cliente_es.get.assert_called_once()


    def test_imagem_nao_associada_questao_retorna_404(self):
        """Impede acesso a imagens não associadas à questão."""
        self.cliente_es.get.return_value = {
            "_id": "enade-sistemas-de-informacao-2021-ce-obj-q33",
            "found": True,
            "_source": EXEMPLO_QUESTAO_COM_IMAGENS,
        }

        resposta = self.client.get(
            "/api/questoes/"
            "enade-sistemas-de-informacao-2021-ce-obj-q33"
            "/imagens/arquivo-nao-autorizado.png"
        )

        self.assertEqual(resposta.status_code, 404)
        self.cliente_es.get.assert_called_once()


    def test_validacao_nome_imagem(self):
        """Aceita imagens válidas e rejeita caminhos não autorizados."""
        nomes_validos = [
            "questao_01_graficos.png",
            "questao_33_A.jpg",
            "diagrama.jpeg",
            "imagem.webp",
        ]

        nomes_invalidos = [
            "",
            ".",
            "..",
            "../segredo.png",
            "..\\segredo.png",
            "pasta/imagem.png",
            "pasta\\imagem.png",
            "arquivo.pdf",
            "arquivo.txt",
        ]

        for nome in nomes_validos:
            with self.subTest(nome=nome):
                self.assertTrue(_nome_imagem_valido(nome))

        for nome in nomes_invalidos:
            with self.subTest(nome=nome):
                self.assertFalse(_nome_imagem_valido(nome))

    # ------------------------------------------------------------------
    # Health
    # ------------------------------------------------------------------

    def test_health_retorna_200_sem_depender_do_elasticsearch(self):
        self.cliente_es.search.side_effect = ESConnectionError("es offline")
        self.cliente_es.get.side_effect = ESConnectionError("es offline")

        resposta = self.client.get("/health")

        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(
            resposta.json(),
            {"status": "ok", "service": "enade-api"},
        )
        self.cliente_es.search.assert_not_called()
        self.cliente_es.get.assert_not_called()

    # ------------------------------------------------------------------
    # Busca de questões (GET /api/questoes)
    # ------------------------------------------------------------------

    def test_buscar_questoes_valida_preserva_campos_e_nao_expoe_metadados_es(self):
        self.cliente_es.search.return_value = {
            "took": 4,
            "timed_out": False,
            "_shards": {"total": 1, "successful": 1, "skipped": 0, "failed": 0},
            "hits": {
                "total": {"value": 1, "relation": "eq"},
                "max_score": 0.92,
                "hits": [
                    {
                        "_index": INDICE_QUESTOES,
                        "_id": self.questao_objetiva["id"],
                        "_score": 0.92,
                        "_source": copy.deepcopy(self.questao_objetiva),
                        "highlight": {
                            "enunciado": [
                                "Considerando os conceitos de <em>banco</em> de dados."
                            ]
                        },
                    }
                ],
            },
        }

        resposta = self.client.get("/api/questoes", params={"termo": "bancos"})

        self.assertEqual(resposta.status_code, 200)
        dados = resposta.json()

        self.assertEqual(dados["total"], 1)
        self.assertEqual(dados["quantidade"], 1)
        self.assertEqual(dados["limite"], 10)
        self.assertEqual(dados["termo"], "bancos")
        self.assertEqual(
            dados["filtros"],
            {"ano": None,
             "curso": None,
             "tipo_questao": None,
             "area": None,
             "tipo_conteudo": None},
        )
        self.assertNotIn("_shards", dados)
        self.assertNotIn("timed_out", dados)

        item = dados["resultados"][0]
        self.assertAlmostEqual(item["score"], 0.92)
        self.assertEqual(
            item["highlight"],
            {"enunciado": ["Considerando os conceitos de <em>banco</em> de dados."]},
        )
        self.assertNotIn("_index", item)
        self.assertNotIn("_source", item)

        questao = item["questao"]
        self.assertEqual(questao["id"], self.questao_objetiva["id"])
        self.assertEqual(len(questao["alternativas"]), 5)
        self.assertEqual(questao["gabarito"], "B")
        self.assertEqual(questao["origem"], self.questao_objetiva["origem"])

        self.cliente_es.search.assert_called_once_with(
            index=INDICE_QUESTOES,
            query={"match": {"enunciado": "bancos"}},
            highlight={"fields": {"enunciado": {}}},
            size=10,
            from_=0,
        )

    def test_buscar_questoes_sem_resultados(self):
        self.cliente_es.search.return_value = {
            "hits": {"total": {"value": 0, "relation": "eq"}, "hits": []}
        }

        resposta = self.client.get("/api/questoes", params={"termo": "inexistente"})

        self.assertEqual(resposta.status_code, 200)
        dados = resposta.json()
        self.assertEqual(dados["total"], 0)
        self.assertEqual(dados["quantidade"], 0)
        self.assertEqual(dados["resultados"], [])

    def test_buscar_questoes_filtro_ano(self):
        self.cliente_es.search.return_value = {
            "hits": {"total": {"value": 0}, "hits": []}
        }

        resposta = self.client.get(
            "/api/questoes",
            params={"termo": "modelagem", "ano": 2023},
        )

        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.json()["filtros"]["ano"], 2023)
        self.cliente_es.search.assert_called_once_with(
            index=INDICE_QUESTOES,
            query={
                "bool": {
                    "must": [{"match": {"enunciado": "modelagem"}}],
                    "filter": [{"term": {"ano": 2023}}],
                }
            },
            highlight={"fields": {"enunciado": {}}},
            size=10,
            from_=0,
        )

    def test_buscar_questoes_filtro_curso(self):
        self.cliente_es.search.return_value = {
            "hits": {"total": {"value": 0}, "hits": []}
        }

        resposta = self.client.get(
            "/api/questoes",
            params={"termo": "modelagem", "curso": "Sistemas de Informação"},
        )

        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(
            resposta.json()["filtros"]["curso"], "Sistemas de Informação"
        )
        self.cliente_es.search.assert_called_once_with(
            index=INDICE_QUESTOES,
            query={
                "bool": {
                    "must": [{"match": {"enunciado": "modelagem"}}],
                    "filter": [{"term": {"curso": "Sistemas de Informação"}}],
                }
            },
            highlight={"fields": {"enunciado": {}}},
            size=10,
            from_=0,
        )

    def test_buscar_questoes_filtro_tipo(self):
        self.cliente_es.search.return_value = {
            "hits": {"total": {"value": 0}, "hits": []}
        }

        resposta = self.client.get(
            "/api/questoes",
            params={"termo": "modelagem", "tipo_questao": "discursiva"},
        )

        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(
            resposta.json()["filtros"]["tipo_questao"], "discursiva"
        )
        self.cliente_es.search.assert_called_once_with(
            index=INDICE_QUESTOES,
            query={
                "bool": {
                    "must": [{"match": {"enunciado": "modelagem"}}],
                    "filter": [{"term": {"tipo_questao": "discursiva"}}],
                }
            },
            highlight={"fields": {"enunciado": {}}},
            size=10,
            from_=0,
        )

    def test_buscar_questoes_filtros_combinados_e_limites_extremos(self):
        self.cliente_es.search.return_value = {
            "hits": {"total": {"value": 0}, "hits": []}
        }

        for limite_testado in (1, 50):
            self.cliente_es.search.reset_mock()
            resposta = self.client.get(
                "/api/questoes",
                params={
                    "termo": "  banco de dados  ",
                    "ano": 2023,
                    "curso": "Sistemas de Informação",
                    "tipo_questao": "objetiva",
                    "limite": limite_testado,
                },
            )

            self.assertEqual(resposta.status_code, 200)
            dados = resposta.json()
            self.assertEqual(dados["termo"], "banco de dados")
            self.assertEqual(dados["limite"], limite_testado)
            self.assertEqual(
                dados["filtros"],
                {
                    "ano": 2023,
                    "curso": "Sistemas de Informação",
                    "tipo_questao": "objetiva",
                    "area": None,
                    "tipo_conteudo": None,
                },
            )
            self.cliente_es.search.assert_called_once_with(
                index=INDICE_QUESTOES,
                query={
                    "bool": {
                        "must": [{"match": {"enunciado": "banco de dados"}}],
                        "filter": [
                            {"term": {"ano": 2023}},
                            {"term": {"curso": "Sistemas de Informação"}},
                            {"term": {"tipo_questao": "objetiva"}},
                        ],
                    }
                },
                highlight={"fields": {"enunciado": {}}},
                size=limite_testado,
                from_=0,
            )

    def test_buscar_questoes_rejeita_entradas_invalidas_com_422(self):
        casos_invalidos = [
            ("termo ausente", {}),
            ("termo vazio", {"termo": ""}),
            ("termo somente espacos", {"termo": "   \t\n  "}),
            ("curso somente espacos", {"termo": "dados", "curso": "   "}),
            ("tipo invalido", {"termo": "dados", "tipo_questao": "mista"}),
            ("ano abaixo do minimo", {"termo": "dados", "ano": 2003}),
            ("ano nao inteiro", {"termo": "dados", "ano": "dois-mil"}),
            ("limite zero", {"termo": "dados", "limite": 0}),
            ("limite negativo", {"termo": "dados", "limite": -5}),
            ("limite acima do maximo", {"termo": "dados", "limite": 51}),
        ]

        for nome, params in casos_invalidos:
            with self.subTest(caso=nome):
                resposta = self.client.get("/api/questoes", params=params)
                self.assertEqual(resposta.status_code, 422)

        self.cliente_es.search.assert_not_called()


    def test_buscar_questoes_segunda_pagina(self):
        """Verifica o deslocamento enviado para a segunda página."""
        self.cliente_es.search.return_value = {
            "hits": {
                "total": {"value": 25},
                "hits": [],
            }
        }

        resposta = self.client.get(
            "/api/questoes",
            params={
                "termo": "banco",
                "pagina": 2,
                "limite": 10,
            },
        )

        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.json()["total"], 25)
        self.assertEqual(resposta.json()["limite"], 10)
        self.assertEqual(resposta.json()["pagina"], 2)
        self.cliente_es.search.assert_called_once()
        self.assertEqual(
            self.cliente_es.search.call_args.kwargs["from_"],
            10,
        )


    # ------------------------------------------------------------------
    # Questão individual (GET /api/questoes/{questao_id})
    # ------------------------------------------------------------------

    def test_obter_questao_objetiva_por_id(self):
        self.cliente_es.get.return_value = {
            "_index": INDICE_QUESTOES,
            "_id": self.questao_objetiva["id"],
            "_version": 1,
            "found": True,
            "_source": copy.deepcopy(self.questao_objetiva),
        }

        resposta = self.client.get(
            f"/api/questoes/{self.questao_objetiva['id']}"
        )

        self.assertEqual(resposta.status_code, 200)
        dados = resposta.json()
        self.assertEqual(dados["id"], self.questao_objetiva["id"])
        self.assertEqual(dados["tipo_questao"], "objetiva")
        self.assertEqual(len(dados["alternativas"]), 5)
        self.assertEqual(dados["gabarito"], "B")
        self.assertEqual(dados["texto_base"], self.questao_objetiva["texto_base"])
        self.assertNotIn("_index", dados)
        self.assertNotIn("_source", dados)

        self.cliente_es.get.assert_called_once_with(
            index=INDICE_QUESTOES,
            id=self.questao_objetiva["id"],
        )

    def test_obter_questao_discursiva_por_id(self):
        self.cliente_es.get.return_value = {
            "_index": INDICE_QUESTOES,
            "_id": self.questao_discursiva["id"],
            "found": True,
            "_source": copy.deepcopy(self.questao_discursiva),
        }

        resposta = self.client.get(
            f"/api/questoes/{self.questao_discursiva['id']}"
        )

        self.assertEqual(resposta.status_code, 200)
        dados = resposta.json()
        self.assertEqual(dados["id"], self.questao_discursiva["id"])
        self.assertEqual(dados["tipo_questao"], "discursiva")
        self.assertEqual(dados["alternativas"], [])
        self.assertIn("gabarito", dados)
        self.assertIsNone(dados["gabarito"])
        self.assertNotIn("texto_base", dados)

        validador = Draft202012Validator(_carregar_json(CAMINHO_SCHEMA))
        self.assertEqual(validar_documento(validador, dados), [])

    def test_serializacao_texto_base_respeita_schema_canonico_em_busca_e_por_id(self):
        validador = Draft202012Validator(_carregar_json(CAMINHO_SCHEMA))

        objetiva_sem_texto_base = {
            k: v
            for k, v in copy.deepcopy(self.questao_objetiva).items()
            if k != "texto_base"
        }
        objetiva_anulada_sem_texto_base = copy.deepcopy(objetiva_sem_texto_base)
        objetiva_anulada_sem_texto_base["anulada"] = True
        objetiva_anulada_sem_texto_base["gabarito"] = None

        # 1. Questão objetiva sem texto_base via GET /api/questoes/{id}
        self.cliente_es.get.return_value = {
            "_id": objetiva_sem_texto_base["id"],
            "found": True,
            "_source": objetiva_sem_texto_base,
        }
        resp_obj_sem_tb = self.client.get(
            f"/api/questoes/{objetiva_sem_texto_base['id']}"
        )
        self.assertEqual(resp_obj_sem_tb.status_code, 200)
        payload_obj_sem_tb = resp_obj_sem_tb.json()
        self.assertNotIn("texto_base", payload_obj_sem_tb)
        self.assertEqual(payload_obj_sem_tb["gabarito"], "B")
        self.assertEqual(validar_documento(validador, payload_obj_sem_tb), [])

        # 2. Questão objetiva anulada sem texto_base (preserva gabarito: null)
        self.cliente_es.get.return_value = {
            "_id": objetiva_anulada_sem_texto_base["id"],
            "found": True,
            "_source": objetiva_anulada_sem_texto_base,
        }
        resp_anulada = self.client.get(
            f"/api/questoes/{objetiva_anulada_sem_texto_base['id']}"
        )
        self.assertEqual(resp_anulada.status_code, 200)
        payload_anulada = resp_anulada.json()
        self.assertNotIn("texto_base", payload_anulada)
        self.assertIn("gabarito", payload_anulada)
        self.assertIsNone(payload_anulada["gabarito"])
        self.assertTrue(payload_anulada["anulada"])
        self.assertEqual(validar_documento(validador, payload_anulada), [])

        # 3. Busca retornando mista (com texto_base, objetiva sem texto_base e discursiva)
        self.cliente_es.search.return_value = {
            "hits": {
                "total": {"value": 3, "relation": "eq"},
                "hits": [
                    {
                        "_id": self.questao_objetiva["id"],
                        "_score": 1.0,
                        "_source": copy.deepcopy(self.questao_objetiva),
                    },
                    {
                        "_id": objetiva_sem_texto_base["id"],
                        "_score": 0.9,
                        "_source": objetiva_sem_texto_base,
                    },
                    {
                        "_id": self.questao_discursiva["id"],
                        "_score": 0.8,
                        "_source": copy.deepcopy(self.questao_discursiva),
                    },
                ],
            }
        }
        resp_busca = self.client.get("/api/questoes", params={"termo": "dados"})
        self.assertEqual(resp_busca.status_code, 200)
        resultados = resp_busca.json()["resultados"]
        self.assertEqual(len(resultados), 3)

        self.assertEqual(
            resultados[0]["questao"]["texto_base"],
            self.questao_objetiva["texto_base"],
        )
        self.assertNotIn("texto_base", resultados[1]["questao"])
        self.assertNotIn("texto_base", resultados[2]["questao"])
        self.assertIn("gabarito", resultados[2]["questao"])
        self.assertIsNone(resultados[2]["questao"]["gabarito"])

        for item in resultados:
            self.assertEqual(validar_documento(validador, item["questao"]), [])

    # ------------------------------------------------------------------
    # Imagens no enunciado e alternativas gráficas/mistas (PR #57 / #58)
    # ------------------------------------------------------------------

    def _criar_questao_33_2021_grafica(self) -> dict:
        return {
            "id": "enade-sistemas-de-informacao-2021-ce-obj-q33",
            "area": "Computação",
            "curso": "Sistemas de Informação",
            "ano": 2021,
            "numero_questao": 33,
            "tipo_conteudo": "CE",
            "tipo_questao": "objetiva",
            "enunciado": (
                "Considere a tabela hash construída a partir da sequência de "
                "operações insere(17, 9)."
            ),
            "alternativas": [
                {"letra": letra, "imagem": f"imagens/questao_33_{letra}.png"}
                for letra in "ABCDE"
            ],
            "gabarito": None,
            "anulada": True,
            "objetos_conhecimento": [],
            "competencias": [],
            "origem": {
                "arquivo": "enade_2021_sistemas_de_informacao_prova.pdf",
                "pagina": 36,
            },
        }

    def _criar_questao_com_imagens_e_alternativas_mistas(self) -> dict:
        return {
            "id": "enade-formacao-geral-2017-fg-obj-q04",
            "area": "Formação Geral",
            "curso": "Formação Geral",
            "ano": 2017,
            "numero_questao": 4,
            "tipo_conteudo": "FG",
            "tipo_questao": "objetiva",
            "enunciado": (
                "Analise a tirinha e o infográfico apresentados para responder."
            ),
            "imagens_enunciado": [
                "imagens/questao_04_tirinha.png",
                "imagens/questao_04_complemento.png",
            ],
            "alternativas": [
                {"letra": "A", "texto": "Alternativa textual."},
                {"letra": "B", "imagem": "imagens/questao_04_B.png"},
                {
                    "letra": "C",
                    "texto": "Observe a imagem.",
                    "imagem": "imagens/questao_04_C.png",
                },
                {"letra": "D", "texto": "Quarta alternativa textual."},
                {"letra": "E", "texto": "Quinta alternativa textual."},
            ],
            "gabarito": "B",
            "anulada": False,
            "objetos_conhecimento": [],
            "competencias": [],
            "origem": {
                "arquivo": "enade_2017_sistemas_de_informacao_prova.pdf",
                "pagina": 8,
            },
        }

    def test_alternativa_schema_aceita_texto_imagem_e_ambos_omitindo_ausentes(self):
        somente_texto = AlternativaSchema.model_validate(
            {"letra": "A", "texto": "Alternativa textual."}
        )
        self.assertEqual(
            somente_texto.model_dump(),
            {"letra": "A", "texto": "Alternativa textual."},
        )
        self.assertNotIn("imagem", somente_texto.model_dump())

        somente_imagem = AlternativaSchema.model_validate(
            {"letra": "B", "imagem": "imagens/questao_33_B.png"}
        )
        self.assertEqual(
            somente_imagem.model_dump(),
            {"letra": "B", "imagem": "imagens/questao_33_B.png"},
        )
        self.assertNotIn("texto", somente_imagem.model_dump())

        mista = AlternativaSchema.model_validate(
            {
                "letra": "C",
                "texto": "Observe a imagem.",
                "imagem": "imagens/questao_33_C.png",
            }
        )
        self.assertEqual(
            mista.model_dump(),
            {
                "letra": "C",
                "texto": "Observe a imagem.",
                "imagem": "imagens/questao_33_C.png",
            },
        )

    def test_schemas_rejeitam_alternativas_e_imagens_enunciado_invalidos(self):
        alternativas_invalidas = [
            ("sem texto e sem imagem", {"letra": "D"}),
            ("texto e imagem nulos", {"letra": "D", "texto": None, "imagem": None}),
            ("texto vazio", {"letra": "A", "texto": ""}),
            ("texto somente espacos", {"letra": "A", "texto": "   \t\n "}),
            ("imagem vazia", {"letra": "B", "imagem": ""}),
            ("imagem somente espacos", {"letra": "B", "imagem": "   "}),
            (
                "texto vazio com imagem valida",
                {"letra": "C", "texto": "", "imagem": "imagens/q33_C.png"},
            ),
            (
                "texto espacos com imagem valida",
                {"letra": "C", "texto": "   ", "imagem": "imagens/q33_C.png"},
            ),
            (
                "imagem vazia com texto valido",
                {"letra": "C", "texto": "Valido.", "imagem": ""},
            ),
            (
                "imagem espacos com texto valido",
                {"letra": "C", "texto": "Valido.", "imagem": "  \n "},
            ),
            ("texto tipo invalido int", {"letra": "A", "texto": 123}),
            ("imagem tipo invalido int", {"letra": "B", "imagem": 456}),
            ("texto tipo invalido lista", {"letra": "A", "texto": ["abc"]}),
            ("imagem tipo invalido bool", {"letra": "B", "imagem": True}),
        ]

        for nome, payload in alternativas_invalidas:
            with self.subTest(alternativa_invalida=nome):
                with self.assertRaises(ValidationError):
                    AlternativaSchema.model_validate(payload)

        base_questao = copy.deepcopy(self.questao_objetiva)
        imagens_invalidas = [
            ("lista vazia", []),
            ("item vazio", [""]),
            ("item somente espacos", ["   \t "]),
            (
                "duplicadas",
                ["imagens/questao_04.png", "imagens/questao_04.png"],
            ),
            ("tipo string em vez de lista", "imagens/questao_04.png"),
            ("tipo int na lista", [123]),
            ("tipo none na lista", [None]),
            ("tipo int", 42),
        ]

        for nome, valor in imagens_invalidas:
            with self.subTest(imagens_enunciado_invalido=nome):
                doc = copy.deepcopy(base_questao)
                doc["imagens_enunciado"] = valor
                with self.assertRaises(ValidationError):
                    QuestaoSchema.model_validate(doc)

    def test_obter_questao_por_id_preserva_imagens_enunciado_e_tres_formatos_alternativa(
        self,
    ):
        questao_mista = self._criar_questao_com_imagens_e_alternativas_mistas()
        self.cliente_es.get.return_value = {
            "_index": INDICE_QUESTOES,
            "_id": questao_mista["id"],
            "_version": 2,
            "found": True,
            "_source": copy.deepcopy(questao_mista),
        }

        resposta = self.client.get(f"/api/questoes/{questao_mista['id']}")

        self.assertEqual(resposta.status_code, 200)
        dados = resposta.json()
        self.assertEqual(
            dados["imagens_enunciado"],
            [
                "imagens/questao_04_tirinha.png",
                "imagens/questao_04_complemento.png",
            ],
        )
        self.assertNotIn("texto_base", dados)
        self.assertNotIn("_index", dados)
        self.assertNotIn("_source", dados)
        self.assertNotIn("_version", dados)

        alts = dados["alternativas"]
        self.assertEqual(alts[0], {"letra": "A", "texto": "Alternativa textual."})
        self.assertNotIn("imagem", alts[0])
        self.assertEqual(
            alts[1], {"letra": "B", "imagem": "imagens/questao_04_B.png"}
        )
        self.assertNotIn("texto", alts[1])
        self.assertEqual(
            alts[2],
            {
                "letra": "C",
                "texto": "Observe a imagem.",
                "imagem": "imagens/questao_04_C.png",
            },
        )

    def test_obter_questao_33_enade_2021_alternativas_graficas_e_anulada(self):
        questao_33 = self._criar_questao_33_2021_grafica()
        self.cliente_es.get.return_value = {
            "_index": INDICE_QUESTOES,
            "_id": questao_33["id"],
            "found": True,
            "_source": copy.deepcopy(questao_33),
        }

        resposta = self.client.get(f"/api/questoes/{questao_33['id']}")

        self.assertEqual(resposta.status_code, 200)
        dados = resposta.json()
        self.assertEqual(dados["id"], questao_33["id"])
        self.assertTrue(dados["anulada"])
        self.assertIn("gabarito", dados)
        self.assertIsNone(dados["gabarito"])
        self.assertNotIn("imagens_enunciado", dados)
        self.assertNotIn("texto_base", dados)
        self.assertNotIn("_index", dados)
        self.assertNotIn("_source", dados)

        self.assertEqual(len(dados["alternativas"]), 5)
        for letra, alternativa in zip("ABCDE", dados["alternativas"]):
            self.assertEqual(
                alternativa,
                {"letra": letra, "imagem": f"imagens/questao_33_{letra}.png"},
            )
            self.assertNotIn("texto", alternativa)

    def test_buscar_questoes_mistas_preserva_imagens_alternativas_score_e_highlight(
        self,
    ):
        questao_textual = copy.deepcopy(self.questao_objetiva)
        questao_com_imagens = self._criar_questao_com_imagens_e_alternativas_mistas()
        questao_33_grafica = self._criar_questao_33_2021_grafica()

        self.cliente_es.search.return_value = {
            "took": 5,
            "timed_out": False,
            "hits": {
                "total": {"value": 3, "relation": "eq"},
                "hits": [
                    {
                        "_index": INDICE_QUESTOES,
                        "_id": questao_textual["id"],
                        "_score": 1.5,
                        "_source": questao_textual,
                        "highlight": {
                            "enunciado": ["<em>banco</em> de dados."]
                        },
                    },
                    {
                        "_index": INDICE_QUESTOES,
                        "_id": questao_com_imagens["id"],
                        "_score": 1.2,
                        "_source": questao_com_imagens,
                        "highlight": {
                            "enunciado": ["Analise a <em>tirinha</em>."]
                        },
                    },
                    {
                        "_index": INDICE_QUESTOES,
                        "_id": questao_33_grafica["id"],
                        "_score": 0.9,
                        "_source": questao_33_grafica,
                        "highlight": {
                            "enunciado": ["Considere a <em>tabela</em> hash."]
                        },
                    },
                ],
            },
        }

        resposta = self.client.get("/api/questoes", params={"termo": "tabela"})

        self.assertEqual(resposta.status_code, 200)
        dados = resposta.json()
        self.assertEqual(dados["total"], 3)
        self.assertEqual(dados["quantidade"], 3)

        resultados = dados["resultados"]
        self.assertEqual(len(resultados), 3)

        # 1. Questão textual: omite imagens_enunciado e alternativa.imagem
        item_textual = resultados[0]
        self.assertAlmostEqual(item_textual["score"], 1.5)
        self.assertEqual(
            item_textual["highlight"],
            {"enunciado": ["<em>banco</em> de dados."]},
        )
        self.assertNotIn("imagens_enunciado", item_textual["questao"])
        for alt in item_textual["questao"]["alternativas"]:
            self.assertIn("texto", alt)
            self.assertNotIn("imagem", alt)

        # 2. Questão com imagens no enunciado e alternativas mistas
        item_imagens = resultados[1]
        self.assertAlmostEqual(item_imagens["score"], 1.2)
        self.assertEqual(
            item_imagens["highlight"],
            {"enunciado": ["Analise a <em>tirinha</em>."]},
        )
        self.assertEqual(
            item_imagens["questao"]["imagens_enunciado"],
            [
                "imagens/questao_04_tirinha.png",
                "imagens/questao_04_complemento.png",
            ],
        )
        alts_mistas = item_imagens["questao"]["alternativas"]
        self.assertEqual(
            alts_mistas[0], {"letra": "A", "texto": "Alternativa textual."}
        )
        self.assertEqual(
            alts_mistas[1],
            {"letra": "B", "imagem": "imagens/questao_04_B.png"},
        )
        self.assertEqual(
            alts_mistas[2],
            {
                "letra": "C",
                "texto": "Observe a imagem.",
                "imagem": "imagens/questao_04_C.png",
            },
        )

        # 3. Questão 33 exclusivamente gráfica e anulada
        item_grafica = resultados[2]
        self.assertAlmostEqual(item_grafica["score"], 0.9)
        self.assertEqual(
            item_grafica["highlight"],
            {"enunciado": ["Considere a <em>tabela</em> hash."]},
        )
        q33 = item_grafica["questao"]
        self.assertNotIn("imagens_enunciado", q33)
        self.assertTrue(q33["anulada"])
        self.assertIn("gabarito", q33)
        self.assertIsNone(q33["gabarito"])
        self.assertEqual(len(q33["alternativas"]), 5)
        for letra, alt in zip("ABCDE", q33["alternativas"]):
            self.assertEqual(
                alt,
                {"letra": letra, "imagem": f"imagens/questao_33_{letra}.png"},
            )
            self.assertNotIn("texto", alt)

    def test_obter_questao_inexistente_retorna_404(self):
        self.cliente_es.get.side_effect = _criar_not_found_error()

        resposta = self.client.get(
            "/api/questoes/enade-sistemas-de-informacao-2023-ce-obj-q99"
        )

        self.assertEqual(resposta.status_code, 404)
        self.assertEqual(resposta.json(), {"detail": "Questão não encontrada."})

    def test_obter_questao_com_found_false_retorna_404(self):
        self.cliente_es.get.return_value = {"found": False}

        resposta = self.client.get(
            "/api/questoes/enade-sistemas-de-informacao-2023-ce-obj-q98"
        )

        self.assertEqual(resposta.status_code, 404)
        self.assertEqual(resposta.json(), {"detail": "Questão não encontrada."})

    def test_obter_questao_rejeita_identificadores_inadequados_com_422(self):
        ids_invalidos = [
            "_search",
            "_mapping",
            "ab",
            "id@invalido!",
            "id com espaco",
            "   ",
            "a" * 129,
        ]

        for questao_id in ids_invalidos:
            with self.subTest(questao_id=questao_id):
                resposta = self.client.get(f"/api/questoes/{questao_id}")
                self.assertEqual(resposta.status_code, 422)

        self.cliente_es.get.assert_not_called()

    # ------------------------------------------------------------------
    # Estatísticas (GET /api/estatisticas)
    # ------------------------------------------------------------------

    def test_obter_estatisticas_retorna_agregacoes_estruturadas(self):
        self.cliente_es.search.return_value = {
            "hits": {"total": {"value": 3, "relation": "eq"}, "hits": []},
            "aggregations": {
                "por_ano": {
                    "buckets": [
                        {"key": 2023, "doc_count": 2},
                        {"key": 2021, "doc_count": 1},
                    ]
                },
                "por_curso": {
                    "buckets": [
                        {"key": "Sistemas de Informação", "doc_count": 2},
                        {"key": "Formação Geral", "doc_count": 1},
                    ]
                },
                "por_tipo": {
                    "buckets": [
                        {"key": "objetiva", "doc_count": 2},
                        {"key": "discursiva", "doc_count": 1},
                    ]
                },
            },
        }

        resposta = self.client.get("/api/estatisticas")

        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(
            resposta.json(),
            {
                "total_questoes": 3,
                "por_ano": [
                    {"chave": 2023, "quantidade": 2},
                    {"chave": 2021, "quantidade": 1},
                ],
                "por_curso": [
                    {"chave": "Sistemas de Informação", "quantidade": 2},
                    {"chave": "Formação Geral", "quantidade": 1},
                ],
                "por_tipo": [
                    {"chave": "objetiva", "quantidade": 2},
                    {"chave": "discursiva", "quantidade": 1},
                ],
            },
        )
        self.cliente_es.search.assert_called_once_with(
            index=INDICE_QUESTOES,
            size=0,
            aggs={
                "por_ano": {"terms": {"field": "ano"}},
                "por_curso": {"terms": {"field": "curso"}},
                "por_tipo": {"terms": {"field": "tipo_questao"}},
            },
        )

    def test_obter_estatisticas_com_indice_vazio(self):
        self.cliente_es.search.return_value = {
            "hits": {"total": {"value": 0, "relation": "eq"}, "hits": []},
            "aggregations": {
                "por_ano": {"buckets": []},
                "por_curso": {"buckets": []},
                "por_tipo": {"buckets": []},
            },
        }

        resposta = self.client.get("/api/estatisticas")

        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(
            resposta.json(),
            {
                "total_questoes": 0,
                "por_ano": [],
                "por_curso": [],
                "por_tipo": [],
            },
        )

    # ------------------------------------------------------------------
    # Falhas externas e não exposição de informações internas
    # ------------------------------------------------------------------

    def test_indisponibilidade_elasticsearch_retorna_503_sem_vazar_detalhes(self):
        erro_conexao = ESConnectionError(
            "Connection refused to http://user:senha_secreta@10.0.0.5:9200"
        )
        self.cliente_es.search.side_effect = erro_conexao
        self.cliente_es.get.side_effect = erro_conexao

        rotas = [
            ("/api/questoes", {"termo": "bancos"}),
            ("/api/questoes/enade-sistemas-de-informacao-2023-ce-obj-q01", None),
            ("/api/estatisticas", None),
        ]

        for rota, params in rotas:
            with self.subTest(rota=rota):
                resposta = self.client.get(rota, params=params)
                self.assertEqual(resposta.status_code, 503)
                self.assertEqual(
                    resposta.json(),
                    {"detail": "Serviço de busca temporariamente indisponível."},
                )
                corpo = resposta.text.lower()
                self.assertNotIn("senha_secreta", corpo)
                self.assertNotIn("10.0.0.5", corpo)
                self.assertNotIn("traceback", corpo)

    def test_indice_ausente_retorna_503_em_todos_endpoints_de_consulta(self):
        erro_indice = _criar_not_found_error(
            {
                "error": {
                    "type": "index_not_found_exception",
                    "reason": "no such index [enade-questoes]",
                },
                "status": 404,
            }
        )
        self.cliente_es.search.side_effect = erro_indice
        self.cliente_es.get.side_effect = erro_indice

        for rota, params in (
            ("/api/questoes", {"termo": "bancos"}),
            ("/api/questoes/enade-sistemas-de-informacao-2023-ce-obj-q01", None),
            ("/api/estatisticas", None),
        ):
            with self.subTest(rota=rota):
                resposta = self.client.get(rota, params=params)
                self.assertEqual(resposta.status_code, 503)
                self.assertNotIn("index_not_found_exception", resposta.text)

    def test_erro_api_elasticsearch_500_retorna_503_sem_detalhes_internos(self):
        self.cliente_es.search.side_effect = _criar_api_error_500()

        resposta = self.client.get("/api/estatisticas")

        self.assertEqual(resposta.status_code, 503)
        self.assertEqual(
            resposta.json(),
            {"detail": "Serviço de busca temporariamente indisponível."},
        )
        self.assertNotIn("detalhe interno secreto", resposta.text)

    def test_erro_interno_inesperado_retorna_500_sem_stack_trace(self):
        self.cliente_es.search.side_effect = RuntimeError(
            "falha_interna_credencial_xyz"
        )

        resposta = self.client.get("/api/questoes", params={"termo": "bancos"})

        self.assertEqual(resposta.status_code, 500)
        self.assertEqual(
            resposta.json(),
            {"detail": "Erro interno inesperado ao processar a requisição."},
        )
        self.assertNotIn("falha_interna_credencial_xyz", resposta.text)
        self.assertNotIn("Traceback", resposta.text)

    # ------------------------------------------------------------------
    # Documentação OpenAPI / Swagger
    # ------------------------------------------------------------------

    def test_openapi_e_swagger_possuem_exemplos_completos_e_validos(self):
        docs_resp = self.client.get("/docs")
        self.assertEqual(docs_resp.status_code, 200)
        self.assertIn("text/html", docs_resp.headers["content-type"])

        openapi_resp = self.client.get("/openapi.json")
        self.assertEqual(openapi_resp.status_code, 200)
        spec = openapi_resp.json()

        for caminho in (
            "/health",
            "/api/questoes",
            "/api/questoes/{questao_id}",
            "/api/estatisticas",
        ):
            self.assertIn(caminho, spec["paths"])

        schema_json = _carregar_json(CAMINHO_SCHEMA)
        validador = Draft202012Validator(schema_json)

        exemplo_questao = spec["components"]["schemas"]["QuestaoSchema"]["example"]
        self.assertEqual(len(exemplo_questao["alternativas"]), 5)
        self.assertEqual(exemplo_questao["gabarito"], "B")
        self.assertFalse(exemplo_questao["anulada"])
        self.assertEqual(validar_documento(validador, exemplo_questao), [])

        exemplos_por_id = spec["paths"]["/api/questoes/{questao_id}"]["get"][
            "responses"
        ]["200"]["content"]["application/json"]["examples"]
        self.assertEqual(
            validar_documento(validador, exemplos_por_id["objetiva"]["value"]),
            [],
        )
        self.assertIn("gabarito", exemplos_por_id["discursiva"]["value"])
        self.assertIsNone(exemplos_por_id["discursiva"]["value"]["gabarito"])
        self.assertEqual(
            validar_documento(validador, exemplos_por_id["discursiva"]["value"]),
            [],
        )

        self.assertIn("com_imagens", exemplos_por_id)
        exemplo_com_imagens = exemplos_por_id["com_imagens"]["value"]
        self.assertIn("imagens_enunciado", exemplo_com_imagens)
        self.assertIn("gabarito", exemplo_com_imagens)
        self.assertIsNone(exemplo_com_imagens["gabarito"])
        self.assertTrue(exemplo_com_imagens["anulada"])
        self.assertEqual(
            QuestaoSchema.model_validate(exemplo_com_imagens).model_dump(),
            exemplo_com_imagens,
        )

        alt_schema = spec["components"]["schemas"]["AlternativaSchema"]
        self.assertIn("texto", alt_schema["properties"])
        self.assertIn("imagem", alt_schema["properties"])
        self.assertEqual(alt_schema["required"], ["letra"])
        self.assertEqual(len(alt_schema.get("examples", [])), 3)

        questao_schema = spec["components"]["schemas"]["QuestaoSchema"]
        self.assertIn("imagens_enunciado", questao_schema["properties"])
        self.assertNotIn("imagens_enunciado", questao_schema["required"])

        for rota_consulta in (
            "/api/questoes",
            "/api/questoes/{questao_id}",
            "/api/estatisticas",
        ):
            desc_503 = spec["paths"][rota_consulta]["get"]["responses"]["503"][
                "description"
            ]
            self.assertIn("enade-questoes", desc_503)
            self.assertIn("Elasticsearch", desc_503)

    def test_compatibilidade_com_object_api_response_do_elasticsearch(self):
        meta = ApiResponseMeta(
            status=200,
            http_version="1.1",
            headers={},
            duration=0.01,
            node=Mock(),
        )
        self.cliente_es.search.side_effect = [
            ObjectApiResponse(
                {
                    "hits": {
                        "total": {"value": 1, "relation": "eq"},
                        "hits": [
                            {
                                "_id": self.questao_objetiva["id"],
                                "_score": 1.25,
                                "_source": copy.deepcopy(self.questao_objetiva),
                                "highlight": {"enunciado": ["<em>banco</em>"]},
                            }
                        ],
                    }
                },
                meta,
            ),
            ObjectApiResponse(
                {
                    "hits": {"total": {"value": 1, "relation": "eq"}, "hits": []},
                    "aggregations": {
                        "por_ano": {"buckets": [{"key": 2023, "doc_count": 1}]},
                        "por_curso": {
                            "buckets": [
                                {"key": "Sistemas de Informação", "doc_count": 1}
                            ]
                        },
                        "por_tipo": {
                            "buckets": [{"key": "objetiva", "doc_count": 1}]
                        },
                    },
                },
                meta,
            ),
        ]
        self.cliente_es.get.return_value = ObjectApiResponse(
            {
                "_id": self.questao_objetiva["id"],
                "found": True,
                "_source": copy.deepcopy(self.questao_objetiva),
            },
            meta,
        )

        resp_busca = self.client.get("/api/questoes", params={"termo": "banco"})
        self.assertEqual(resp_busca.status_code, 200)
        self.assertEqual(resp_busca.json()["total"], 1)

        resp_est = self.client.get("/api/estatisticas")
        self.assertEqual(resp_est.status_code, 200)
        self.assertEqual(resp_est.json()["total_questoes"], 1)

        resp_id = self.client.get(
            f"/api/questoes/{self.questao_objetiva['id']}"
        )
        self.assertEqual(resp_id.status_code, 200)
        self.assertEqual(resp_id.json()["id"], self.questao_objetiva["id"])

    def test_configuracoes_rejeitam_valores_invalidos(self):
        casos = [
            {"ELASTICSEARCH_URL": "ftp://invalido:9200"},
            {"ELASTICSEARCH_REQUEST_TIMEOUT": "0"},
            {"ELASTICSEARCH_REQUEST_TIMEOUT": "-2.5"},
            {"ELASTICSEARCH_REQUEST_TIMEOUT": "abc"},
            {"ELASTICSEARCH_REQUEST_TIMEOUT": "nan"},
            {"ELASTICSEARCH_REQUEST_TIMEOUT": "NaN"},
            {"ELASTICSEARCH_REQUEST_TIMEOUT": "inf"},
            {"ELASTICSEARCH_REQUEST_TIMEOUT": "+inf"},
            {"ELASTICSEARCH_REQUEST_TIMEOUT": "-inf"},
            {"ELASTICSEARCH_MAX_RETRIES": "-1"},
            {"ELASTICSEARCH_RETRY_ON_TIMEOUT": "talvez"},
            {"API_PORT": "99999"},
        ]
        for env_vars in casos:
            with self.subTest(env=env_vars):
                with patch.dict(os.environ, env_vars, clear=True):
                    with self.assertRaises(ValueError):
                        carregar_configuracoes()

        with patch.dict(
            os.environ,
            {"ELASTICSEARCH_REQUEST_TIMEOUT": "2.5"},
            clear=True,
        ):
            cfg_valida = carregar_configuracoes()
            self.assertEqual(cfg_valida.elasticsearch_request_timeout, 2.5)

    def test_lifespan_cria_e_encerra_cliente_elasticsearch_gerenciado(self):
        cliente_mock = Mock()
        with patch(
            "api.main.criar_cliente_elasticsearch",
            return_value=cliente_mock,
        ) as criar_mock:
            app_gerenciada = criar_app(security_config=self.security_config)
            with TestClient(app_gerenciada) as client:
                resp = client.get("/health")
                self.assertEqual(resp.status_code, 200)

            criar_mock.assert_called_once()
            cliente_mock.close.assert_called_once()

    # ------------------------------------------------------------------
    # Configurações e sanitização
    # ------------------------------------------------------------------

    def test_configuracoes_padrao_e_variaveis_ambiente(self):
        with patch.dict(os.environ, {}, clear=True):
            cfg = carregar_configuracoes()
            self.assertEqual(cfg.elasticsearch_url, DEFAULT_ELASTICSEARCH_URL)
            self.assertEqual(
                cfg.elasticsearch_request_timeout,
                DEFAULT_ELASTICSEARCH_REQUEST_TIMEOUT,
            )
            self.assertEqual(
                cfg.elasticsearch_max_retries,
                DEFAULT_ELASTICSEARCH_MAX_RETRIES,
            )
            self.assertEqual(
                cfg.elasticsearch_retry_on_timeout,
                DEFAULT_ELASTICSEARCH_RETRY_ON_TIMEOUT,
            )

        with patch.dict(
            os.environ,
            {
                "ELASTICSEARCH_URL": "http://elasticsearch:9200",
                "ELASTICSEARCH_REQUEST_TIMEOUT": "8.5",
                "ELASTICSEARCH_MAX_RETRIES": "2",
                "ELASTICSEARCH_RETRY_ON_TIMEOUT": "true",
                "API_HOST": "0.0.0.0",
                "API_PORT": "9000",
            },
            clear=True,
        ):
            cfg = carregar_configuracoes()
            self.assertEqual(cfg.elasticsearch_url, "http://elasticsearch:9200")
            self.assertEqual(cfg.elasticsearch_request_timeout, 8.5)
            self.assertEqual(cfg.elasticsearch_max_retries, 2)
            self.assertTrue(cfg.elasticsearch_retry_on_timeout)
            self.assertEqual(cfg.api_host, "0.0.0.0")
            self.assertEqual(cfg.api_port, 9000)

    def test_sanitizar_url_remove_credenciais(self):
        self.assertEqual(
            sanitizar_url("http://usuario:segredo@elasticsearch:9200/caminho?x=1"),
            "http://elasticsearch:9200/caminho",
        )
        self.assertEqual(
            sanitizar_url("http://127.0.0.1:9200"),
            "http://127.0.0.1:9200",
        )

    def test_buscar_questoes_com_area_e_tipo_conteudo(self):
        self.cliente_es.search.return_value = {
            "hits": {"total": {"value": 0}, "hits": []}
        }

        resposta = self.client.get(
            "/api/questoes",
            params={
                "termo": "algoritmos",
                "area": "Computação",
                "tipo_conteudo": "CE",
            },
        )

        self.assertEqual(resposta.status_code, 200)

        dados = resposta.json()
        self.assertEqual(dados["filtros"]["area"], "Computação")
        self.assertEqual(dados["filtros"]["tipo_conteudo"], "CE")

        consulta = self.cliente_es.search.call_args.kwargs["query"]
        self.assertEqual(
            consulta["bool"]["filter"],
            [
                {"term": {"area": "Computação"}},
                {"term": {"tipo_conteudo": "CE"}},
            ],
        )


if __name__ == "__main__":
    unittest.main()
