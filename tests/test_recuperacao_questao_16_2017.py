"""Testes da recuperacao da questao 16 do ENADE 2017."""
import unittest
from unittest.mock import MagicMock, patch
from extractor.recuperacao_questao_16_2017 import (
    recuperar_questao_16_2017,
)
MODULO = "extractor.recuperacao_questao_16_2017"
class TestRecuperacaoQuestao16(unittest.TestCase):
    def test_recupera_texto_alternativas_e_rastreabilidade(self):
        pagina = MagicMock()
        pagina.rect.width = 628.11
        pagina.get_text.return_value = "Texto bruto do PDF"
        documento = MagicMock()
        documento.__getitem__.return_value = pagina
        grupo = [
            {"letra": letra, "x": 320.04, "y": 473.15 + i * 17.23}
            for i, letra in enumerate("ABCDE")
        ]
        texto_ocr = (
            "QUESTAO 16\n"
            "O processo de design de intera\u00e7\u00e3o possui quatro "
            "atividades b\u00e1sicas.\n"
            "A participa\u00e7\u00e3o do usu\u00e1rio do sistema.\n"
            "A observa\u00e7\u00e3o de designs de intera\u00e7\u00e3o.\n"
            "A prototipa\u00e7\u00e3o \u00e9 uma t\u00e9cnica.\n"
            "\u00c9 correto apenas o que afirma em"
        )
        with (
            patch(
                f"{MODULO}.localizar_grupos_alternativas",
                return_value=[grupo],
            ),
            patch(f"{MODULO}.pymupdf.open") as abrir,
            patch(
                f"{MODULO}.extrair_regiao_ocr",
                return_value=texto_ocr,
            ),
        ):
            abrir.return_value.__enter__.return_value = documento
            questao = recuperar_questao_16_2017(
                plano={
                    "numero_questao": 16,
                    "tipo_questao": "objetiva",
                },
                caminho_pdf="prova.pdf",
                arquivo_origem="prova.pdf",
                executavel_tesseract="tesseract",
            )
        self.assertEqual(questao["numero_questao"], 16)
        self.assertEqual(questao["origem"]["pagina"], 22)
        self.assertEqual(questao["origem"]["coluna"], "direita")
        self.assertEqual(
            [a["texto"] for a in questao["alternativas"]],
            [
                "I.",
                "II e IV.",
                "I, II e III.",
                "I, III e IV.",
                "II, III e IV.",
            ],
        )
        self.assertIn(
            "III. A observa\u00e7\u00e3o",
            questao["texto"],
        )
        self.assertEqual(
            questao["revisao_manual"]["texto_ocr"],
            texto_ocr,
        )
        self.assertEqual(
            questao["revisao_manual"]["alternativas_pdf_bruto"],
            "Texto bruto do PDF",
        )


    def test_rejeita_ocr_invalido(self):
        pagina = MagicMock()
        pagina.rect.width = 628.11
        documento = MagicMock()
        documento.__getitem__.return_value = pagina
        grupo = [
            {
                "letra": letra,
                "x": 320.04,
                "y": 473.15 + i * 17.23,
            }
            for i, letra in enumerate("ABCDE")
        ]
        with (
            patch(
                f"{MODULO}.localizar_grupos_alternativas",
                return_value=[grupo],
            ),
            patch(f"{MODULO}.pymupdf.open") as abrir,
            patch(
                f"{MODULO}.extrair_regiao_ocr",
                return_value="Texto OCR incompleto.",
            ),
        ):
            abrir.return_value.__enter__.return_value = documento
            with self.assertRaisesRegex(
                ValueError,
                "OCR da questao 16 nao corresponde",
            ):
                recuperar_questao_16_2017(
                    plano={
                        "numero_questao": 16,
                        "tipo_questao": "objetiva",
                    },
                    caminho_pdf="prova.pdf",
                    arquivo_origem="prova.pdf",
                    executavel_tesseract="tesseract",
                )



    def test_integracao_com_extrator_principal(self):
        from extractor.gerar_questoes_2017 import (
            recuperar_questao_2017,
        )
        plano = {
            "numero_questao": 16,
            "tipo_questao": "objetiva",
            "pagina_inicial": 22,
            "pagina_final_candidata": 22,
        }
        resultado_esperado = {
            "numero_questao": 16,
            "tipo_questao": "objetiva",
        }
        with patch(
            "extractor.gerar_questoes_2017."
            "recuperar_questao_16_2017",
            return_value=resultado_esperado,
        ) as recuperador:
            resultado = recuperar_questao_2017(
                plano=plano,
                caminho_pdf="prova.pdf",
                arquivo_origem="prova.pdf",
                executavel_tesseract="tesseract",
                pasta_saida="saida",
            )
        recuperador.assert_called_once_with(
            plano=plano,
            caminho_pdf="prova.pdf",
            arquivo_origem="prova.pdf",
            executavel_tesseract="tesseract",
        )
        self.assertEqual(resultado, resultado_esperado)

if __name__ == "__main__":
    unittest.main()
