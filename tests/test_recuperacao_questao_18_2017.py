"""Teste das correcoes da questao 18 do ENADE 2017."""
import unittest
from copy import deepcopy
from unittest.mock import patch
from extractor.gerar_questoes_2017 import (
    recuperar_questao_2017,
)
MODULO = "extractor.gerar_questoes_2017"
class TestRecuperacaoQuestao18(unittest.TestCase):
    def test_corrige_assercoes_e_alternativas(self):
        texto_ocr = (
            "Uma empresa iniciou um projeto para implanta\u00e7\u00e3o "
            "de um ERP.\n\n"
            "|. Customiza\u00e7\u00e3o \u00e9 a modifica\u00e7\u00e3o "
            "de um sistema ERP.\n\n"
            "PORQUE\n\n"
            "Il. A parametriza\u00e7\u00e3o \u00e9 o processo "
            "de determina\u00e7\u00e3o do comportamento "
            "de um sistema ERP."
        )
        alternativas_ocr = [
            "As asser\u00e7\u00f5es le Il s\u00e3o proposi\u00e7\u00f5es verdadeiras e a || \u00e9 uma justificativa correta da |.",
            "As asser\u00e7\u00f5es le Il s\u00e3o proposi\u00e7\u00f5es verdadeiras, mas a II n\u00e3o \u00e9 uma justificativa correta da |.",
            "A asser\u00e7\u00e3o | \u00e9 uma proposi\u00e7\u00e3o verdadeira, e a ll \u00e9 uma proposi\u00e7\u00e3o falsa.",
            "A asser\u00e7\u00e3o | \u00e9 uma proposi\u00e7\u00e3o falsa, e a Il \u00e9 uma proposi\u00e7\u00e3o verdadeira.",
            "As asser\u00e7\u00f5es | e Il s\u00e3o proposi\u00e7\u00f5es falsas. |",
        ]
        questao_ocr = {
            "numero_questao": 18,
            "tipo_questao": "objetiva",
            "texto": texto_ocr,
            "alternativas": [
                {"letra": letra, "texto": texto}
                for letra, texto in zip("ABCDE", alternativas_ocr)
            ],
            "origem": {
                "arquivo": "prova.pdf",
                "pagina": 24,
            },
            "pagina_final": 24,
        }
        with patch(
            f"{MODULO}.recuperar_questao_textual_ocr",
            return_value=deepcopy(questao_ocr),
        ):
            resultado = recuperar_questao_2017(
                plano={
                    "numero_questao": 18,
                    "tipo_questao": "objetiva",
                    "coluna": "esquerda",
                },
                caminho_pdf="prova.pdf",
                arquivo_origem="prova.pdf",
                executavel_tesseract="tesseract",
                pasta_saida="imagens",
            )
        self.assertIn(
            "I. Customiza\u00e7\u00e3o \u00e9",
            resultado["texto"],
        )
        self.assertIn(
            "II. A parametriza\u00e7\u00e3o \u00e9",
            resultado["texto"],
        )
        self.assertIn(
            "PORQUE",
            resultado["texto"],
        )
        esperadas = [
            "As asser\u00e7\u00f5es I e II s\u00e3o proposi\u00e7\u00f5es verdadeiras e a II \u00e9 uma justificativa correta da I.",
            "As asser\u00e7\u00f5es I e II s\u00e3o proposi\u00e7\u00f5es verdadeiras, mas a II n\u00e3o \u00e9 uma justificativa correta da I.",
            "A asser\u00e7\u00e3o I \u00e9 uma proposi\u00e7\u00e3o verdadeira, e a II \u00e9 uma proposi\u00e7\u00e3o falsa.",
            "A asser\u00e7\u00e3o I \u00e9 uma proposi\u00e7\u00e3o falsa, e a II \u00e9 uma proposi\u00e7\u00e3o verdadeira.",
            "As asser\u00e7\u00f5es I e II s\u00e3o proposi\u00e7\u00f5es falsas.",
        ]
        self.assertEqual(
            [a["letra"] for a in resultado["alternativas"]],
            list("ABCDE"),
        )
        self.assertEqual(
            [a["texto"] for a in resultado["alternativas"]],
            esperadas,
        )
        self.assertEqual(resultado["origem"]["pagina"], 24)
if __name__ == "__main__":
    unittest.main()
