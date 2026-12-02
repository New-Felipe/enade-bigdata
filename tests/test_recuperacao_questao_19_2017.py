"""Teste da recuperacao da questao 19 do ENADE 2017."""
import unittest
from copy import deepcopy
from unittest.mock import MagicMock, patch
from extractor.gerar_questoes_2017 import (
    recuperar_questao_2017,
)
MODULO = "extractor.gerar_questoes_2017"
class TestRecuperacaoQuestao19(unittest.TestCase):
    def test_preserva_grafo_e_corrige_texto(self):
        texto_ocr = (
            "A teoria dos grafos estuda as relacoes entre "
            "elementos em um conjunto.\n\n"
            "A figura a seguir representa a possibilidade "
            "de voos de uma companhia aerea tal que "
            "Porto Alegre, Curitiba\n"
            "Gio de Janeiro\n"
            "Porto (Porto alegra\n\n"
            "Com base nas informa\u00e7\u00f5es apresentadas, "
            "avalie as afirma\u00e7\u00f5es a seguir.\n\n"
            "Il. S\u00e3o Paulo \u00e9 adjacente a Porto Alegre. "
            "Il. Porto Alegre possui val\u00eancia igual a 2.\n\n"
            "|ll. Rio de Janeiro \u00e9 incidente em "
            "S\u00e3o Paulo e Porto Alegre.\n\n"
            "IV. Curitiba possui comprimento igual a 2."
        )
        alternativas_ocr = [
            "el.",
            "le II.",
            "Ile IV.",
            ", le lv.",
            ",llle Iv.",
        ]
        questao_ocr = {
            "numero_questao": 19,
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
                "imagens/questao_19_grafo.png"
            ]
            return resultado
        with (
            patch(
                f"{MODULO}.recuperar_questao_textual_ocr",
                return_value=deepcopy(questao_ocr),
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
                    "numero_questao": 19,
                    "tipo_questao": "objetiva",
                    "coluna": "direita",
                },
                caminho_pdf="prova.pdf",
                arquivo_origem="prova.pdf",
                executavel_tesseract="tesseract",
                pasta_saida="imagens",
            )
        texto = resultado["texto"]
        self.assertIn("V = {Porto Alegre", texto)
        self.assertIn("E = {{Porto Alegre", texto)
        self.assertNotIn("Gio de Janeiro", texto)
        self.assertNotIn("Porto (Porto alegra", texto)
        afirmacoes = [
            "I. S\u00e3o Paulo",
            "II. Porto Alegre",
            "III. Rio de Janeiro",
            "IV. Curitiba",
        ]
        for afirmacao in afirmacoes:
            self.assertIn(afirmacao, texto)
        self.assertEqual(
            [a["texto"] for a in resultado["alternativas"]],
            [
                "I e II.",
                "II e III.",
                "III e IV.",
                "I, II e IV.",
                "I, III e IV.",
            ],
        )
        self.assertEqual(
            resultado["imagens_enunciado"],
            ["imagens/questao_19_grafo.png"],
        )
        anexar.assert_called_once()
        parametros = anexar.call_args.kwargs
        self.assertEqual(
            parametros["nome_arquivo"],
            "questao_19_grafo.png",
        )
        recorte = parametros["recorte"]
        self.assertAlmostEqual(recorte[1], round(811 * 0.44, 2))
        self.assertAlmostEqual(recorte[3], round(811 * 0.64, 2))
if __name__ == "__main__":
    unittest.main()
