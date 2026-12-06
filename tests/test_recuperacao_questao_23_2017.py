"""Teste da recuperacao da objetiva 23 do ENADE 2017."""
import unittest
from copy import deepcopy
from unittest.mock import MagicMock, patch
from extractor.gerar_questoes_2017 import (
    corrigir_objetiva_23_2017,
)
MODULO = "extractor.gerar_questoes_2017"
class TestRecuperacaoQuestao23(unittest.TestCase):
    def test_corrige_sql_e_preserva_diagramas(self):
        questao_ocr = {
            "numero_questao": 23,
            "tipo_questao": "objetiva",
            "origem": {"pagina": 28},
            "texto": "\u019a texto corrompido Tabela1 Tabela2",
            "alternativas": [
                {
                    "letra": letra,
                    "texto": "Consulta SQL com erro de OCR",
                }
                for letra in "ABCDE"
            ],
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
                "imagens/questao_23_joins_sql.png"
            ]
            return resultado
        with (
            patch(f"{MODULO}.pymupdf.open") as abrir,
            patch(
                f"{MODULO}.anexar_imagem_enunciado",
                side_effect=anexar_imagem,
            ) as anexar,
        ):
            abrir.return_value.__enter__.return_value = documento
            resultado = corrigir_objetiva_23_2017(
                questao=deepcopy(questao_ocr),
                caminho_pdf="prova.pdf",
                pasta_saida="imagens",
            )
        texto = resultado["texto"]
        self.assertTrue(
            texto.startswith("No modelo de dados relacional")
        )
        self.assertIn("teoria dos conjuntos", texto)
        self.assertIn("consultas SQL", texto)
        self.assertNotIn("\u019a", texto)
        self.assertTrue(
            texto.endswith("conjunto apresentado a seguir.")
        )
        self.assertEqual(
            [a["letra"] for a in resultado["alternativas"]],
            list("ABCDE"),
        )
        consultas = [
            "SELECT * FROM Tabela1 t1 JOIN Tabela2 t2 ON t1.id = t2.fk;",
            "SELECT * FROM Tabela1 t1 RIGHT JOIN Tabela2 ON t1.id = t2.fk WHERE t2.fk <> NULL;",
            "SELECT * FROM Tabela1 t1 WHERE EXISTS (SELECT 1 FROM Tabela2 t2 WHERE t2.id = t1.fk);",
            "SELECT * FROM Tabela1 t1 RIGHT JOIN Tabela2 t2 ON t1.id = t2.fk WHERE t1.id IS NULL;",
            "SELECT * FROM Tabela1 t1 WHERE NOT EXISTS (SELECT 1 FROM Tabela2 t2 WHERE t2.id = t1.fk);",
        ]
        self.assertEqual(
            [a["texto"] for a in resultado["alternativas"]],
            consultas,
        )
        self.assertEqual(
            resultado["imagens_enunciado"],
            ["imagens/questao_23_joins_sql.png"],
        )
        anexar.assert_called_once()
        parametros = anexar.call_args.kwargs
        self.assertEqual(
            parametros["nome_arquivo"],
            "questao_23_joins_sql.png",
        )
        recorte_esperado = (
            round(628.11 * 0.05, 2),
            round(811.0 * 0.205, 2),
            round(628.11 * 0.95, 2),
            round(811.0 * 0.62, 2),
        )
        self.assertEqual(
            parametros["recorte"],
            recorte_esperado,
        )
if __name__ == "__main__":
    unittest.main()
