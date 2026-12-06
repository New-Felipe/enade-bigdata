"""Testes unitarios offline do gerador canonico ENADE 2017 (fixtures sinteticas)."""

import json
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from extractor import gerar_canonicos_2017


def _criar_cenario_2017(base, *, anular_14=True, criar_imagens=True):
    entrada = base / "questoes"
    saida = base / "questoes_canonicas"
    relatorio = base / "relatorio_processamento.json"
    imagens_entrada = entrada / "imagens"
    gabarito_pdf = base / "enade_2017_sistemas_de_informacao_gabarito.pdf"

    entrada.mkdir(parents=True)
    imagens_entrada.mkdir(parents=True)
    gabarito_pdf.write_bytes(b"%PDF-1.4\n")

    png_minimo = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16

    for numero in range(1, 36):
        questao = {
            "numero_questao": numero,
            "tipo_questao": "objetiva",
            "texto": f"Enunciado sintetico da objetiva {numero:02d}.",
            "alternativas": (
                [
                    {
                        "letra": letra,
                        "imagem": f"imagens/questao_20_{letra}.png",
                    }
                    for letra in "ABCDE"
                ]
                if numero == 20
                else [
                    {
                        "letra": letra,
                        "texto": f"Alternativa {letra} da questao {numero:02d}.",
                    }
                    for letra in "ABCDE"
                ]
            ),
            "origem": {
                "arquivo": "enade_2017_sistemas_de_informacao_prova.pdf",
                "pagina": numero,
            },
            "validacao_extracao": {
                "status": "extraido_textualmente",
            },
        }
        if numero == 4:
            questao["imagens_enunciado"] = ["imagens/questao_04_tirinha.png"]

        (entrada / f"objetiva_{numero:02d}.json").write_text(
            json.dumps(questao, ensure_ascii=False),
            encoding="utf-8",
        )

    for numero in range(1, 6):
        questao = {
            "numero_questao": numero,
            "tipo_questao": "discursiva",
            "texto": f"Enunciado sintetico da discursiva {numero:02d}.",
            "alternativas": [],
            "origem": {
                "arquivo": "enade_2017_sistemas_de_informacao_prova.pdf",
                "pagina": numero + 1,
            },
            "validacao_extracao": {
                "status": "extraido_textualmente",
            },
        }
        if numero == 4:
            questao["imagens_enunciado"] = ["imagens/discursiva_04_cafezal.png"]

        (entrada / f"discursiva_{numero:02d}.json").write_text(
            json.dumps(questao, ensure_ascii=False),
            encoding="utf-8",
        )

    if criar_imagens:
        for nome in (
            "questao_04_tirinha.png",
            "discursiva_04_cafezal.png",
            *(f"questao_20_{letra}.png" for letra in "ABCDE"),
        ):
            (imagens_entrada / nome).write_bytes(png_minimo)

    linhas_gabarito = ["ITEM GABARITO"]
    for numero in range(1, 36):
        resposta = "ANULADA" if (numero == 14 and anular_14) else "A"
        linhas_gabarito.append(f"{numero} {resposta}")

    paginas_gabarito = [{"pagina": 1, "texto": "\n".join(linhas_gabarito)}]
    return entrada, saida, relatorio, gabarito_pdf, paginas_gabarito


