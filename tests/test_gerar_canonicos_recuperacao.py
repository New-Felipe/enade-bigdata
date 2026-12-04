"""Teste de integracao da recuperacao grafica no gerador canonico."""

import json
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import pymupdf

from extractor import gerar_canonicos


class TestGerarCanonicosRecuperacao(unittest.TestCase):

    def test_gera_40_questoes_com_alternativas_graficas(self):
        with tempfile.TemporaryDirectory() as temporario:
            base = Path(temporario)
            entrada = base / "questoes"
            saida = base / "questoes_canonicas"
            relatorio = base / "relatorio.json"
            prova = base / "prova.pdf"

            entrada.mkdir()

            # PDF sintetico com a pagina 37.
            with pymupdf.open() as documento:
                for _ in range(37):
                    documento.new_page(width=600, height=800)

                documento.save(prova)

            linhas_gabarito = []

            for tipo, quantidade in (
                ("objetiva", 35),
                ("discursiva", 5),
            ):
                for numero in range(1, quantidade + 1):
                    grafica = tipo == "objetiva" and numero == 33

                    texto = f"Enunciado da questao {numero}."

                    if grafica:
                        texto += (
                            " insere(17, 9)."
                            " Conteudo grafico extraido incorretamente."
                        )

                    questao = {
                        "numero_questao": numero,
                        "tipo_questao": tipo,
                        "texto": texto,
                        "alternativas": (
                            [
                                {
                                    "letra": letra,
                                    "texto": f"Alternativa {letra}.",
                                }
                                for letra in "ABCDE"
                            ]
                            if tipo == "objetiva" and not grafica
                            else []
                        ),
                        "origem": {
                            "arquivo": prova.name,
                            "pagina": 36 if grafica else 2,
                        },
                        "validacao_extracao": {
                            "status": (
                                "revisao_necessaria"
                                if grafica
                                else "extraido_textualmente"
                            ),
                        },
                    }

                    if grafica:
                        questao["pagina_final"] = 37

                    nome = f"{tipo}_{numero:02d}.json"

                    (entrada / nome).write_text(
                        json.dumps(questao, ensure_ascii=False),
                        encoding="utf-8",
                    )

                    if tipo == "objetiva":
                        resposta = "ANULADA" if grafica else "A"
                        linhas_gabarito.append(
                            f"QUEST\u00c3O {numero} {resposta}"
                        )
                    else:
                        linhas_gabarito.append(
                            f"QUEST\u00c3O DISCURSIVA {numero} ***"
                        )

            paginas_gabarito = [{
                "pagina": 1,
                "texto": "\n".join(linhas_gabarito),
            }]

            with (
                patch.object(gerar_canonicos, "ENTRADA", entrada),
                patch.object(gerar_canonicos, "SAIDA", saida),
                patch.object(gerar_canonicos, "RELATORIO", relatorio),
                patch.object(gerar_canonicos, "PROVA_PDF", prova),
                patch.object(
                    gerar_canonicos,
                    "extrair_paginas",
                    return_value=paginas_gabarito,
                ),
                redirect_stdout(StringIO()),
            ):
                gerar_canonicos.main()

            arquivos = list(saida.glob("*.json"))
            self.assertEqual(len(arquivos), 40)

            resultado = json.loads(
                relatorio.read_text(encoding="utf-8")
            )

            self.assertEqual(resultado["total_analisado"], 40)
            self.assertEqual(resultado["total_aprovado"], 40)
            self.assertEqual(resultado["total_pendente"], 0)

            identificador = (
                "enade-sistemas-de-informacao-2021-ce-obj-q33"
            )

            arquivo_33 = saida / f"{identificador}.json"
            self.assertTrue(arquivo_33.is_file())

            questao_33 = json.loads(
                arquivo_33.read_text(encoding="utf-8")
            )

            self.assertTrue(questao_33["anulada"])
            self.assertIsNone(questao_33["gabarito"])
            self.assertEqual(len(questao_33["alternativas"]), 5)
            self.assertTrue(
                questao_33["enunciado"].endswith("insere(17, 9).")
            )

            for letra, alternativa in zip(
                "ABCDE", questao_33["alternativas"]
            ):
                with self.subTest(letra=letra):
                    self.assertEqual(alternativa["letra"], letra)

                    imagem = saida / alternativa["imagem"]

                    self.assertTrue(imagem.is_file())
                    self.assertEqual(
                        imagem.read_bytes()[:8],
                        b"\x89PNG\r\n\x1a\n",
                    )

    def _preparar_cenario_2021(self, base, *, incluir_paginas_imagens=True, criar_pdf=True):
        entrada = base / "questoes"
        saida = base / "questoes_canonicas"
        relatorio = base / "relatorio.json"
        prova = base / "enade_2021_sistemas_de_informacao_prova.pdf"

        entrada.mkdir()

        if criar_pdf:
            with pymupdf.open() as documento:
                for _ in range(37):
                    documento.new_page(width=600, height=800)
                documento.save(prova)

        paginas_especiais = {9: 17, 10: 18, 21: 24, 32: 35, 33: 36}
        linhas_gabarito = []

        for tipo, quantidade in (("objetiva", 35), ("discursiva", 5)):
            for numero in range(1, quantidade + 1):
                grafica = tipo == "objetiva" and numero == 33
                pagina = (
                    paginas_especiais.get(numero, 2)
                    if tipo == "objetiva" and incluir_paginas_imagens
                    else (36 if grafica else 2)
                )

                texto = f"Enunciado da questao {numero}."
                if grafica:
                    texto += (
                        " insere(17, 9)."
                        " Conteudo grafico extraido incorretamente."
                    )

                questao = {
                    "numero_questao": numero,
                    "tipo_questao": tipo,
                    "texto": texto,
                    "alternativas": (
                        [
                            {
                                "letra": letra,
                                "texto": f"Alternativa {letra}.",
                            }
                            for letra in "ABCDE"
                        ]
                        if tipo == "objetiva" and not grafica
                        else []
                    ),
                    "origem": {
                        "arquivo": prova.name,
                        "pagina": pagina,
                    },
                    "validacao_extracao": {
                        "status": (
                            "revisao_necessaria"
                            if grafica
                            else "extraido_textualmente"
                        ),
                    },
                }

                if grafica:
                    questao["pagina_final"] = 37

                (entrada / f"{tipo}_{numero:02d}.json").write_text(
                    json.dumps(questao, ensure_ascii=False),
                    encoding="utf-8",
                )

                if tipo == "objetiva":
                    resposta = "ANULADA" if grafica else "A"
                    linhas_gabarito.append(f"QUEST\u00c3O {numero} {resposta}")
                else:
                    linhas_gabarito.append(
                        f"QUEST\u00c3O DISCURSIVA {numero} ***"
                    )

        paginas_gabarito = [{"pagina": 1, "texto": "\n".join(linhas_gabarito)}]
        return entrada, saida, relatorio, prova, paginas_gabarito

    def test_recupera_recortes_graficos_objetivas_09_10_21_e_32_com_pdf_sintetico(self):
        with tempfile.TemporaryDirectory() as temporario:
            entrada, saida, relatorio, prova, paginas_gabarito = (
                self._preparar_cenario_2021(Path(temporario))
            )

            with (
                patch.object(gerar_canonicos, "ENTRADA", entrada),
                patch.object(gerar_canonicos, "SAIDA", saida),
                patch.object(gerar_canonicos, "RELATORIO", relatorio),
                patch.object(gerar_canonicos, "PROVA_PDF", prova),
                patch.object(
                    gerar_canonicos,
                    "extrair_paginas",
                    return_value=paginas_gabarito,
                ),
                redirect_stdout(StringIO()),
            ):
                gerar_canonicos.main()

            resultado = json.loads(relatorio.read_text(encoding="utf-8"))
            self.assertEqual(resultado["total_analisado"], 40)
            self.assertEqual(resultado["total_aprovado"], 40)
            self.assertEqual(resultado["total_pendente"], 0)

            esperadas = {
                9: "imagens/enade-2021-ce-obj-q09-diagrama-uml.png",
                10: "imagens/enade-2021-ce-obj-q10-grafico.png",
                21: "imagens/enade-2021-ce-obj-q21-esquema-relacional.png",
                32: "imagens/enade-2021-ce-obj-q32-diagrama-sequencia.png",
            }
            for numero, caminho_relativo in esperadas.items():
                with self.subTest(numero=numero):
                    doc_path = (
                        saida
                        / f"enade-sistemas-de-informacao-2021-ce-obj-q{numero:02d}.json"
                    )
                    self.assertTrue(doc_path.is_file())
                    doc = json.loads(doc_path.read_text(encoding="utf-8"))
                    self.assertEqual(
                        doc["imagens_enunciado"],
                        [caminho_relativo],
                    )
                    imagem = saida / caminho_relativo
                    self.assertTrue(imagem.is_file())
                    self.assertEqual(
                        imagem.read_bytes()[:8],
                        b"\x89PNG\r\n\x1a\n",
                    )

    def test_registra_pendencia_em_falha_oserror_nas_recuperacoes_graficas_2021(self):
        with tempfile.TemporaryDirectory() as temporario:
            entrada, saida, relatorio, prova, paginas_gabarito = (
                self._preparar_cenario_2021(Path(temporario), criar_pdf=False)
            )

            with (
                patch.object(gerar_canonicos, "ENTRADA", entrada),
                patch.object(gerar_canonicos, "SAIDA", saida),
                patch.object(gerar_canonicos, "RELATORIO", relatorio),
                patch.object(gerar_canonicos, "PROVA_PDF", prova),
                patch.object(
                    gerar_canonicos,
                    "extrair_paginas",
                    return_value=paginas_gabarito,
                ),
                redirect_stdout(StringIO()),
            ):
                gerar_canonicos.main()

            resultado = json.loads(relatorio.read_text(encoding="utf-8"))
            self.assertEqual(resultado["total_analisado"], 40)
            self.assertEqual(resultado["total_aprovado"], 35)
            self.assertEqual(resultado["total_pendente"], 5)

            pendentes = {item["arquivo"] for item in resultado["pendentes"]}
            self.assertEqual(
                pendentes,
                {
                    "objetiva_09.json",
                    "objetiva_10.json",
                    "objetiva_21.json",
                    "objetiva_32.json",
                    "objetiva_33.json",
                },
            )
            for numero in (9, 10, 21, 32, 33):
                doc_path = (
                    saida
                    / f"enade-sistemas-de-informacao-2021-ce-obj-q{numero:02d}.json"
                )
                self.assertFalse(doc_path.exists())


if __name__ == "__main__":
    unittest.main()
