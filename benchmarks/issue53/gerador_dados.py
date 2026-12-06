"""Gerador de documentos canônicos válidos (JSON Schema ENADE) para benchmarks da Issue #53."""

import copy
import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from scripts.validar_modelo import gerar_id, validar_documento

RAIZ_PROJETO = Path(__file__).resolve().parents[2]
CAMINHO_SCHEMA = RAIZ_PROJETO / "docs" / "schemas" / "questao.schema.json"
EXEMPLO_OBJETIVA = RAIZ_PROJETO / "docs" / "exemplos" / "questao-objetiva.json"
EXEMPLO_DISCURSIVA = RAIZ_PROJETO / "docs" / "exemplos" / "questao-discursiva.json"

CURSOS_CE = (
    ("Computação", "Sistemas de Informação"),
    ("Computação", "Ciência da Computação"),
    ("Computação", "Engenharia de Software"),
)
ANOS_BENCH = (2017, 2021, 2023)
TEMAS_ENUNCIADO = (
    "banco de dados relacionais, normalização e integridade referencial em arquiteturas distribuídas",
    "mensageria assíncrona com Apache Kafka, particionamento e tolerância a falhas",
    "indexação full-text, análise textual em português e agregações no Elasticsearch",
    "segurança da informação, autenticação LDAP, tokens JWT e controle de acesso RBAC",
    "engenharia de software, modelagem UML, testes automatizados e manutenção evolutiva",
    "sistemas operacionais, concorrência, cache Redis e desempenho sob carga",
)


def carregar_validador_canonico() -> Draft202012Validator:
    schema = json.loads(CAMINHO_SCHEMA.read_text(encoding="utf-8"))
    return Draft202012Validator(schema)


def gerar_lote_canonico(
    quantidade: int,
    *,
    numero_inicial: int = 101,
    validar: bool = True,
) -> list[dict[str, Any]]:
    """Gera `quantidade` documentos canônicos 100% aderentes ao JSON Schema ENADE.

    Usa `numero_inicial >= 101` por padrão para nunca colidir com questões reais (1..40).
    Combina questões objetivas (~85%), discursivas (~15%), CE/FG e questões anuladas (~5%).
    """
    if quantidade <= 0:
        raise ValueError("A quantidade de documentos deve ser maior que zero.")

    base_obj = json.loads(EXEMPLO_OBJETIVA.read_text(encoding="utf-8"))
    base_disc = json.loads(EXEMPLO_DISCURSIVA.read_text(encoding="utf-8"))
    validador = carregar_validador_canonico() if validar else None

    documentos: list[dict[str, Any]] = []
    for i in range(quantidade):
        numero = numero_inicial + i
        ano = ANOS_BENCH[i % len(ANOS_BENCH)]
        eh_fg = (i % 8 == 0)
        eh_discursiva = (i % 7 == 0)
        eh_anulada = (not eh_discursiva) and (i % 20 == 19)

        doc = copy.deepcopy(base_disc if eh_discursiva else base_obj)
        if eh_fg:
            doc["area"] = "Formação Geral"
            doc["curso"] = "Formação Geral"
            doc["tipo_conteudo"] = "FG"
        else:
            area, curso = CURSOS_CE[i % len(CURSOS_CE)]
            doc["area"] = area
            doc["curso"] = curso
            doc["tipo_conteudo"] = "CE"

        doc["ano"] = ano
        doc["numero_questao"] = numero
        doc["tipo_questao"] = "discursiva" if eh_discursiva else "objetiva"
        tema = TEMAS_ENUNCIADO[i % len(TEMAS_ENUNCIADO)]
        doc["enunciado"] = (
            f"Questão experimental #{numero} ({ano}): considerando conceitos de {tema}, "
            f"analise o cenário proposto e indique a resposta tecnicamente adequada."
        )
        if eh_anulada:
            doc["anulada"] = True
            doc["gabarito"] = None
        elif eh_discursiva:
            doc["anulada"] = False
            doc["alternativas"] = []
            doc["gabarito"] = None
        else:
            doc["anulada"] = False
            doc["gabarito"] = ("A", "B", "C", "D", "E")[i % 5]

        doc["origem"] = {
            "arquivo": f"enade_{ano}_benchmark_issue53.pdf",
            "pagina": (i % 35) + 1,
        }
        doc["id"] = gerar_id(doc)

        if validador is not None:
            erros = validar_documento(validador, doc)
            if erros:
                raise ValueError(
                    f"Documento canônico inválido gerado ({doc['id']}): {'; '.join(erros)}"
                )
        documentos.append(doc)

    return documentos


def gerar_mensagens_invalidas(quantidade_json_invalido: int = 5, quantidade_schema_invalido: int = 5) -> list[tuple[bytes, bytes]]:
    """Gera pares `(key, value)` inválidos para validar o encaminhamento à DLQ."""
    mensagens: list[tuple[bytes, bytes]] = []
    for i in range(quantidade_json_invalido):
        mensagens.append((f"invalido-json-{i}".encode("utf-8"), b'{"id": "quebrado", '))
    for i in range(quantidade_schema_invalido):
        payload = json.dumps(
            {
                "id": f"enade-invalido-2023-ce-obj-q{900 + i}",
                "ano": 1990,  # viola minimum: 2004 e campos obrigatorios
            }
        ).encode("utf-8")
        mensagens.append((f"invalido-schema-{i}".encode("utf-8"), payload))
    return mensagens
