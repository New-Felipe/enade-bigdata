"""Testes da recuperacao da objetiva 24 do ENADE 2017."""
import unittest
from copy import deepcopy
from extractor.gerar_questoes_2017 import (
    corrigir_objetiva_24_2017,
)
class TestRecuperacaoQuestao24(unittest.TestCase):
    def criar_questao_ocr(self):
        return {
            "numero_questao": 24,
            "tipo_questao": "objetiva",
            "origem": {"pagina": 29},
            "texto": (
                "Em uma pesquisa de satisfacao. "
                "QUANTIDADE NOTA DE CLIENTES 0 0 1 0 "
                "Considerando essa situacao, avalie."
            ),
            "alternativas": [
                {"letra": letra, "texto": "Texto OCR incorreto"}
                for letra in "ABCDE"
            ],
            "gabarito": "B",
            "imagens_enunciado": [],
        }
    def test_corrige_tabela_afirmacoes_e_alternativas(self):
        original = self.criar_questao_ocr()
        resultado = corrigir_objetiva_24_2017(
            deepcopy(original)
        )
        texto = resultado["texto"]
        frequencias = [0, 0, 0, 1, 2, 2, 2, 2, 2, 1, 0]
        tabela = (
            "NOTA | QUANTIDADE DE CLIENTES\n"
            + "\n".join(
                f"{nota} | {quantidade}"
                for nota, quantidade in enumerate(frequencias)
            )
        )
        self.assertIn(tabela, texto)
        self.assertEqual(sum(frequencias), 12)
        afirmacoes = [
            "I. A m\u00e9dia das notas dos clientes",
            "II. A mediana das notas dos clientes",
            "III. O desvio padr\u00e3o populacional",
            "IV. O conjunto de dados \u00e9 amodal.",
            "V. Um cliente que atribuiu nota 3,0",
        ]
        for afirmacao in afirmacoes:
            with self.subTest(afirmacao=afirmacao):
                self.assertIn(afirmacao, texto)
        self.assertTrue(
            texto.endswith(
                "\u00c9 correto apenas o que se afirma em"
            )
        )
        self.assertEqual(
            [a["letra"] for a in resultado["alternativas"]],
            list("ABCDE"),
        )
        self.assertEqual(
            [a["texto"] for a in resultado["alternativas"]],
            [
                "I, II e III.",
                "I, II e V.",
                "I, III e IV.",
                "II, IV e V.",
                "III, IV e V.",
            ],
        )
        self.assertEqual(resultado["gabarito"], "B")
        self.assertEqual(resultado["imagens_enunciado"], [])
        self.assertEqual(resultado["origem"]["pagina"], 29)
    def test_recusa_pagina_incorreta(self):
        questao = self.criar_questao_ocr()
        questao["origem"]["pagina"] = 30
        with self.assertRaisesRegex(
            ValueError,
            "Extracao da objetiva 24 mudou",
        ):
            corrigir_objetiva_24_2017(questao)
    def test_recusa_alternativas_incompletas(self):
        questao = self.criar_questao_ocr()
        questao["alternativas"].pop()
        with self.assertRaisesRegex(
            ValueError,
            "Extracao da objetiva 24 mudou",
        ):
            corrigir_objetiva_24_2017(questao)
    def test_recusa_texto_original_incompativel(self):
        questao = self.criar_questao_ocr()
        questao["texto"] = "Texto sem a tabela original."
        with self.assertRaisesRegex(
            ValueError,
            "Extracao da objetiva 24 mudou",
        ):
            corrigir_objetiva_24_2017(questao)
if __name__ == "__main__":
    unittest.main()
