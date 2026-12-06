"""Teste da recuperacao visual da questao 17 do ENADE 2017."""
import unittest
from copy import deepcopy
from unittest.mock import MagicMock, patch
from extractor.gerar_questoes_2017 import (
    recuperar_questao_2017,
)
MODULO = "extractor.gerar_questoes_2017"
class TestRecuperacaoQuestao17(unittest.TestCase):
    def test_preserva_grafico_e_limpa_texto_ocr(self):
        texto = (
            "Uma equipe de projeto desenvolveu um aplicativo.\n\n"
            "Frequ\u00eancia mensal de defeitos "
            "do aplicativo desenvolvido no projeto\n"
            "LIXO DO OCR DO GRAFICO\n"
            "M\u00eas\n\n"
            "Diante desse cen\u00e1rio, "
            "a equipe do projeto decidiu melhorar os testes."
        )
        questao_original = {
            "numero_questao": 17,
            "tipo_questao": "objetiva",
            "texto": texto,
            "alternativas": [
                {"letra": letra, "texto": f"Alternativa {letra}"}
                for letra in "ABCDE"
            ],
            "origem": {
                "arquivo": "prova.pdf",
                "pagina": 23,
            },
            "pagina_final": 23,
        }
        pagina = MagicMock()
        pagina.rect.x0 = 0
        pagina.rect.y0 = 0
        pagina.rect.width = 628.11
        pagina.rect.height = 811.0
        documento = MagicMock()
        documento.__getitem__.return_value = pagina
        def anexar_imagem(**kwargs):
            resultado = deepcopy(kwargs["questao"])
            resultado["imagens_enunciado"] = [
                "imagens/questao_17_grafico_defeitos.png"
            ]
            return resultado
        with (
            patch(
                f"{MODULO}.recuperar_questao_textual_ocr",
                return_value=deepcopy(questao_original),
            ),
            patch(f"{MODULO}.pymupdf.open") as abrir,
            patch(
                f"{MODULO}.anexar_imagem_enunciado",
                side_effect=anexar_imagem,
            ) as anexar,
        ):
            abrir.return_value.__enter__.return_value = documento
            resultado = recuperar_questao_2017(
                plano={
                    "numero_questao": 17,
                    "tipo_questao": "objetiva",
                },
                caminho_pdf="prova.pdf",
                arquivo_origem="prova.pdf",
                executavel_tesseract="tesseract",
                pasta_saida="imagens",
            )
        self.assertNotIn("LIXO DO OCR", resultado["texto"])
        self.assertNotIn(
            "Frequ\u00eancia mensal de defeitos",
            resultado["texto"],
        )
        self.assertIn(
            "Diante desse cen\u00e1rio",
            resultado["texto"],
        )
        self.assertTrue(
            resultado["texto"].startswith(
                "Uma equipe de projeto"
            )
        )
        self.assertEqual(
            [a["letra"] for a in resultado["alternativas"]],
            list("ABCDE"),
        )
        self.assertEqual(
            resultado["imagens_enunciado"],
            ["imagens/questao_17_grafico_defeitos.png"],
        )
        anexar.assert_called_once()
        parametros = anexar.call_args.kwargs
        self.assertEqual(
            parametros["nome_arquivo"],
            "questao_17_grafico_defeitos.png",
        )
        recorte = parametros["recorte"]
        self.assertAlmostEqual(recorte[1], 811.0 * 0.25)
        self.assertAlmostEqual(recorte[3], 811.0 * 0.66)
if __name__ == "__main__":
    unittest.main()
