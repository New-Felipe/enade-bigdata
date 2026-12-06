"""Testes de compatibilidade entre o schema e o mapping Elasticsearch."""

import json
import unittest
from pathlib import Path


RAIZ = Path(__file__).resolve().parents[1]


class TestMappingElasticsearch(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.mapping = json.loads(
            (RAIZ / "docs/elasticsearch/indice-questoes.json")
            .read_text(encoding="utf-8")
        )

        cls.schema = json.loads(
            (RAIZ / "docs/schemas/questao.schema.json")
            .read_text(encoding="utf-8")
        )

    def test_mapping_permanece_estrito(self):
        self.assertEqual(
            self.mapping["mappings"]["dynamic"],
            "strict",
        )

    def test_imagens_do_enunciado(self):
        propriedades = self.mapping["mappings"]["properties"]

        self.assertIn(
            "imagens_enunciado",
            self.schema["properties"],
        )

        self.assertEqual(
            propriedades["imagens_enunciado"]["type"],
            "keyword",
        )

    def test_imagens_das_alternativas(self):
        propriedades = self.mapping["mappings"]["properties"]
        alternativas = propriedades["alternativas"]

        self.assertEqual(alternativas["type"], "nested")

        self.assertIn(
            "imagem",
            self.schema["properties"]["alternativas"]["items"]["properties"],
        )

        self.assertEqual(
            alternativas["properties"]["imagem"]["type"],
            "keyword",
        )


if __name__ == "__main__":
    unittest.main()
