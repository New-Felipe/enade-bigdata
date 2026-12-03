"""Testes da recuperacao da objetiva 20 do ENADE 2017."""
import unittest
from unittest.mock import DEFAULT, patch
from extractor.gerar_questoes_2017 import main
MODULO = "extractor.gerar_questoes_2017"
class TestRecuperacaoQuestao20(unittest.TestCase):
    def test_corrige_enunciado_e_preserva_cinco_imagens(self):
        extraidas = [
            {
                "tipo_questao": "objetiva",
                "numero_questao": numero,
                "origem": {
                    "pagina": 25 if numero == 20 else 1
                },
                "texto": (
                    "\u0175 texto OCR corrompido. "
                    "S = (p expressao ilegivel."
                    if numero == 20
                    else "Texto simulado."
                ),
                "alternativas": [],
            }
            for numero in range(1, 41)
        ]
                # Simula a extracao original da objetiva 25.
        extraidas[24]["origem"]["pagina"] = 29
        extraidas[24]["alternativas"] = [
            {
                "letra": letra,
                "texto": (
                    "Calcular a faixa de cr\u00e9dito de cliente. alia."
                    if letra == "E"
                    else "Alternativa simulada."
                ),
            }
            for letra in "ABCDE"
        ]

        # Simula a extracao original da objetiva 28.
        extraidas[27]["origem"]["pagina"] = 31
        extraidas[27]["texto"] = (
            "O cronograma atrasou O projeto."
        )
        extraidas[27]["alternativas"] = [
            {
                "letra": letra,
                "texto": "Alternativa simulada.",
            }
            for letra in "ABCDE"
        ]
        imagens = [
            {
                "letra": letra,
                "imagem": f"imagens/questao_20_{letra}.png",
            }
            for letra in "ABCDE"
        ]
        revisoes = [
            {
                "tipo_questao": "objetiva",
                "numero_questao": 20,
                "motivo": "Alternativas visuais pendentes",
            }
        ]
        with (
            patch(
                f"{MODULO}.extrair_paginas",
                return_value=[{"texto": "Pagina simulada."}],
            ),
            patch(
                f"{MODULO}.mapear_questoes_prova",
                return_value=[{}] * 40,
            ),
            patch(
                f"{MODULO}.planejar_extracao_questoes",
                return_value=[],
            ),
            patch(
                f"{MODULO}.extrair_questoes_planejadas",
                return_value={
                    "extraidas": extraidas,
                    "falhas": [],
                    "revisar": revisoes,
                },
            ),
            patch(
                f"{MODULO}.recuperar_alternativas_visuais_duas_colunas",
                return_value=imagens,
            ) as recuperar,
            patch.multiple(
                MODULO,
                **{
                    f"corrigir_objetiva_{numero}_2017": DEFAULT
                    for numero in (26, 27, 29, 30, 31, 32, 33, 34)
                },
            ),
            patch(
                f"{MODULO}.salvar_questoes_json",
                return_value=["simulado.json"] * 40,
            ) as salvar,
        ):
            main(executavel_tesseract="tesseract-simulado")
        salvar.assert_called_once()
        recuperar.assert_called_once()
        questoes_salvas = salvar.call_args.args[0]
        questao = next(
            q for q in questoes_salvas
            if q["numero_questao"] == 20
        )
        texto = questao["texto"]
        self.assertTrue(
            texto.startswith("Em uma sele\u00e7\u00e3o")
        )
        self.assertIn("linguagem Python", texto)
        self.assertIn("linguagem Java", texto)
        for proposicao in ("p", "q", "r"):
            self.assertIn(
                f"{proposicao}: o candidato",
                texto,
            )
        self.assertIn(
            "S = (p \u2228 q) \u2227 "
            "(q \u2227 \u00ac r).",
            texto,
        )
        self.assertNotIn("\u0175", texto)
        self.assertLess(len(texto), 1200)
        self.assertEqual(
            questao["alternativas"],
            imagens,
        )
        self.assertEqual(
            [a["letra"] for a in questao["alternativas"]],
            list("ABCDE"),
        )
        self.assertEqual(
            [a["imagem"] for a in questao["alternativas"]],
            [
                f"imagens/questao_20_{letra}.png"
                for letra in "ABCDE"
            ],
        )
if __name__ == "__main__":
    unittest.main()
