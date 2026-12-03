"""Teste da recuperacao da objetiva 22 do ENADE 2017."""
import unittest
from unittest.mock import DEFAULT, patch
from extractor.gerar_questoes_2017 import main
MODULO = "extractor.gerar_questoes_2017"
class TestRecuperacaoQuestao22(unittest.TestCase):
    def test_corrige_enunciado_e_alternativas(self):
        extraidas = [
            {
                "tipo_questao": "objetiva",
                "numero_questao": numero,
                "origem": {
                    "pagina": 27 if numero == 22 else 1
                },
                "texto": (
                    "\u019a texto corrompido com hosts."
                    if numero == 22
                    else "Texto simulado."
                ),
                "alternativas": (
                    [
                        {
                            "letra": letra,
                            "texto": "\u019a alternativa corrompida",
                        }
                        for letra in "ABCDE"
                    ]
                    if numero == 22
                    else []
                ),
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
                    "revisar": [],
                },
            ),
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
        questoes = salvar.call_args.args[0]
        questao = next(
            q for q in questoes
            if q["numero_questao"] == 22
        )
        texto = questao["texto"]
        self.assertTrue(
            texto.startswith(
                "A tend\u00eancia atual de desenvolver "
                "aplica\u00e7\u00f5es"
            )
        )
        self.assertIn("em nuvem", texto)
        self.assertIn("recursos computacionais", texto)
        self.assertIn("novos hosts", texto)
        self.assertTrue(
            texto.endswith("sistema operacional com")
        )
        self.assertNotIn("\u019a", texto)
        self.assertEqual(
            [a["letra"] for a in questao["alternativas"]],
            list("ABCDE"),
        )
        self.assertEqual(
            [a["texto"] for a in questao["alternativas"]],
            [
                "arquitetura monol\u00edtica.",
                "arquiteturas em camadas.",
                "arquitetura monocamadas.",
                "arquiteturas cliente-servidor.",
                "arquiteturas de m\u00e1quinas virtuais.",
            ],
        )
        self.assertTrue(
            all(
                not a.get("imagem")
                for a in questao["alternativas"]
            )
        )
        self.assertTrue(
            all(
                "livre" not in a["texto"].lower()
                for a in questao["alternativas"]
            )
        )
if __name__ == "__main__":
    unittest.main()
