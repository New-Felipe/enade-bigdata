"""Testes unitarios das correcoes textuais do ENADE 2021 (fixtures sinteticas)."""

import unittest

from extractor.gerar_questoes import (
    corrigir_discursiva_01_2021,
    corrigir_objetiva_01_2021,
    corrigir_objetiva_04_2021,
    corrigir_objetiva_09_2021,
    corrigir_objetiva_32_2021,
)


def _alternativas(textos):
    return [
        {"letra": letra, "texto": texto}
        for letra, texto in zip("ABCDE", textos)
    ]


class TestCorrecoes2021(unittest.TestCase):

    def test_corrigir_objetiva_01_2021(self):
        questao = {
            "tipo_questao": "objetiva",
            "numero_questao": 1,
            "origem": {"pagina": 5},
            "texto": (
                "Para que ati ngissem a esti mati va com difi culdade e "
                "qualifi ca\u00e7\u00e3o, pode-se afi rmar o perfil "
                "demogr\u00e1fi co e a efi c\u00e1cia das pol\u00edti cas."
            ),
            "alternativas": _alternativas([
                "Alternativa repeti ndo-se no texto.",
                "Alternativa sobre confl itos sociais.",
                "Alternativa C.",
                "Alternativa D.",
                "Alternativa E.",
            ]),
        }

        corrigida = corrigir_objetiva_01_2021(questao)

        self.assertIn("atingissem a estimativa com dificuldade", corrigida["texto"])
        self.assertIn("qualifica\u00e7\u00e3o, pode-se afirmar", corrigida["texto"])
        self.assertIn("demogr\u00e1fico e a efic\u00e1cia das pol\u00edticas", corrigida["texto"])
        self.assertEqual(
            corrigida["alternativas"][0]["texto"],
            "Alternativa repetindo-se no texto.",
        )
        self.assertEqual(
            corrigida["alternativas"][1]["texto"],
            "Alternativa sobre conflitos sociais.",
        )

    def test_corrigir_objetiva_01_2021_rejeita_questao_ou_trecho_inesperado(self):
        with self.assertRaises(ValueError):
            corrigir_objetiva_01_2021({
                "tipo_questao": "objetiva",
                "numero_questao": 2,
                "origem": {"pagina": 5},
                "texto": "Texto qualquer.",
                "alternativas": _alternativas(["A", "B", "C", "D", "E"]),
            })

        with self.assertRaises(ValueError):
            corrigir_objetiva_01_2021({
                "tipo_questao": "objetiva",
                "numero_questao": 1,
                "origem": {"pagina": 5},
                "texto": "Sem os erros esperados.",
                "alternativas": _alternativas(["A", "B", "C", "D", "E"]),
            })

    def test_corrigir_objetiva_04_2021(self):
        questao = {
            "tipo_questao": "objetiva",
            "numero_questao": 4,
            "origem": {"pagina": 9},
            "texto": (
                "Os aplicati vos re\u00fanem profi ssionais sem benef\u00ed cios "
                "na ati vidade. Alguns afi rmaram os moti vos pelos quais "
                "fi cam sem v\u00ednculo empregat\u00ed cio na Gig Economy , "
                "\u2015\npelas mudan\u00e7as atuais."
            ),
            "alternativas": _alternativas([
                "A II \u00e9 uma justifi cativa correta.",
                "A II n\u00e3o \u00e9 uma justifi cativa correta.",
                "Alternativa C.",
                "Alternativa D.",
                "Alternativa E.",
            ]),
        }

        corrigida = corrigir_objetiva_04_2021(questao)

        self.assertIn("aplicativos re\u00fanem profissionais sem benef\u00edcios", corrigida["texto"])
        self.assertIn("Gig Economy, \u2015 pelas mudan\u00e7as", corrigida["texto"])
        self.assertIn("justificativa correta", corrigida["alternativas"][0]["texto"])
        self.assertIn("justificativa correta", corrigida["alternativas"][1]["texto"])

    def test_corrigir_objetiva_04_2021_rejeita_ocorrencia_incorreta(self):
        with self.assertRaises(ValueError):
            corrigir_objetiva_04_2021({
                "tipo_questao": "objetiva",
                "numero_questao": 4,
                "origem": {"pagina": 9},
                "texto": "Texto sem ocorrencias esperadas.",
                "alternativas": _alternativas(["A", "B", "C", "D", "E"]),
            })

    def test_corrigir_objetiva_09_2021(self):
        questao = {
            "tipo_questao": "objetiva",
            "numero_questao": 9,
            "origem": {"pagina": 17},
            "texto": "Classe Automotivo e subclasse Automo\u019fvo no diagrama.",
            "alternativas": _alternativas(["A", "B", "C", "D", "E"]),
        }

        corrigida = corrigir_objetiva_09_2021(questao)

        self.assertEqual(
            corrigida["texto"],
            "Classe Automotivo e subclasse Automotivo no diagrama.",
        )

    def test_corrigir_objetiva_09_2021_rejeita_pagina_ou_ocorrencia_inesperada(self):
        with self.assertRaises(ValueError):
            corrigir_objetiva_09_2021({
                "tipo_questao": "objetiva",
                "numero_questao": 9,
                "origem": {"pagina": 18},
                "texto": "Automotivo e Automo\u019fvo",
                "alternativas": _alternativas(["A", "B", "C", "D", "E"]),
            })

        with self.assertRaises(ValueError):
            corrigir_objetiva_09_2021({
                "tipo_questao": "objetiva",
                "numero_questao": 9,
                "origem": {"pagina": 17},
                "texto": "Apenas Automo\u019fvo sem segunda ocorrencia.",
                "alternativas": _alternativas(["A", "B", "C", "D", "E"]),
            })

    def test_corrigir_objetiva_32_2021(self):
        questao = {
            "tipo_questao": "objetiva",
            "numero_questao": 32,
            "origem": {"pagina": 35},
            "texto": (
                "Chama veri\ufb01carTodos(), depois de\ufb01nirVaga(), "
                "novamente de\ufb01nirVaga() e retorna vaga de\ufb01nida."
            ),
            "alternativas": _alternativas(["A", "B", "C", "D", "E"]),
        }

        corrigida = corrigir_objetiva_32_2021(questao)

        self.assertNotIn("\ufb01", corrigida["texto"])
        self.assertIn("verificarTodos()", corrigida["texto"])
        self.assertEqual(corrigida["texto"].count("definirVaga()"), 2)
        self.assertIn("vaga definida", corrigida["texto"])

    def test_corrigir_objetiva_32_2021_rejeita_ligatura_extra(self):
        with self.assertRaises(ValueError):
            corrigir_objetiva_32_2021({
                "tipo_questao": "objetiva",
                "numero_questao": 32,
                "origem": {"pagina": 35},
                "texto": (
                    "veri\ufb01carTodos() de\ufb01nirVaga() de\ufb01nirVaga() "
                    "vaga de\ufb01nida \ufb01nal"
                ),
                "alternativas": _alternativas(["A", "B", "C", "D", "E"]),
            })

    def test_corrigir_discursiva_01_2021(self):
        questao = {
            "tipo_questao": "discursiva",
            "numero_questao": 1,
            "origem": {
                "pagina": 2,
                "arquivo": "enade_2021_sistemas_de_informacao_prova.pdf",
            },
            "texto": (
                "tEXtO i\n"
                "Para discuti r e justifi car ati vidades semi\u00f3ti cas "
                "remeti dos a semioti za\u00e7\u00e3o que questi ona temas "
                "debati dos no Cap\u00edtulo i.\n"
                "tEXtO ii\n"
                "Coleti vos sem disti n\u00e7\u00e3o de ati vidade cient\u00ed fi ca, "
                "ati vidades educati vas para garanti r express\u00e3o art\u00ed stica. "
                "direito, arte e liberdade."
            ),
        }

        corrigida = corrigir_discursiva_01_2021(questao)

        self.assertIn("TEXTO I", corrigida["texto"])
        self.assertIn("TEXTO II", corrigida["texto"])
        self.assertIn("discutir e justificar atividades semi\u00f3ticas", corrigida["texto"])
        self.assertIn("Cap\u00edtulo I.", corrigida["texto"])
        self.assertIn("Direito, arte e liberdade.", corrigida["texto"])

    def test_corrigir_discursiva_01_2021_rejeita_origem_incorreta(self):
        with self.assertRaises(ValueError):
            corrigir_discursiva_01_2021({
                "tipo_questao": "discursiva",
                "numero_questao": 1,
                "origem": {"pagina": 2, "arquivo": "outro.pdf"},
                "texto": "tEXtO i",
            })


if __name__ == "__main__":
    unittest.main()