class TestGerarCanonicos2017Offline(unittest.TestCase):

    def test_simulacao_valida_40_questoes_sem_gravar(self):
        with tempfile.TemporaryDirectory() as temporario:
            entrada, saida, relatorio, gabarito_pdf, paginas_gabarito = (
                _criar_cenario_2017(Path(temporario))
            )
            buffer = StringIO()
            with (
                patch.object(gerar_canonicos_2017, "ENTRADA", entrada),
                patch.object(gerar_canonicos_2017, "SAIDA", saida),
                patch.object(gerar_canonicos_2017, "RELATORIO", relatorio),
                patch.object(gerar_canonicos_2017, "GABARITO_PDF", gabarito_pdf),
                patch.object(
                    gerar_canonicos_2017,
                    "extrair_paginas",
                    return_value=paginas_gabarito,
                ),
                redirect_stdout(buffer),
            ):
                gerar_canonicos_2017.main(gravar=False)

            self.assertIn("Canonicos validados: 40", buffer.getvalue())
            self.assertIn("Imagens verificadas: 7", buffer.getvalue())
            self.assertIn("Modo: SIMULACAO", buffer.getvalue())
            self.assertFalse(saida.exists())
            self.assertFalse(relatorio.exists())

    def test_gravacao_gera_40_canonicos_copia_imagens_e_preserva_anulacao_14(self):
        with tempfile.TemporaryDirectory() as temporario:
            entrada, saida, relatorio, gabarito_pdf, paginas_gabarito = (
                _criar_cenario_2017(Path(temporario))
            )
            with (
                patch.object(gerar_canonicos_2017, "ENTRADA", entrada),
                patch.object(gerar_canonicos_2017, "SAIDA", saida),
                patch.object(gerar_canonicos_2017, "RELATORIO", relatorio),
                patch.object(gerar_canonicos_2017, "GABARITO_PDF", gabarito_pdf),
                patch.object(
                    gerar_canonicos_2017,
                    "extrair_paginas",
                    return_value=paginas_gabarito,
                ),
                redirect_stdout(StringIO()),
            ):
                gerar_canonicos_2017.main(gravar=True)

            self.assertEqual(len(list(saida.glob("*.json"))), 40)

            q14 = json.loads(
                (
                    saida / "enade-sistemas-de-informacao-2017-ce-obj-q14.json"
                ).read_text(encoding="utf-8")
            )
            self.assertTrue(q14["anulada"])
            self.assertIsNone(q14["gabarito"])

            q20 = json.loads(
                (
                    saida / "enade-sistemas-de-informacao-2017-ce-obj-q20.json"
                ).read_text(encoding="utf-8")
            )
            self.assertEqual(q20["gabarito"], "A")
            for letra, alt in zip("ABCDE", q20["alternativas"]):
                self.assertEqual(alt["imagem"], f"imagens/questao_20_{letra}.png")
                self.assertTrue((saida / alt["imagem"]).is_file())

            d04 = json.loads(
                (
                    saida / "enade-sistemas-de-informacao-2017-ce-disc-q04.json"
                ).read_text(encoding="utf-8")
            )
            self.assertEqual(d04["alternativas"], [])
            self.assertIsNone(d04["gabarito"])
            self.assertFalse(d04["anulada"])
            self.assertEqual(
                d04["imagens_enunciado"],
                ["imagens/discursiva_04_cafezal.png"],
            )
            self.assertTrue((saida / "imagens/discursiva_04_cafezal.png").is_file())

            dados_relatorio = json.loads(relatorio.read_text(encoding="utf-8"))
            self.assertEqual(dados_relatorio["ano"], 2017)
            self.assertEqual(dados_relatorio["total_analisado"], 40)
            self.assertEqual(dados_relatorio["total_aprovado"], 40)
            self.assertEqual(dados_relatorio["total_pendente"], 0)

    def test_rejeita_gabarito_sem_anulacao_da_objetiva_14(self):
        with tempfile.TemporaryDirectory() as temporario:
            entrada, saida, relatorio, gabarito_pdf, paginas_gabarito = (
                _criar_cenario_2017(Path(temporario), anular_14=False)
            )
            with (
                patch.object(gerar_canonicos_2017, "ENTRADA", entrada),
                patch.object(gerar_canonicos_2017, "SAIDA", saida),
                patch.object(gerar_canonicos_2017, "RELATORIO", relatorio),
                patch.object(gerar_canonicos_2017, "GABARITO_PDF", gabarito_pdf),
                patch.object(
                    gerar_canonicos_2017,
                    "extrair_paginas",
                    return_value=paginas_gabarito,
                ),
                self.assertRaisesRegex(RuntimeError, "Anulacao da objetiva 14"),
            ):
                gerar_canonicos_2017.main(gravar=False)

    def test_rejeita_imagem_referenciada_ausente(self):
        with tempfile.TemporaryDirectory() as temporario:
            entrada, saida, relatorio, gabarito_pdf, paginas_gabarito = (
                _criar_cenario_2017(Path(temporario), criar_imagens=False)
            )
            with (
                patch.object(gerar_canonicos_2017, "ENTRADA", entrada),
                patch.object(gerar_canonicos_2017, "SAIDA", saida),
                patch.object(gerar_canonicos_2017, "RELATORIO", relatorio),
                patch.object(gerar_canonicos_2017, "GABARITO_PDF", gabarito_pdf),
                patch.object(
                    gerar_canonicos_2017,
                    "extrair_paginas",
                    return_value=paginas_gabarito,
                ),
                self.assertRaisesRegex(RuntimeError, "Imagem nao encontrada"),
            ):
                gerar_canonicos_2017.main(gravar=False)


if __name__ == "__main__":
    unittest.main()
