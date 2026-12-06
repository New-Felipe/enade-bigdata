"""Teste de integracao da recuperacao da objetiva 24."""
import unittest
from unittest.mock import patch
from extractor.gerar_questoes_2017 import main
MODULO = "extractor.gerar_questoes_2017"
class TestIntegracaoQuestao24(unittest.TestCase):
    def test_rejeita_ocr_sem_tabela_na_pagina_29(self):
        extraidas = [
            {"numero_questao": numero}
            for numero in range(1, 41)
        ]
        extraidas[23] = {
            "numero_questao": 24,
            "tipo_questao": "objetiva",
            "origem": {"pagina": 29},
            "texto": "Texto corrompido pelo OCR, sem a tabela.",
            "alternativas": [
                {"letra": letra, "texto": "Alternativa OCR"}
                for letra in "ABCDE"
            ],
        }
        planos = [
            {
                "numero_questao": numero,
                "tipo_questao": "objetiva",
                "pagina_inicial": 1,
                "pagina_final_candidata": 1,
            }
            for numero in range(1, 41)
        ]
        with (
            patch(
                f"{MODULO}.extrair_paginas",
                return_value=[{"texto": "Pagina simulada."}],
            ),
            patch(
                f"{MODULO}.mapear_questoes_prova",
                return_value=[
                    {"numero_questao": numero}
                    for numero in range(1, 41)
                ],
            ),
            patch(
                f"{MODULO}.planejar_extracao_questoes",
                return_value=planos,
            ),
            patch(
                f"{MODULO}.extrair_questoes_planejadas",
                return_value={
                    "extraidas": extraidas,
                    "falhas": [],
                    "revisar": [],
                },
            ),
            patch(
                f"{MODULO}.salvar_questoes_json",
            ) as salvar,
        ):
            with self.assertRaisesRegex(
                ValueError,
                "Extracao da objetiva 24 mudou",
            ):
                main(
                    executavel_tesseract="tesseract-simulado"
                )
        salvar.assert_not_called()
if __name__ == "__main__":
    unittest.main()
