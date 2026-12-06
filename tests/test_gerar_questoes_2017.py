"""Testes do gerador intermediario ENADE 2017."""
import unittest
from unittest.mock import DEFAULT, patch
from extractor.gerar_questoes_2017 import main
MODULO = "extractor.gerar_questoes_2017"
class TestGerarQuestoes2017(unittest.TestCase):
    def executar(self, quantidade=40, falhas=None):
        paginas = [{"texto": "Pagina simulada."}]
        mapeadas = [{"numero_questao": n} for n in range(1, 41)]
        planos = [
            {
                "numero_questao": n,
                "tipo_questao": "objetiva",
                "pagina_inicial": 1,
                "pagina_final_candidata": 1,
            }
            for n in range(1, 41)
        ]
        extraidas = [
            {
                "numero_questao": n,
                "tipo_questao": "objetiva",
                "origem": {
                    "pagina": (
                        29 if n == 25
                        else 31 if n == 28
                        else 1
                    )
                },
                "texto": (
                    "O cronograma atrasou O projeto."
                    if n == 28
                    else "Texto simulado."
                ),
                "alternativas": [
                    {
                        "letra": letra,
                        "texto": (
                            "Calcular a faixa de cr\u00e9dito "
                            "de cliente. alia."
                            if n == 25 and letra == "E"
                            else "Alternativa simulada."
                        ),
                    }
                    for letra in "ABCDE"
                ],
            }
            for n in range(1, quantidade + 1)
        ]
        with (
            patch(
                f"{MODULO}.extrair_paginas",
                return_value=paginas,
            ),
            patch(
                f"{MODULO}.mapear_questoes_prova",
                return_value=mapeadas,
            ) as mapear,
            patch(
                f"{MODULO}.planejar_extracao_questoes",
                return_value=planos,
            ),
            patch(
                f"{MODULO}.extrair_questoes_planejadas",
                return_value={
                    "extraidas": extraidas,
                    "falhas": falhas or [],
                    "revisar": [],
                },
            ) as extrair,
            patch.multiple(
                MODULO,
                **{
                    f"corrigir_objetiva_{numero}_2017": DEFAULT
                    for numero in (26, 27, 29, 30, 31, 32, 33, 34)
                },
            ),
            patch(
                f"{MODULO}.salvar_questoes_json",
                return_value=[],
            ) as salvar,
        ):
            try:
                main(
                    executavel_tesseract="tesseract-simulado"
                )
                erro = None
            except RuntimeError as excecao:
                erro = excecao
        return erro, mapear, extrair, salvar
    def test_configura_processamento_2017_com_ocr(self):
        erro, mapear, extrair, salvar = self.executar()
        self.assertIsNone(erro)
        self.assertEqual(
            mapear.call_args.kwargs["executavel_tesseract"],
            "tesseract-simulado",
        )
        parametros = extrair.call_args.kwargs
        self.assertTrue(parametros["priorizar_ocr"])
        self.assertTrue(
            callable(parametros["recuperador_ocr"])
        )
        self.assertEqual(len(parametros["planos"]), 40)
        self.assertEqual(
            parametros["arquivo_origem"],
            "enade_2017_sistemas_de_informacao_prova.pdf",
        )
        salvar.assert_called_once()
        self.assertEqual(
            len(salvar.call_args.args[0]),
            40,
        )
    def test_recupera_alternativas_visuais_da_questao_20(self):
        extraidas = [
            {
                "numero_questao": numero,
                "tipo_questao": "objetiva",
                "origem": {
                    "pagina": 25 if numero == 20 else 1
                },
                "alternativas": [],
                "texto": (
                    "S = (p OCR simulado e corrompido."
                    if numero == 20 else "Texto simulado."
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
            {"letra": letra, "texto": "Alternativa simulada."}
            for letra in "ABCDE"
        ]
        alternativas_visuais = [
            {
                "letra": letra,
                "imagem": f"imagens/questao_20_{letra}.png",
            }
            for letra in "ABCDE"
        ]
        revisoes = [
            {
                "tipo_questao": "objetiva",
                "numero_questao": numero,
                "motivo": "Alternativas A-E nao identificadas",
            }
            for numero in (20, 21)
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
                return_value=alternativas_visuais,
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
            ) as salvar,
        ):
            with self.assertRaises(RuntimeError) as contexto:
                main(executavel_tesseract="tesseract-simulado")
        questao_20 = extraidas[19]
        self.assertEqual(
            questao_20["alternativas"],
            alternativas_visuais,
        )
        self.assertEqual(
            [a["letra"] for a in questao_20["alternativas"]],
            list("ABCDE"),
        )
        recuperar.assert_called_once()
        parametros = recuperar.call_args.kwargs
        self.assertEqual(parametros["numero_pagina"], 25)
        self.assertEqual(parametros["numero_questao"], 20)
        mensagem = str(contexto.exception)
        self.assertIn("1 pendencias de revisao", mensagem)
        self.assertIn("objetiva 21:", mensagem)
        self.assertNotIn("objetiva 20:", mensagem)
        salvar.assert_not_called()
    def test_objetiva_21_ajusta_apenas_copia_do_plano(self):
        from extractor.gerar_questoes_2017 import (
            recuperar_questao_2017,
        )
        plano = {
            "numero_questao": 21,
            "tipo_questao": "objetiva",
            "pagina_inicial": 26,
            "pagina_final_candidata": 26,
            "multiplas_paginas": False,
        }
        with patch(
            f"{MODULO}.recuperar_questao_21_2017",
            return_value={"numero_questao": 21},
        ) as recuperar:
            resultado = recuperar_questao_2017(
                plano=plano,
                caminho_pdf="prova.pdf",
                arquivo_origem="prova.pdf",
                executavel_tesseract="tesseract-simulado",
                pasta_saida="imagens",
            )
        recuperar.assert_called_once()
        plano_enviado = recuperar.call_args.kwargs["plano"]
        self.assertEqual(
            plano_enviado["pagina_inicial"], 26
        )
        self.assertEqual(
            plano_enviado["pagina_final_candidata"], 27
        )
        self.assertTrue(plano_enviado["multiplas_paginas"])
        # O planejamento original permanece intacto.
        self.assertEqual(plano["pagina_final_candidata"], 26)
        self.assertFalse(plano["multiplas_paginas"])
        self.assertIsNot(plano_enviado, plano)
        self.assertEqual(resultado["numero_questao"], 21)
    def test_geracao_canonica_2017_simula_sem_gravar(self):
        import io
        from contextlib import redirect_stdout
        from pathlib import Path
        from unittest.mock import patch
        import extractor.gerar_canonicos_2017 as canonicos
        if (
            not canonicos.GABARITO_PDF.is_file()
            or len(list(canonicos.ENTRADA.glob("*.json"))) != 40
        ):
            self.skipTest("Acervo ENADE 2017 indisponivel.")
        saida = io.StringIO()
        with (
            patch.object(
                Path,
                "write_text",
                side_effect=AssertionError("Gravacao inesperada"),
            ) as gravar,
            patch.object(
                Path,
                "mkdir",
                side_effect=AssertionError("Criacao inesperada"),
            ) as criar,
            patch.object(
                canonicos.shutil,
                "copy2",
                side_effect=AssertionError("Copia inesperada"),
            ) as copiar,
            redirect_stdout(saida),
        ):
            canonicos.main(gravar=False)
        self.assertIn(
            "Canonicos validados: 40",
            saida.getvalue(),
        )
        self.assertIn(
            "Imagens verificadas: 18",
            saida.getvalue(),
        )
        self.assertIn(
            "Modo: SIMULACAO",
            saida.getvalue(),
        )
        gravar.assert_not_called()
        criar.assert_not_called()
        copiar.assert_not_called()
    def test_nao_exporta_extracao_incompleta(self):
        erro, _, _, salvar = self.executar(
            quantidade=39,
            falhas=[{
                "numero_questao": 40,
                "tipo_questao": "objetiva",
                "erro": "Falha simulada.",
            }],
        )
        self.assertIsInstance(erro, RuntimeError)
        salvar.assert_not_called()

    def test_objetiva_01_corrige_texto_e_preserva_graficos(self):
        import pymupdf
        from extractor.gerar_questoes_2017 import (
            recuperar_questao_2017,
        )

        texto_e = (
            "O percentual de participação do Reino Unido com "
            "o bloco econômico em 2014 foi de 17,8%, o que o "
            "rnlnacnii antro Ac anatra mmainarac nartfirinantac"
        )

        questao = {
            "origem": {"pagina": 5},
            "texto": (
                "Introdução da questão.\n\n"
                "Contribuições para a UE NEN texto corrompido\n\n"
                "Disponível em: <http://Auww.g1.globo.com>.\n\n"
                "Considerando o texto, assinale a opção correta."
            ),
            "alternativas": [
                {
                    "letra": letra,
                    "texto": texto_e if letra == "E" else f"Texto {letra}",
                }
                for letra in "ABCDE"
            ],
        }

        def simular_imagem(**kwargs):
            resultado = kwargs["questao"]
            resultado["imagens_enunciado"] = [
                "imagens/questao_01_graficos.png"
            ]
            return resultado

        with (
            patch(
                f"{MODULO}.recuperar_questao_textual_ocr",
                return_value=questao,
            ),
            patch(f"{MODULO}.pymupdf.open") as abrir_pdf,
            patch(
                f"{MODULO}.anexar_imagem_enunciado",
                side_effect=simular_imagem,
            ) as anexar,
        ):
            pagina = (
                abrir_pdf.return_value
                .__enter__.return_value.__getitem__.return_value
            )
            pagina.rect = pymupdf.Rect(0, 0, 600, 800)

            resultado = recuperar_questao_2017(
                plano={
                    "numero_questao": 1,
                    "tipo_questao": "objetiva",
                    "pagina_inicial": 5,
                    "pagina_final_candidata": 5,
                },
                caminho_pdf="prova.pdf",
                arquivo_origem="prova.pdf",
                executavel_tesseract="tesseract-simulado",
                pasta_saida="imagens",
            )

        self.assertNotIn("NEN", resultado["texto"])
        self.assertNotIn("Contribuições para a UE", resultado["texto"])
        self.assertIn(
            "http://www.g1.globo.com",
            resultado["texto"],
        )
        self.assertIn(
            "Considerando o texto",
            resultado["texto"],
        )
        self.assertTrue(
            resultado["alternativas"][4]["texto"].endswith(
                "colocou entre os quatro maiores participantes."
            )
        )
        self.assertEqual(
            resultado["imagens_enunciado"],
            ["imagens/questao_01_graficos.png"],
        )
        anexar.assert_called_once()
        self.assertEqual(
            anexar.call_args.kwargs["nome_arquivo"],
            "questao_01_graficos.png",
        )


    def test_objetiva_02_corrige_numerais_e_alternativas(self):
        from extractor.gerar_questoes_2017 import (
            recuperar_questao_2017,
        )

        questao = {
            "origem": {"pagina": 6},
            "texto": (
                "Introdução da questão.\n\n"
                "Disponível em: <http://www.fao.org>. "
                "Acesso em: 29 ago. 2017 (adaptado). "
                "Considerando as informações apresentadas no texto, "
                "avalie as afirmações a seguir.\n\n"
                "|. Os principais desafios da agricultura familiar "
                "estão relacionados à segurança alimentar, "
                "a sustentabilidade ambiental e à capacidade "
                "produtiva.\n\n"
                "IH. As políticas públicas para o desenvolvimento "
                "da agricultura familiar devem fomentar a inovação.\n\n"
                "HI. A maioria das propriedades agrícolas no mundo "
                "tem caráter familiar.\n\n"
                "É correto o que se afirma em"
            ),
            "alternativas": [
                {"letra": "A", "texto": "|, apenas."},
                {"letra": "B", "texto": "Il, apenas."},
                {"letra": "C", "texto": "| e Il, apenas."},
                {"letra": "D", "texto": "| e Ill, apenas."},
                {"letra": "E", "texto": ", le ll. 20..."},
            ],
        }

        with patch(
            f"{MODULO}.recuperar_questao_textual_ocr",
            return_value=questao,
        ):
            resultado = recuperar_questao_2017(
                plano={
                    "numero_questao": 2,
                    "tipo_questao": "objetiva",
                    "pagina_inicial": 6,
                    "pagina_final_candidata": 6,
                    "multiplas_paginas": False,
                },
                caminho_pdf="prova.pdf",
                arquivo_origem="prova.pdf",
                executavel_tesseract="tesseract-simulado",
                pasta_saida="imagens",
            )

        texto = resultado["texto"]

        self.assertIn(
            "I. Os principais desafios",
            texto,
        )
        self.assertIn(
            "II. As políticas públicas",
            texto,
        )
        self.assertIn(
            "III. A maioria das propriedades",
            texto,
        )
        self.assertIn(
            "à segurança alimentar, à sustentabilidade "
            "ambiental e à capacidade produtiva.",
            texto,
        )
        self.assertIn(
            "(adaptado).\n\nConsiderando",
            texto,
        )

        alternativas_esperadas = [
            "I, apenas.",
            "III, apenas.",
            "I e II, apenas.",
            "II e III, apenas.",
            "I, II e III.",
        ]

        self.assertEqual(
            [a["texto"] for a in resultado["alternativas"]],
            alternativas_esperadas,
        )
        self.assertEqual(resultado["origem"]["pagina"], 6)


    def test_objetiva_03_corrige_tabela_e_alternativas(self):
        import pymupdf
        from extractor.gerar_questoes_2017 import (
            recuperar_questao_2017,
        )

        questao = {
            "origem": {"pagina": 7},
            "texto": (
                "Introdução da questão.\n\n"
                "Potência Tempo de uso\n\n"
                "Aparelho (KW) diário (h) kWh "
                "Carregador de celular 0,010 24 0,240\n\n"
                "Disponível em: "
                "<https://www.educandoseubolso.blog.br>. "
                "Acesso em: 17 jul. 2017 (adaptado). "
                "Considerando as informações do texto, "
                "avalie as afirmações a seguir.\n\n"
                "|. Em bandeira amarela, texto da afirmação I.\n\n"
                "Il. Deixar um carregador conectado.\n\n"
                "Ill. Em bandeira verde, texto da afirmação III.\n\n"
                "É correto o que se afirma em"
            ),
            "alternativas": [
                {"letra": "A", "texto": "||, apenas."},
                {"letra": "B", "texto": "Il, apenas."},
                {"letra": "C", "texto": "| e Il, apenas."},
                {"letra": "D", "texto": "| e III, apenas."},
                {"letra": "E", "texto": ", le ll."},
            ],
        }

        def simular_imagem(**kwargs):
            resultado = kwargs["questao"]
            resultado["imagens_enunciado"] = [
                "imagens/questao_03_tabela.png"
            ]
            return resultado

        with (
            patch(
                f"{MODULO}.recuperar_questao_textual_ocr",
                return_value=questao,
            ),
            patch(f"{MODULO}.pymupdf.open") as abrir_pdf,
            patch(
                f"{MODULO}.anexar_imagem_enunciado",
                side_effect=simular_imagem,
            ) as anexar,
        ):
            pagina = (
                abrir_pdf.return_value
                .__enter__.return_value.__getitem__.return_value
            )
            pagina.rect = pymupdf.Rect(0, 0, 600, 800)

            resultado = recuperar_questao_2017(
                plano={
                    "numero_questao": 3,
                    "tipo_questao": "objetiva",
                    "pagina_inicial": 7,
                    "pagina_final_candidata": 7,
                    "multiplas_paginas": False,
                },
                caminho_pdf="prova.pdf",
                arquivo_origem="prova.pdf",
                executavel_tesseract="tesseract-simulado",
                pasta_saida="imagens",
            )

        texto = resultado["texto"]

        self.assertNotIn(
            "Potência Tempo de uso",
            texto,
        )
        self.assertNotIn(
            "Carregador de celular 0,010",
            texto,
        )

        self.assertIn("I. Em bandeira amarela", texto)
        self.assertIn("II. Deixar um carregador", texto)
        self.assertIn("III. Em bandeira verde", texto)

        self.assertIn(
            "(adaptado).\n\nConsiderando",
            texto,
        )

        alternativas_esperadas = [
            "II, apenas.",
            "III, apenas.",
            "I e II, apenas.",
            "I e III, apenas.",
            "I, II e III.",
        ]

        self.assertEqual(
            [a["texto"] for a in resultado["alternativas"]],
            alternativas_esperadas,
        )

        self.assertEqual(
            resultado["imagens_enunciado"],
            ["imagens/questao_03_tabela.png"],
        )

        anexar.assert_called_once()

        self.assertEqual(
            anexar.call_args.kwargs["nome_arquivo"],
            "questao_03_tabela.png",
        )

    def test_objetiva_06_recupera_alternativa_e_completa(self):
        from extractor.gerar_questoes_2017 import (
            recuperar_questao_2017,
        )

        texto_original = (
            "a crescente onda de xenofobia que vem se "
            "destacando no Brasil evidencia que o preconceito "
            "e a rejeição por parte dos brasileiros em relação "
            "aos imigrantes haitianos é pautada pela discriminação"
        )

        questao = {
            "origem": {"pagina": 10},
            "texto": "Enunciado da questão 06.",
            "alternativas": [
                {"letra": "A", "texto": "Alternativa A."},
                {"letra": "B", "texto": "Alternativa B."},
                {"letra": "C", "texto": "Alternativa C."},
                {"letra": "D", "texto": "Alternativa D."},
                {"letra": "E", "texto": texto_original},
            ],
        }

        with patch(
            f"{MODULO}.recuperar_questao_textual_ocr",
            return_value=questao,
        ):
            resultado = recuperar_questao_2017(
                plano={
                    "numero_questao": 6,
                    "tipo_questao": "objetiva",
                    "pagina_inicial": 10,
                    "pagina_final_candidata": 10,
                    "multiplas_paginas": False,
                },
                caminho_pdf="prova.pdf",
                arquivo_origem="prova.pdf",
                executavel_tesseract="tesseract-simulado",
                pasta_saida="imagens",
            )

        alternativas = resultado["alternativas"]

        self.assertEqual(
            alternativas[4]["texto"],
            texto_original + " social e pelo racismo.",
        )

        self.assertEqual(
            [a["texto"] for a in alternativas[:4]],
            [
                "Alternativa A.",
                "Alternativa B.",
                "Alternativa C.",
                "Alternativa D.",
            ],
        )

        self.assertEqual(resultado["origem"]["pagina"], 10)

    def test_objetiva_07_recupera_alternativa_e_completa(self):
        from extractor.gerar_questoes_2017 import (
            recuperar_questao_2017,
        )

        texto_original = (
            "O ofício das paneleiras representa uma forma de "
            "resistência sociocultural da comunidade tradicional "
            "na medida em que o estado do Espírito Santo "
            "mantém-se alheio aos modos de producão. "
            "divulsacão e"
        )

        texto_corrigido = (
            "O ofício das paneleiras representa uma forma de "
            "resistência sociocultural da comunidade tradicional "
            "na medida em que o estado do Espírito Santo "
            "mantém-se alheio aos modos de produção, divulgação "
            "e comercialização dos produtos."
        )

        questao = {
            "origem": {"pagina": 11},
            "texto": "Enunciado da questão 07.",
            "alternativas": [
                {"letra": "A", "texto": "Alternativa A."},
                {"letra": "B", "texto": "Alternativa B."},
                {"letra": "C", "texto": "Alternativa C."},
                {"letra": "D", "texto": "Alternativa D."},
                {"letra": "E", "texto": texto_original},
            ],
        }

        with patch(
            f"{MODULO}.recuperar_questao_textual_ocr",
            return_value=questao,
        ):
            resultado = recuperar_questao_2017(
                plano={
                    "numero_questao": 7,
                    "tipo_questao": "objetiva",
                    "pagina_inicial": 11,
                    "pagina_final_candidata": 11,
                    "multiplas_paginas": False,
                },
                caminho_pdf="prova.pdf",
                arquivo_origem="prova.pdf",
                executavel_tesseract="tesseract-simulado",
                pasta_saida="imagens",
            )

        alternativas = resultado["alternativas"]

        self.assertEqual(
            alternativas[4]["texto"],
            texto_corrigido,
        )

        self.assertEqual(
            [a["texto"] for a in alternativas[:4]],
            [
                "Alternativa A.",
                "Alternativa B.",
                "Alternativa C.",
                "Alternativa D.",
            ],
        )

        self.assertEqual(
            [a["letra"] for a in alternativas],
            list("ABCDE"),
        )

        self.assertEqual(resultado["origem"]["pagina"], 11)

    def test_objetiva_08_recupera_texto_e_infografico(self):
        from extractor.gerar_questoes_2017 import (
            recuperar_questao_2017,
        )

        questao = {
            "origem": {"pagina": 12},
            "texto": (
                "Os Objetivos de Desenvolvimento Sustentável "
                "(ODS) compõem uma agenda mundial "
                "para O estabelecimento de parcerias.\n\n"
                "|. O capital humano deve ser capacitado.\n\n"
                "Il. A padronização cultural dinamiza "
                "a difusão do conhecimento.\n\n"
                "Il. Os países devem incentivar políticas "
                "de desenvolvimento.\n\n"
                "É correto o que se afirma em"
            ),
            "alternativas": [
                {"letra": "A", "texto": "||, apenas."},
                {"letra": "B", "texto": "Il, apenas."},
                {"letra": "C", "texto": "| e Il, apenas."},
                {"letra": "D", "texto": "| e III, apenas."},
                {"letra": "E", "texto": ", le ll."},
            ],
            "imagens_enunciado": [
                "imagens/questao_08_infografico.png"
            ],
        }

        with patch(
            f"{MODULO}.recuperar_questao_com_imagem_incorporada",
            return_value=questao,
        ) as recuperar_visual:
            resultado = recuperar_questao_2017(
                plano={
                    "numero_questao": 8,
                    "tipo_questao": "objetiva",
                    "pagina_inicial": 12,
                    "pagina_final_candidata": 12,
                    "multiplas_paginas": False,
                },
                caminho_pdf="prova.pdf",
                arquivo_origem="prova.pdf",
                executavel_tesseract="tesseract-simulado",
                pasta_saida="imagens",
            )

        recuperar_visual.assert_called_once()

        texto = resultado["texto"]

        self.assertIn(
            "para o estabelecimento de parcerias",
            texto,
        )
        self.assertNotIn(
            "para O estabelecimento de parcerias",
            texto,
        )
        self.assertTrue(
            texto.startswith(
                "Os Objetivos de Desenvolvimento Sustentável"
            )
        )
        self.assertIn("I. O capital humano", texto)
        self.assertIn("II. A padronização cultural", texto)
        self.assertIn("III. Os países devem incentivar", texto)

        esperadas = [
            "II, apenas.",
            "III, apenas.",
            "I e II, apenas.",
            "I e III, apenas.",
            "I, II e III.",
        ]

        self.assertEqual(
            [a["texto"] for a in resultado["alternativas"]],
            esperadas,
        )

        self.assertEqual(
            resultado["imagens_enunciado"],
            ["imagens/questao_08_infografico.png"],
        )

        self.assertEqual(resultado["origem"]["pagina"], 12)

    def test_objetiva_09_corrige_numerais_e_alternativas(self):
        from extractor.gerar_questoes_2017 import (
            recuperar_questao_2017,
        )

        questao = {
            "origem": {"pagina": 17},
            "texto": (
                "Na fase de levantamento de requisitos.\n\n"
                "Il. Regra de negócio: entregar o sorvete "
                "somente mediante pagamento.\n\n"
                "Il. Regra de negócio: aplicar promoções "
                "vigentes na realização da venda.\n\n"
                "Il. Regra de negócio: aceitar somente "
                "pagamentos com cartão.\n\n"
                "IV. Regra de negócio: conceder aos clientes "
                "um desconto de 10%."
            ),
            "alternativas": [
                {"letra": "A", "texto": "el."},
                {"letra": "B", "texto": "le Il."},
                {"letra": "C", "texto": "lle Iv."},
                {"letra": "D", "texto": ", Ile Iv."},
                {"letra": "E", "texto": ", Ile IV."},
            ],
        }

        with patch(
            f"{MODULO}.recuperar_questao_textual_ocr",
            return_value=questao,
        ):
            resultado = recuperar_questao_2017(
                plano={
                    "numero_questao": 9,
                    "tipo_questao": "objetiva",
                    "pagina_inicial": 17,
                    "pagina_final_candidata": 17,
                    "multiplas_paginas": False,
                },
                caminho_pdf="prova.pdf",
                arquivo_origem="prova.pdf",
                executavel_tesseract="tesseract-simulado",
                pasta_saida="imagens",
            )

        texto = resultado["texto"]

        self.assertIn("I. Regra de negócio: entregar", texto)
        self.assertIn("II. Regra de negócio: aplicar", texto)
        self.assertIn("III. Regra de negócio: aceitar", texto)
        self.assertIn("IV. Regra de negócio: conceder", texto)

        esperadas = [
            "I e II.",
            "II e III.",
            "III e IV.",
            "I, II e IV.",
            "I, III e IV.",
        ]

        self.assertEqual(
            [a["texto"] for a in resultado["alternativas"]],
            esperadas,
        )
        self.assertEqual(resultado["origem"]["pagina"], 17)

    def test_objetiva_10_corrige_enunciado_e_alternativas(self):
        from extractor.gerar_questoes_2017 import (
            recuperar_questao_2017,
        )

        questao = {
            "origem": {"pagina": 17},
            "texto": (
                "A respeito da definição de risco em um projeto, "
                "de acordo com as orientações do PMBOK, "
                "avalie as afirmações a seguir. Il. Osriscos "
                "em um projeto podem ocorrer com "
                "probabilidade entre O e 100%.\n\n"
                "Il. O impacto do risco, caso ocorra, "
                "pode ser positivo ou negativo.\n\n"
                "Il. Devem ser desconsiderados os riscos "
                "que não afetam o objetivo do projeto.\n\n"
                "IV. O valor estimado referente ao impacto "
                "deve ser diferente de zero."
            ),
            "alternativas": [
                {"letra": "A", "texto": "Je II."},
                {"letra": "B", "texto": "Je lv."},
                {"letra": "C", "texto": "le IV."},
                {"letra": "D", "texto": ", le ll."},
                {"letra": "E", "texto": "II, le IV."},
            ],
        }

        with patch(
            f"{MODULO}.recuperar_questao_textual_ocr",
            return_value=questao,
        ):
            resultado = recuperar_questao_2017(
                plano={
                    "numero_questao": 10,
                    "tipo_questao": "objetiva",
                    "pagina_inicial": 17,
                    "pagina_final_candidata": 17,
                    "multiplas_paginas": False,
                },
                caminho_pdf="prova.pdf",
                arquivo_origem="prova.pdf",
                executavel_tesseract="tesseract-simulado",
                pasta_saida="imagens",
            )

        texto = resultado["texto"]

        self.assertIn(
            "a seguir.\n\nI. Os riscos",
            texto,
        )
        self.assertIn(
            "probabilidade entre 0 e 100%",
            texto,
        )
        self.assertIn(
            "II. O impacto do risco",
            texto,
        )
        self.assertIn(
            "III. Devem ser desconsiderados",
            texto,
        )
        self.assertIn(
            "IV. O valor estimado",
            texto,
        )

        self.assertNotIn("Osriscos", texto)
        self.assertNotIn("entre O e 100%", texto)

        alternativas_esperadas = [
            "I e III.",
            "I e IV.",
            "II e IV.",
            "I, II e III.",
            "II, III e IV.",
        ]

        self.assertEqual(
            [a["texto"] for a in resultado["alternativas"]],
            alternativas_esperadas,
        )

        self.assertEqual(
            resultado["origem"]["pagina"],
            17,
        )

    def test_objetiva_11_recupera_der_e_alternativas(self):
        from types import SimpleNamespace

        from extractor.gerar_questoes_2017 import (
            recuperar_questao_2017,
        )

        questao = {
            "origem": {"pagina": 18},
            "texto": (
                "O diagrama Entidade-Relacionamento apresenta "
                "a modelagem de um museu.\n\n"
                "dimensões data de aquisição código Obra "
                "Artista Pintura Escultura Técnica\n\n"
                "Com base nas regras de mapeamento, "
                "avalie as afirmações a seguir.\n\n"
                "|. No Esquema Lógico Relacional, haverá uma "
                "tabela associativa.\n\n"
                "Il. No Esquema Lógico Relacional, haverá uma "
                "tabela Artista.\n\n"
                "HI. No Esquema Lógico Relacional, haverá, "
                "em função da generalização/especialização, "
                "uma tabela Obra."
            ),
            "alternativas": [
                {"letra": "A", "texto": "|, apenas."},
                {"letra": "B", "texto": "||, apenas."},
                {"letra": "C", "texto": "| e III, apenas."},
                {"letra": "D", "texto": "| e Ill, apenas."},
                {"letra": "E", "texto": ", le ll."},
            ],
        }

        def anexar_imagem(**kwargs):
            resultado = kwargs["questao"]
            resultado["imagens_enunciado"] = [
                "imagens/questao_11_der.png"
            ]
            return resultado

        with (
            patch(
                f"{MODULO}.recuperar_questao_textual_ocr",
                return_value=questao,
            ),
            patch(f"{MODULO}.pymupdf.open") as abrir_pdf,
            patch(
                f"{MODULO}.anexar_imagem_enunciado",
                side_effect=anexar_imagem,
            ) as anexar,
        ):
            abrir_pdf.return_value.__enter__.return_value[
                17
            ].rect = SimpleNamespace(
                x0=0, y0=0, width=600, height=800
            )

            resultado = recuperar_questao_2017(
                plano={
                    "numero_questao": 11,
                    "tipo_questao": "objetiva",
                    "pagina_inicial": 18,
                    "pagina_final_candidata": 18,
                    "multiplas_paginas": False,
                },
                caminho_pdf="prova.pdf",
                arquivo_origem="prova.pdf",
                executavel_tesseract="tesseract-simulado",
                pasta_saida="imagens",
            )

        texto = resultado["texto"]

        self.assertNotIn(
            "dimensões data de aquisição",
            texto,
        )
        self.assertIn(
            "Com base nas regras de mapeamento",
            texto,
        )
        self.assertIn("I. No Esquema Lógico", texto)
        self.assertIn("II. No Esquema Lógico", texto)
        self.assertIn("III. No Esquema Lógico", texto)

        self.assertEqual(
            [a["texto"] for a in resultado["alternativas"]],
            [
                "I, apenas.",
                "II, apenas.",
                "I e III, apenas.",
                "II e III, apenas.",
                "I, II e III.",
            ],
        )

        self.assertEqual(
            resultado["imagens_enunciado"],
            ["imagens/questao_11_der.png"],
        )
        self.assertEqual(resultado["origem"]["pagina"], 18)

        anexar.assert_called_once()
        argumentos = anexar.call_args.kwargs
        self.assertEqual(
            argumentos["nome_arquivo"],
            "questao_11_der.png",
        )

    def test_objetiva_12_corrige_numerais_e_alternativas(self):
        from extractor.gerar_questoes_2017 import (
            recuperar_questao_2017,
        )

        questao = {
            "origem": {"pagina": 19},
            "texto": (
                "A TI Verde está associada à utilização "
                "eficiente dos recursos organizacionais.\n\n"
                "Disponível em: <http://www.sustentti.com.br>. "
                "Acesso em: 21 jul. 2017 (adaptado). "
                "A partir dessas informações e considerando "
                "o conceito de TI Verde, avalie as afirmações "
                "a seguir.\n\n"
                "| Um dos pilares da TI Verde é a busca de "
                "conscientização do usuário.\n\n"
                "|. Nalinha de eficiência energética estão "
                "os data centers verdes.\n\n"
                "Il. Um equívoco comum é considerar ações "
                "relativas ao lixo eletrônico."
            ),
            "alternativas": [
                {"letra": "A", "texto": "|, apenas."},
                {"letra": "B", "texto": "Il, apenas."},
                {"letra": "C", "texto": "| e Il, apenas."},
                {"letra": "D", "texto": "| e Ill, apenas."},
                {"letra": "E", "texto": ", le ll. 20..."},
            ],
        }

        with patch(
            f"{MODULO}.recuperar_questao_textual_ocr",
            return_value=questao,
        ):
            resultado = recuperar_questao_2017(
                plano={
                    "numero_questao": 12,
                    "tipo_questao": "objetiva",
                    "pagina_inicial": 19,
                    "pagina_final_candidata": 19,
                    "multiplas_paginas": False,
                },
                caminho_pdf="prova.pdf",
                arquivo_origem="prova.pdf",
                executavel_tesseract="tesseract-simulado",
                pasta_saida="imagens",
            )

        texto = resultado["texto"]

        self.assertIn(
            "(adaptado).\n\nA partir dessas informações",
            texto,
        )
        self.assertIn("I. Um dos pilares", texto)
        self.assertIn("II. Na linha de eficiência", texto)
        self.assertIn("III. Um equívoco comum", texto)

        self.assertNotIn("Nalinha", texto)
        self.assertNotIn("|. Nalinha", texto)

        alternativas_esperadas = [
            "I, apenas.",
            "III, apenas.",
            "I e II, apenas.",
            "II e III, apenas.",
            "I, II e III.",
        ]

        self.assertEqual(
            [a["texto"] for a in resultado["alternativas"]],
            alternativas_esperadas,
        )

        self.assertEqual(resultado["origem"]["pagina"], 19)

    def test_objetiva_13_recupera_figura_e_alternativas(self):
        from types import SimpleNamespace

        from extractor.gerar_questoes_2017 import (
            recuperar_questao_2017,
        )

        questao = {
            "origem": {"pagina": 20},
            "texto": (
                "Analise a figura a seguir.\n\n"
                "Coordenação administrativa e serviços de apoio "
                "Intranet de fluxo de trabalho colaborativo "
                "Vantagem competitiva.\n\n"
                "O'BRIEN, J. A.; MARAKAS, G. M. "
                "Administração de sistemas de informação.\n\n"
                "A partir da análise da figura, avalie as "
                "afirmações a seguir.\n\n"
                "|. Éapresentado um exemplo de como e onde "
                "as tecnologias da informação podem ser aplicadas.\n\n"
                "Il. É sugerido que um fluxo de trabalho "
                "colaborativo pode melhorar a comunicação.\n\n"
                "Ill. É sugerido que os portais de E-Commerce "
                "podem melhorar a economia de recursos.\n\n"
                "IV. É demonstrado que a vantagem competitiva "
                "é ampliada com o alinhamento da TI."
            ),
            "alternativas": [
                {"letra": "A", "texto": ", Ile Ill, apenas."},
                {"letra": "B", "texto": ", Ile IV, apenas."},
                {"letra": "C", "texto": "|, Ill e IV, apenas."},
                {"letra": "D", "texto": "|, He IV, apenas."},
                {"letra": "E", "texto": ", II, Ie IV. 20..."},
            ],
        }

        def anexar_imagem(**kwargs):
            resultado = kwargs["questao"]
            resultado["imagens_enunciado"] = [
                "imagens/questao_13_cadeia_valor.png"
            ]
            return resultado

        with (
            patch(
                f"{MODULO}.recuperar_questao_textual_ocr",
                return_value=questao,
            ),
            patch(f"{MODULO}.pymupdf.open") as abrir_pdf,
            patch(
                f"{MODULO}.anexar_imagem_enunciado",
                side_effect=anexar_imagem,
            ) as anexar,
        ):
            abrir_pdf.return_value.__enter__.return_value[
                19
            ].rect = SimpleNamespace(
                x0=0, y0=0, width=600, height=800
            )

            resultado = recuperar_questao_2017(
                plano={
                    "numero_questao": 13,
                    "tipo_questao": "objetiva",
                    "pagina_inicial": 20,
                    "pagina_final_candidata": 20,
                    "multiplas_paginas": False,
                },
                caminho_pdf="prova.pdf",
                arquivo_origem="prova.pdf",
                executavel_tesseract="tesseract-simulado",
                pasta_saida="imagens",
            )

        texto = resultado["texto"]

        self.assertNotIn(
            "Coordenação administrativa e serviços de apoio",
            texto,
        )
        self.assertIn(
            "O'BRIEN, J. A.; MARAKAS, G. M.",
            texto,
        )
        self.assertIn("I. É apresentado um exemplo", texto)
        self.assertIn("II. É sugerido que um fluxo", texto)
        self.assertIn("III. É sugerido que os portais", texto)
        self.assertIn("IV. É demonstrado", texto)

        self.assertEqual(
            [a["texto"] for a in resultado["alternativas"]],
            [
                "I, II e III, apenas.",
                "I, II e IV, apenas.",
                "I, III e IV, apenas.",
                "II, III e IV, apenas.",
                "I, II, III e IV.",
            ],
        )

        self.assertEqual(
            resultado["imagens_enunciado"],
            ["imagens/questao_13_cadeia_valor.png"],
        )
        self.assertEqual(resultado["origem"]["pagina"], 20)

        anexar.assert_called_once()
        argumentos = anexar.call_args.kwargs

        self.assertEqual(
            argumentos["nome_arquivo"],
            "questao_13_cadeia_valor.png",
        )

        recorte_esperado = (42.0, 128.0, 576.0, 348.0)
        recorte_obtido = argumentos["recorte"]

        for obtido, esperado in zip(
            recorte_obtido,
            recorte_esperado,
        ):
            self.assertAlmostEqual(
                obtido,
                esperado,
                places=6,
            )


if __name__ == "__main__":
    unittest.main()
