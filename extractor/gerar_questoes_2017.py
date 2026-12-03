"""Gera JSONs intermediarios da prova ENADE 2017."""
from functools import partial
from pathlib import Path
from extractor.extractor import extrair_paginas

import pymupdf

from extractor.recuperacao_imagens_enunciado import (
    anexar_imagem_enunciado,
)

from extractor.recuperacao_alternativas_visuais import (
    recuperar_alternativas_visuais_duas_colunas,
)
from extractor.recuperacao_discursivas_2017 import (
    recuperar_discursiva_01_2017,
    recuperar_discursiva_02_2017,
    recuperar_discursiva_03_2017,
    recuperar_discursiva_04_2017,
    recuperar_discursiva_05_2017,
)
from extractor.gerador_json import salvar_questoes_json
from extractor.recuperacao_objetivas_especiais_2017 import (
    recuperar_questao_04_2017,
    recuperar_questao_21_2017,
)
from extractor.recuperacao_questao_imagem import (
    recuperar_questao_com_imagem_incorporada,
)
from extractor.recuperacao_questao_textual_ocr import (
    recuperar_questao_textual_ocr,
)
from extractor.recuperacao_questao_16_2017 import (
    recuperar_questao_16_2017,
)
from extractor.revisoes_manuais_2017 import (
    revisar_alternativas_2017,
    revisar_enunciado_2017,
)
from extractor.segmenter import (
    extrair_questoes_planejadas,
    mapear_questoes_prova,
    planejar_extracao_questoes,
)

PDF = Path(
    "data/raw/enade/2017/sistemas_de_informacao/"
    "enade_2017_sistemas_de_informacao_prova.pdf"
)

BASE = Path(
    "data/processed/enade/2017/sistemas_de_informacao"
)

SAIDA = BASE / "questoes"
IMAGENS = SAIDA / "imagens"

def recuperar_questao_2017(
    plano,
    caminho_pdf,
    arquivo_origem,
    executavel_tesseract,
    pasta_saida,
):
    """Seleciona a recuperacao adequada para as questoes de 2017."""

    if (
        plano["tipo_questao"] == "discursiva"
        and plano["numero_questao"] == 1
    ):
        return recuperar_discursiva_01_2017(
            plano=plano,
            caminho_pdf=caminho_pdf,
            arquivo_origem=arquivo_origem,
            executavel_tesseract=executavel_tesseract,
            pasta_saida=pasta_saida,
        )

    if (
        plano["tipo_questao"] == "discursiva"
        and plano["numero_questao"] == 2
    ):
        return recuperar_discursiva_02_2017(
            plano=plano,
            caminho_pdf=caminho_pdf,
            arquivo_origem=arquivo_origem,
            executavel_tesseract=executavel_tesseract,
            pasta_saida=pasta_saida,
        )

    if (
        plano["tipo_questao"] == "discursiva"
        and plano["numero_questao"] == 3
    ):
        return recuperar_discursiva_03_2017(
            plano=plano,
            caminho_pdf=caminho_pdf,
            arquivo_origem=arquivo_origem,
            executavel_tesseract=executavel_tesseract,
            pasta_saida=pasta_saida,
        )

    if (
        plano["tipo_questao"] == "discursiva"
        and plano["numero_questao"] == 4
    ):
        return recuperar_discursiva_04_2017(
            plano=plano,
            caminho_pdf=caminho_pdf,
            arquivo_origem=arquivo_origem,
            executavel_tesseract=executavel_tesseract,
            pasta_saida=pasta_saida,
        )
    if (
        plano["tipo_questao"] == "discursiva"
        and plano["numero_questao"] == 5
    ):
        return recuperar_discursiva_05_2017(
            plano=plano,
            caminho_pdf=caminho_pdf,
            arquivo_origem=arquivo_origem,
            executavel_tesseract=executavel_tesseract,
            pasta_saida=pasta_saida,
        )
    if plano["tipo_questao"] != "objetiva":
        raise ValueError(
            "Recuperacao OCR de discursivas ainda nao implementada."
        )
    numero = plano["numero_questao"]
    if numero == 21:
        # A questao 21 continua na pagina 27, antes da questao 22.
        # Ajusta apenas uma copia do plano original.
        plano_21 = dict(plano)
        plano_21["pagina_final_candidata"] = 27
        plano_21["multiplas_paginas"] = True
        return recuperar_questao_21_2017(
            plano=plano_21,
            caminho_pdf=caminho_pdf,
            arquivo_origem=arquivo_origem,
            executavel_tesseract=executavel_tesseract,
            pasta_saida=pasta_saida,
        )
    if numero == 4:
        questao = recuperar_questao_04_2017(
            caminho_pdf=caminho_pdf,
            executavel_tesseract=executavel_tesseract,
            pasta_saida=pasta_saida,
        )
    elif numero in (5, 8):
        questao = recuperar_questao_com_imagem_incorporada(
            plano=plano,
            caminho_pdf=caminho_pdf,
            arquivo_origem=arquivo_origem,
            executavel_tesseract=executavel_tesseract,
            pasta_saida=pasta_saida,
            altura_ultima=25,
        )
    elif numero == 16:
        questao = recuperar_questao_16_2017(
            plano=plano,
            caminho_pdf=caminho_pdf,
            arquivo_origem=arquivo_origem,
            executavel_tesseract=executavel_tesseract,
        )
    else:
        plano_ocr = plano
        altura_ultima = 25
        if numero == 35:
            # A ultima objetiva termina na pagina 35.
            # O planejamento original nao deve ser alterado.
            plano_ocr = dict(plano)
            plano_ocr["pagina_final_candidata"] = 35
            plano_ocr["multiplas_paginas"] = False
            altura_ultima = 60
        questao = recuperar_questao_textual_ocr(
            plano=plano_ocr,
            caminho_pdf=caminho_pdf,
            arquivo_origem=arquivo_origem,
            executavel_tesseract=executavel_tesseract,
            altura_ultima=altura_ultima,
        )

    if numero == 1:
        if questao["origem"]["pagina"] != 5:
            raise ValueError(
                "Pagina inesperada para a objetiva 01."
            )

        with pymupdf.open(caminho_pdf) as documento:
            pagina = documento[4]
            limites = pagina.rect

            recorte = (
                limites.x0 + limites.width * 0.025,
                limites.y0 + limites.height * 0.165,
                limites.x0 + limites.width * 0.98,
                limites.y0 + limites.height * 0.69,
            )

        questao = anexar_imagem_enunciado(
            questao=questao,
            caminho_pdf=caminho_pdf,
            pasta_saida=pasta_saida,
            recorte=recorte,
            nome_arquivo="questao_01_graficos.png",
        )

        alternativas = questao["alternativas"]

        if [a["letra"] for a in alternativas] != list("ABCDE"):
            raise ValueError(
                "Alternativas inesperadas na objetiva 01."
            )

        texto_original = (
            "O percentual de participação do Reino Unido com "
            "o bloco econômico em 2014 foi de 17,8%, o que o "
            "rnlnacnii antro Ac anatra mmainarac nartfirinantac"
        )

        texto_corrigido = (
            "O percentual de participação do Reino Unido com "
            "o bloco econômico em 2014 foi de 17,8%, o que o "
            "colocou entre os quatro maiores participantes."
        )

        if alternativas[4].get("texto") != texto_original:
            raise ValueError(
                "Texto da alternativa E mudou. "
                "Revisar o OCR antes de corrigir."
            )

        alternativas[4]["texto"] = texto_corrigido

        texto = questao["texto"]

        inicio_graficos = "Contribui\u00e7\u00f5es para a UE"
        fim_graficos = "Dispon\u00edvel em:"

        if (
            texto.count(inicio_graficos) != 1
            or texto.count(fim_graficos) != 1
        ):
            raise ValueError(
                "Limites dos graficos da objetiva 01 "
                "nao identificados."
            )

        inicio = texto.index(inicio_graficos)
        fim = texto.index(fim_graficos)

        if inicio >= fim:
            raise ValueError(
                "Limites dos graficos em ordem inesperada."
            )

        questao["texto"] = (
            texto[:inicio].rstrip()
            + "\n\n"
            + texto[fim:].lstrip()
        )

        referencia_incorreta = "http://Auww.g1.globo.com"
        referencia_correta = "http://www.g1.globo.com"

        if questao["texto"].count(referencia_incorreta) != 1:
            raise ValueError(
                "Referencia da objetiva 01 mudou. "
                "Revisar antes de corrigir."
            )

        questao["texto"] = questao["texto"].replace(
            referencia_incorreta,
            referencia_correta,
            1,
        )


    if numero == 2:
        if questao["origem"]["pagina"] != 6:
            raise ValueError(
                "Pagina inesperada para a objetiva 02."
            )

        texto = questao["texto"]

        if "|. Os principais desafios" not in texto:
            raise ValueError(
                "Marcador I da objetiva 02 mudou."
            )

        if "IH. As políticas públicas" not in texto:
            raise ValueError(
                "Marcador II da objetiva 02 mudou."
            )

        if "HI. A maioria das propriedades" not in texto:
            raise ValueError(
                "Marcador III da objetiva 02 mudou."
            )

        if (
            "Disponível em: <http://www.fao.org>. "
            "Acesso em: 29 ago. 2017 (adaptado). "
            "Considerando as informações apresentadas no texto, "
            "avalie as afirmações a seguir."
        ) not in texto:
            raise ValueError(
                "Trecho central da objetiva 02 mudou."
            )

        questao["texto"] = texto.replace(
            "Disponível em: <http://www.fao.org>. "
            "Acesso em: 29 ago. 2017 (adaptado). "
            "Considerando as informações apresentadas no texto, "
            "avalie as afirmações a seguir.",
            "Disponível em: <http://www.fao.org>. "
            "Acesso em: 29 ago. 2017 (adaptado).\n\n"
            "Considerando as informações apresentadas no texto, "
            "avalie as afirmações a seguir.",
            1,
        )

        questao["texto"] = questao["texto"].replace(
            "|. Os principais desafios",
            "I. Os principais desafios",
            1,
        )
        questao["texto"] = questao["texto"].replace(
            "IH. As políticas públicas",
            "II. As políticas públicas",
            1,
        )
        questao["texto"] = questao["texto"].replace(
            "HI. A maioria das propriedades",
            "III. A maioria das propriedades",
            1,
        )

        trecho_incorreto = (
            "à segurança alimentar, a sustentabilidade ambiental "
            "e à capacidade produtiva."
        )
        trecho_corrigido = (
            "à segurança alimentar, à sustentabilidade ambiental "
            "e à capacidade produtiva."
        )

        if questao["texto"].count(trecho_incorreto) != 1:
            raise ValueError(
                "Trecho da objetiva 02 mudou. "
                "Revisar antes de corrigir."
            )

        questao["texto"] = questao["texto"].replace(
            trecho_incorreto,
            trecho_corrigido,
            1,
        )

        alternativas = questao["alternativas"]

        if [a["letra"] for a in alternativas] != list("ABCDE"):
            raise ValueError(
                "Alternativas inesperadas na objetiva 02."
            )

        esperadas_ocr = [
            "|, apenas.",
            "Il, apenas.",
            "| e Il, apenas.",
            "| e Ill, apenas.",
            ", le ll. 20...",
        ]

        atuais = [
            alternativa.get("texto")
            for alternativa in alternativas
        ]

        if atuais != esperadas_ocr:
            raise ValueError(
                "Alternativas da objetiva 02 mudaram. "
                "Revisar antes de corrigir."
            )

        corrigidas = [
            "I, apenas.",
            "III, apenas.",
            "I e II, apenas.",
            "II e III, apenas.",
            "I, II e III.",
        ]

        for alternativa, texto_corrigido in zip(
            alternativas,
            corrigidas,
        ):
            alternativa["texto"] = texto_corrigido

    if numero == 3:
        if questao["origem"]["pagina"] != 7:
            raise ValueError(
                "Pagina inesperada para a objetiva 03."
            )

        # Preservar a tabela original como imagem.
        with pymupdf.open(caminho_pdf) as documento:
            pagina = documento[6]
            limites = pagina.rect

            recorte = (
                limites.x0 + limites.width * 0.11,
                limites.y0 + limites.height * 0.26,
                limites.x0 + limites.width * 0.89,
                limites.y0 + limites.height * 0.60,
            )

        questao = anexar_imagem_enunciado(
            questao=questao,
            caminho_pdf=caminho_pdf,
            pasta_saida=pasta_saida,
            recorte=recorte,
            nome_arquivo="questao_03_tabela.png",
        )

        # Remover a tabela desorganizada produzida pelo OCR.
        texto = questao["texto"]

        inicio_tabela = "Potência Tempo de uso"
        fim_tabela = (
            "Disponível em: "
            "<https://www.educandoseubolso.blog.br>."
        )

        if (
            texto.count(inicio_tabela) != 1
            or texto.count(fim_tabela) != 1
        ):
            raise ValueError(
                "Limites da tabela da objetiva 03 "
                "nao identificados."
            )

        inicio = texto.index(inicio_tabela)
        fim = texto.index(fim_tabela)

        if inicio >= fim:
            raise ValueError(
                "Limites da tabela em ordem inesperada."
            )

        texto = (
            texto[:inicio].rstrip()
            + "\n\n"
            + texto[fim:].lstrip()
        )

        # Separar a referencia da tabela do restante da pergunta.
        trecho_original = (
            "Acesso em: 17 jul. 2017 (adaptado). "
            "Considerando as informações do texto"
        )
        trecho_corrigido = (
            "Acesso em: 17 jul. 2017 (adaptado).\n\n"
            "Considerando as informações do texto"
        )

        if texto.count(trecho_original) != 1:
            raise ValueError(
                "Referencia da objetiva 03 mudou."
            )

        texto = texto.replace(
            trecho_original,
            trecho_corrigido,
            1,
        )

        # Corrigir os numerais romanos das afirmacoes.
        marcadores = [
            (
                "|. Em bandeira amarela",
                "I. Em bandeira amarela",
            ),
            (
                "Il. Deixar um carregador",
                "II. Deixar um carregador",
            ),
            (
                "Ill. Em bandeira verde",
                "III. Em bandeira verde",
            ),
        ]

        for original, corrigido in marcadores:
            if texto.count(original) != 1:
                raise ValueError(
                    "Marcador da objetiva 03 mudou: "
                    + original
                )

            texto = texto.replace(
                original,
                corrigido,
                1,
            )

        questao["texto"] = texto

        # Corrigir as cinco alternativas com base no PDF.
        alternativas = questao["alternativas"]

        if [a["letra"] for a in alternativas] != list("ABCDE"):
            raise ValueError(
                "Alternativas inesperadas na objetiva 03."
            )

        alternativas_ocr = [
            "||, apenas.",
            "Il, apenas.",
            "| e Il, apenas.",
            "| e III, apenas.",
            ", le ll.",
        ]

        alternativas_corrigidas = [
            "II, apenas.",
            "III, apenas.",
            "I e II, apenas.",
            "I e III, apenas.",
            "I, II e III.",
        ]

        textos_atuais = [
            alternativa.get("texto")
            for alternativa in alternativas
        ]

        if textos_atuais != alternativas_ocr:
            raise ValueError(
                "Alternativas da objetiva 03 mudaram. "
                "Revisar antes de corrigir."
            )

        for alternativa, texto_corrigido in zip(
            alternativas,
            alternativas_corrigidas,
        ):
            alternativa["texto"] = texto_corrigido

    if numero == 6:
        if questao["origem"]["pagina"] != 10:
            raise ValueError(
                "Pagina inesperada para a objetiva 06."
            )

        alternativas = questao["alternativas"]

        if [a["letra"] for a in alternativas] != list("ABCDE"):
            raise ValueError(
                "Alternativas inesperadas na objetiva 06."
            )

        texto_original = (
            "a crescente onda de xenofobia que vem se "
            "destacando no Brasil evidencia que o preconceito "
            "e a rejeição por parte dos brasileiros em relação "
            "aos imigrantes haitianos é pautada pela discriminação"
        )

        texto_corrigido = (
            texto_original + " social e pelo racismo."
        )

        if alternativas[4].get("texto") != texto_original:
            raise ValueError(
                "Alternativa E da objetiva 06 mudou. "
                "Revisar o OCR antes de corrigir."
            )

        alternativas[4]["texto"] = texto_corrigido

    if numero == 7:
        if questao["origem"]["pagina"] != 11:
            raise ValueError(
                "Pagina inesperada para a objetiva 07."
            )

        alternativas = questao["alternativas"]

        if [a["letra"] for a in alternativas] != list("ABCDE"):
            raise ValueError(
                "Alternativas inesperadas na objetiva 07."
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

        if alternativas[4].get("texto") != texto_original:
            raise ValueError(
                "Alternativa E da objetiva 07 mudou. "
                "Revisar o OCR antes de corrigir."
            )

        alternativas[4]["texto"] = texto_corrigido

    if numero == 8:
        if questao["origem"]["pagina"] != 12:
            raise ValueError(
                "Pagina inesperada para a objetiva 08."
            )

        alternativas = questao["alternativas"]

        if [a["letra"] for a in alternativas] != list("ABCDE"):
            raise ValueError(
                "Alternativas inesperadas na objetiva 08."
            )

        texto = questao["texto"]

        trecho_original = (
            "para O estabelecimento de parcerias"
        )
        trecho_corrigido = (
            "para o estabelecimento de parcerias"
        )

        if texto.count(trecho_original) != 1:
            raise ValueError(
                "Trecho do enunciado da objetiva 08 mudou. "
                "Revisar antes de corrigir."
            )

        texto = texto.replace(
            trecho_original,
            trecho_corrigido,
            1,
        )

        marcadores = [
            (
                "|. O capital humano deve ser capacitado",
                "I. O capital humano deve ser capacitado",
            ),
            (
                "Il. A padronização cultural dinamiza",
                "II. A padronização cultural dinamiza",
            ),
            (
                "Il. Os países devem incentivar políticas",
                "III. Os países devem incentivar políticas",
            ),
        ]

        for original, corrigido in marcadores:
            if texto.count(original) != 1:
                raise ValueError(
                    "Marcador da objetiva 08 mudou: "
                    + original
                )

            texto = texto.replace(
                original,
                corrigido,
                1,
            )

        questao["texto"] = texto

        alternativas_ocr = [
            "||, apenas.",
            "Il, apenas.",
            "| e Il, apenas.",
            "| e III, apenas.",
            ", le ll.",
        ]

        alternativas_corrigidas = [
            "II, apenas.",
            "III, apenas.",
            "I e II, apenas.",
            "I e III, apenas.",
            "I, II e III.",
        ]

        textos_atuais = [
            alternativa.get("texto")
            for alternativa in alternativas
        ]

        if textos_atuais != alternativas_ocr:
            raise ValueError(
                "Alternativas da objetiva 08 mudaram. "
                "Revisar antes de corrigir."
            )

        for alternativa, texto_corrigido in zip(
            alternativas,
            alternativas_corrigidas,
        ):
            alternativa["texto"] = texto_corrigido

    if numero == 9:
        if questao["origem"]["pagina"] != 17:
            raise ValueError(
                "Pagina inesperada para a objetiva 09."
            )

        texto = questao["texto"]

        marcadores = [
            (
                "Il. Regra de negócio: entregar",
                "I. Regra de negócio: entregar",
            ),
            (
                "Il. Regra de negócio: aplicar",
                "II. Regra de negócio: aplicar",
            ),
            (
                "Il. Regra de negócio: aceitar",
                "III. Regra de negócio: aceitar",
            ),
        ]

        for original, corrigido in marcadores:
            if texto.count(original) != 1:
                raise ValueError(
                    "Marcador da objetiva 09 mudou: "
                    + original
                )

            texto = texto.replace(
                original,
                corrigido,
                1,
            )

        questao["texto"] = texto

        alternativas = questao["alternativas"]

        if [a["letra"] for a in alternativas] != list("ABCDE"):
            raise ValueError(
                "Alternativas inesperadas na objetiva 09."
            )

        alternativas_ocr = [
            "el.",
            "le Il.",
            "lle Iv.",
            ", Ile Iv.",
            ", Ile IV.",
        ]

        alternativas_corrigidas = [
            "I e II.",
            "II e III.",
            "III e IV.",
            "I, II e IV.",
            "I, III e IV.",
        ]

        textos_atuais = [
            alternativa.get("texto")
            for alternativa in alternativas
        ]

        if textos_atuais != alternativas_ocr:
            raise ValueError(
                "Alternativas da objetiva 09 mudaram. "
                "Revisar antes de corrigir."
            )

        for alternativa, texto_corrigido in zip(
            alternativas,
            alternativas_corrigidas,
        ):
            alternativa["texto"] = texto_corrigido

    if numero == 10:
        if questao["origem"]["pagina"] != 17:
            raise ValueError(
                "Pagina inesperada para a objetiva 10."
            )

        texto = questao["texto"]

        correcoes = [
            (
                "a seguir. Il. Osriscos",
                "a seguir.\n\nI. Os riscos",
            ),
            (
                "probabilidade entre O e 100%",
                "probabilidade entre 0 e 100%",
            ),
            (
                "Il. O impacto do risco",
                "II. O impacto do risco",
            ),
            (
                "Il. Devem ser desconsiderados",
                "III. Devem ser desconsiderados",
            ),
        ]

        for original, corrigido in correcoes:
            if texto.count(original) != 1:
                raise ValueError(
                    "Trecho da objetiva 10 mudou: "
                    + original
                )

            texto = texto.replace(
                original,
                corrigido,
                1,
            )

        questao["texto"] = texto

        alternativas = questao["alternativas"]

        if [a["letra"] for a in alternativas] != list("ABCDE"):
            raise ValueError(
                "Alternativas inesperadas na objetiva 10."
            )

        alternativas_ocr = [
            "Je II.",
            "Je lv.",
            "le IV.",
            ", le ll.",
            "II, le IV.",
        ]

        alternativas_corrigidas = [
            "I e III.",
            "I e IV.",
            "II e IV.",
            "I, II e III.",
            "II, III e IV.",
        ]

        textos_atuais = [
            alternativa.get("texto")
            for alternativa in alternativas
        ]

        if textos_atuais != alternativas_ocr:
            raise ValueError(
                "Alternativas da objetiva 10 mudaram. "
                "Revisar antes de corrigir."
            )

        for alternativa, texto_corrigido in zip(
            alternativas,
            alternativas_corrigidas,
        ):
            alternativa["texto"] = texto_corrigido

    if numero == 11:
        if questao["origem"]["pagina"] != 18:
            raise ValueError(
                "Pagina inesperada para a objetiva 11."
            )

        with pymupdf.open(caminho_pdf) as documento:
            pagina = documento[17]
            limites = pagina.rect

            recorte = (
                limites.x0 + limites.width * 0.10,
                limites.y0 + limites.height * 0.22,
                limites.x0 + limites.width * 0.88,
                limites.y0 + limites.height * 0.565,
            )

        questao = anexar_imagem_enunciado(
            questao=questao,
            caminho_pdf=caminho_pdf,
            pasta_saida=pasta_saida,
            recorte=recorte,
            nome_arquivo="questao_11_der.png",
        )

        texto = questao["texto"]

        inicio_diagrama = "dimensões data de aquisição"
        fim_diagrama = "Com base nas regras de mapeamento"

        if (
            texto.count(inicio_diagrama) != 1
            or texto.count(fim_diagrama) != 1
        ):
            raise ValueError(
                "Limites do DER da objetiva 11 nao identificados."
            )

        inicio = texto.index(inicio_diagrama)
        fim = texto.index(fim_diagrama)

        if inicio >= fim:
            raise ValueError(
                "Limites do DER da objetiva 11 em ordem inesperada."
            )

        texto = (
            texto[:inicio].rstrip()
            + "\n\n"
            + texto[fim:].lstrip()
        )

        marcadores = [
            (
                "|. No Esquema Lógico Relacional, haverá uma tabela associativa",
                "I. No Esquema Lógico Relacional, haverá uma tabela associativa",
            ),
            (
                "Il. No Esquema Lógico Relacional, haverá uma tabela Artista",
                "II. No Esquema Lógico Relacional, haverá uma tabela Artista",
            ),
            (
                "HI. No Esquema Lógico Relacional, haverá, em função da generalização/especialização",
                "III. No Esquema Lógico Relacional, haverá, em função da generalização/especialização",
            ),
        ]

        for original, corrigido in marcadores:
            if texto.count(original) != 1:
                raise ValueError(
                    "Marcador da objetiva 11 mudou: "
                    + original
                )

            texto = texto.replace(
                original,
                corrigido,
                1,
            )

        questao["texto"] = texto

        alternativas = questao["alternativas"]

        if [a["letra"] for a in alternativas] != list("ABCDE"):
            raise ValueError(
                "Alternativas inesperadas na objetiva 11."
            )

        alternativas_ocr = [
            "|, apenas.",
            "||, apenas.",
            "| e III, apenas.",
            "| e Ill, apenas.",
            ", le ll.",
        ]

        alternativas_corrigidas = [
            "I, apenas.",
            "II, apenas.",
            "I e III, apenas.",
            "II e III, apenas.",
            "I, II e III.",
        ]

        textos_atuais = [
            alternativa.get("texto")
            for alternativa in alternativas
        ]

        if textos_atuais != alternativas_ocr:
            raise ValueError(
                "Alternativas da objetiva 11 mudaram. "
                "Revisar antes de corrigir."
            )

        for alternativa, texto_corrigido in zip(
            alternativas,
            alternativas_corrigidas,
        ):
            alternativa["texto"] = texto_corrigido

    if numero == 12:
        if questao["origem"]["pagina"] != 19:
            raise ValueError(
                "Pagina inesperada para a objetiva 12."
            )

        texto = questao["texto"]

        correcoes = [
            (
                "(adaptado). A partir dessas informações",
                "(adaptado).\n\nA partir dessas informações",
            ),
            (
                "| Um dos pilares da TI Verde",
                "I. Um dos pilares da TI Verde",
            ),
            (
                "|. Nalinha de eficiência energética",
                "II. Na linha de eficiência energética",
            ),
            (
                "Il. Um equívoco comum",
                "III. Um equívoco comum",
            ),
        ]

        for original, corrigido in correcoes:
            if texto.count(original) != 1:
                raise ValueError(
                    "Trecho da objetiva 12 mudou: "
                    + original
                )

            texto = texto.replace(
                original,
                corrigido,
                1,
            )

        questao["texto"] = texto

        alternativas = questao["alternativas"]

        if [a["letra"] for a in alternativas] != list("ABCDE"):
            raise ValueError(
                "Alternativas inesperadas na objetiva 12."
            )

        alternativas_ocr = [
            "|, apenas.",
            "Il, apenas.",
            "| e Il, apenas.",
            "| e Ill, apenas.",
            ", le ll. 20...",
        ]

        alternativas_corrigidas = [
            "I, apenas.",
            "III, apenas.",
            "I e II, apenas.",
            "II e III, apenas.",
            "I, II e III.",
        ]

        textos_atuais = [
            alternativa.get("texto")
            for alternativa in alternativas
        ]

        if textos_atuais != alternativas_ocr:
            raise ValueError(
                "Alternativas da objetiva 12 mudaram. "
                "Revisar antes de corrigir."
            )

        for alternativa, texto_corrigido in zip(
            alternativas,
            alternativas_corrigidas,
        ):
            alternativa["texto"] = texto_corrigido
    if numero == 13:
        if questao["origem"]["pagina"] != 20:
            raise ValueError(
                "Pagina inesperada para a objetiva 13."
            )

        with pymupdf.open(caminho_pdf) as documento:
            pagina = documento[19]
            limites = pagina.rect

            recorte = (
                limites.x0 + limites.width * 0.07,
                limites.y0 + limites.height * 0.16,
                limites.x0 + limites.width * 0.96,
                limites.y0 + limites.height * 0.435,
            )

        questao = anexar_imagem_enunciado(
            questao=questao,
            caminho_pdf=caminho_pdf,
            pasta_saida=pasta_saida,
            recorte=recorte,
            nome_arquivo="questao_13_cadeia_valor.png",
        )

        texto = questao["texto"]

        inicio_figura = (
            "Coordenação administrativa e serviços de apoio"
        )
        fim_figura = "O'BRIEN, J. A.; MARAKAS, G. M."

        if (
            texto.count(inicio_figura) != 1
            or texto.count(fim_figura) != 1
        ):
            raise ValueError(
                "Limites da figura da objetiva 13 nao identificados."
            )

        inicio = texto.index(inicio_figura)
        fim = texto.index(fim_figura)

        if inicio >= fim:
            raise ValueError(
                "Limites da figura da objetiva 13 em ordem inesperada."
            )

        texto = (
            texto[:inicio].rstrip()
            + "\n\n"
            + texto[fim:].lstrip()
        )

        marcadores = [
            (
                "|. Éapresentado um exemplo",
                "I. É apresentado um exemplo",
            ),
            (
                "Il. É sugerido que um fluxo",
                "II. É sugerido que um fluxo",
            ),
            (
                "Ill. É sugerido que os portais",
                "III. É sugerido que os portais",
            ),
        ]

        for original, corrigido in marcadores:
            if texto.count(original) != 1:
                raise ValueError(
                    "Marcador da objetiva 13 mudou: "
                    + original
                )

            texto = texto.replace(
                original,
                corrigido,
                1,
            )

        questao["texto"] = texto

        alternativas = questao["alternativas"]

        if [a["letra"] for a in alternativas] != list("ABCDE"):
            raise ValueError(
                "Alternativas inesperadas na objetiva 13."
            )

        alternativas_ocr = [
            ", Ile Ill, apenas.",
            ", Ile IV, apenas.",
            "|, Ill e IV, apenas.",
            "|, He IV, apenas.",
            ", II, Ie IV. 20...",
        ]

        textos_atuais = [
            alternativa.get("texto")
            for alternativa in alternativas
        ]

        if textos_atuais != alternativas_ocr:
            raise ValueError(
                "Alternativas da objetiva 13 mudaram. "
                "Revisar o OCR antes de corrigir."
            )

        alternativas_corrigidas = [
            "I, II e III, apenas.",
            "I, II e IV, apenas.",
            "I, III e IV, apenas.",
            "II, III e IV, apenas.",
            "I, II, III e IV.",
        ]

        for alternativa, texto_corrigido in zip(
            alternativas,
            alternativas_corrigidas,
        ):
            alternativa["texto"] = texto_corrigido


    if numero == 17:
        if questao["origem"]["pagina"] != 23:
            raise ValueError(
                "Pagina inesperada para a objetiva 17."
            )
        with pymupdf.open(caminho_pdf) as documento:
            pagina = documento[22]
            limites = pagina.rect
            recorte = (
                limites.x0 + limites.width * 0.12,
                limites.y0 + limites.height * 0.25,
                limites.x0 + limites.width * 0.94,
                limites.y0 + limites.height * 0.66,
            )
        questao = anexar_imagem_enunciado(
            questao=questao,
            caminho_pdf=caminho_pdf,
            pasta_saida=pasta_saida,
            recorte=recorte,
            nome_arquivo="questao_17_grafico_defeitos.png",
        )

        texto = questao["texto"]
        inicio_grafico = (
            "Frequ\u00eancia mensal de defeitos "
            "do aplicativo desenvolvido no projeto"
        )
        fim_grafico = (
            "Diante desse cen\u00e1rio, "
            "a equipe do projeto decidiu"
        )
        if (
            texto.count(inicio_grafico) != 1
            or texto.count(fim_grafico) != 1
        ):
            raise ValueError(
                "Limites do grafico da objetiva 17 "
                "nao identificados."
            )
        inicio = texto.index(inicio_grafico)
        fim = texto.index(fim_grafico)
        if inicio >= fim:
            raise ValueError(
                "Limites do grafico em ordem inesperada."
            )
        questao["texto"] = (
            texto[:inicio].rstrip()
            + "\n\n"
            + texto[fim:].lstrip()
        )

    if numero == 18:
        if questao["origem"]["pagina"] != 24:
            raise ValueError(
                "Pagina inesperada para a objetiva 18."
            )
        texto = questao["texto"]
        correcoes = [
            (
                "|. Customiza\u00e7\u00e3o \u00e9",
                "I. Customiza\u00e7\u00e3o \u00e9",
            ),
            (
                "Il. A parametriza\u00e7\u00e3o \u00e9",
                "II. A parametriza\u00e7\u00e3o \u00e9",
            ),
        ]
        for original, corrigido in correcoes:
            if texto.count(original) != 1:
                raise ValueError(
                    "Marcador da objetiva 18 mudou: "
                    + original
                )
            texto = texto.replace(original, corrigido, 1)
        questao["texto"] = texto
        alternativas = questao["alternativas"]
        if [a["letra"] for a in alternativas] != list("ABCDE"):
            raise ValueError(
                "Alternativas inesperadas na objetiva 18."
            )
        alternativas_ocr = [
            "As asser\u00e7\u00f5es le Il s\u00e3o proposi\u00e7\u00f5es verdadeiras e a || \u00e9 uma justificativa correta da |.",
            "As asser\u00e7\u00f5es le Il s\u00e3o proposi\u00e7\u00f5es verdadeiras, mas a II n\u00e3o \u00e9 uma justificativa correta da |.",
            "A asser\u00e7\u00e3o | \u00e9 uma proposi\u00e7\u00e3o verdadeira, e a ll \u00e9 uma proposi\u00e7\u00e3o falsa.",
            "A asser\u00e7\u00e3o | \u00e9 uma proposi\u00e7\u00e3o falsa, e a Il \u00e9 uma proposi\u00e7\u00e3o verdadeira.",
            "As asser\u00e7\u00f5es | e Il s\u00e3o proposi\u00e7\u00f5es falsas. |",
        ]
        alternativas_corrigidas = [
            "As asser\u00e7\u00f5es I e II s\u00e3o proposi\u00e7\u00f5es verdadeiras e a II \u00e9 uma justificativa correta da I.",
            "As asser\u00e7\u00f5es I e II s\u00e3o proposi\u00e7\u00f5es verdadeiras, mas a II n\u00e3o \u00e9 uma justificativa correta da I.",
            "A asser\u00e7\u00e3o I \u00e9 uma proposi\u00e7\u00e3o verdadeira, e a II \u00e9 uma proposi\u00e7\u00e3o falsa.",
            "A asser\u00e7\u00e3o I \u00e9 uma proposi\u00e7\u00e3o falsa, e a II \u00e9 uma proposi\u00e7\u00e3o verdadeira.",
            "As asser\u00e7\u00f5es I e II s\u00e3o proposi\u00e7\u00f5es falsas.",
        ]
        textos_atuais = [
            alternativa["texto"]
            for alternativa in alternativas
        ]
        if textos_atuais != alternativas_ocr:
            raise ValueError(
                "OCR das alternativas da objetiva 18 mudou. "
                "Revisar antes de corrigir."
            )
        for alternativa, texto_corrigido in zip(
            alternativas,
            alternativas_corrigidas,
        ):
            alternativa["texto"] = texto_corrigido

    if numero == 19:
        if questao["origem"]["pagina"] != 24:
            raise ValueError(
                "Pagina inesperada para a objetiva 19."
            )

        with pymupdf.open(caminho_pdf) as documento:
            pagina = documento[23]
            limites = pagina.rect

            recorte = (
                round(limites.x0 + limites.width * 0.49, 2),
                round(limites.y0 + limites.height * 0.44, 2),
                round(limites.x0 + limites.width * 0.95, 2),
                round(limites.y0 + limites.height * 0.64, 2),
            )

        questao = anexar_imagem_enunciado(
            questao=questao,
            caminho_pdf=caminho_pdf,
            pasta_saida=pasta_saida,
            recorte=recorte,
            nome_arquivo="questao_19_grafo.png",
        )


        texto = questao["texto"]
        inicio_descricao = (
            "A figura a seguir representa a possibilidade "
            "de voos"
        )
        fim_descricao = (
            "Com base nas informa\u00e7\u00f5es apresentadas"
        )
        if (
            texto.count(inicio_descricao) != 1
            or texto.count(fim_descricao) != 1
        ):
            raise ValueError(
                "Limites da descricao do grafo "
                "da objetiva 19 nao identificados."
            )
        inicio = texto.index(inicio_descricao)
        fim = texto.index(fim_descricao)
        trecho_ocr = texto[inicio:fim]
        if not all(
            trecho in trecho_ocr
            for trecho in (
                "Porto Alegre, Curitiba",
                "Gio de Janeiro",
                "Porto (Porto alegra",
            )
        ):
            raise ValueError(
                "OCR do grafo da objetiva 19 mudou. "
                "Revisar antes de corrigir."
            )
        descricao_corrigida = (
            "A figura a seguir representa a possibilidade "
            "de voos de uma companhia a\u00e9rea tal que "
            "V = {Porto Alegre, Curitiba, S\u00e3o Paulo, "
            "Rio de Janeiro e Bras\u00edlia}, representa "
            "o conjunto das capitais (v\u00e9rtices), e "
            "E = {{Porto Alegre, Curitiba}, "
            "{Curitiba, S\u00e3o Paulo}, "
            "{S\u00e3o Paulo, Rio de Janeiro}, "
            "{Porto Alegre, Rio de Janeiro}, "
            "{S\u00e3o Paulo, Bras\u00edlia}}, representa "
            "essas poss\u00edveis conex\u00f5es (arestas) "
            "entre as capitais."
        )
        questao["texto"] = (
            texto[:inicio].rstrip()
            + "\n\n"
            + descricao_corrigida
            + "\n\n"
            + texto[fim:].lstrip()
        )


        texto = questao["texto"]
        correcoes_afirmacoes_19 = [
            (
                "Il. S\u00e3o Paulo \u00e9 adjacente a Porto Alegre. "
                "Il. Porto Alegre possui val\u00eancia igual a 2.",
                "I. S\u00e3o Paulo \u00e9 adjacente a Porto Alegre.\n\n"
                "II. Porto Alegre possui val\u00eancia igual a 2.",
            ),
            (
                "|ll. Rio de Janeiro \u00e9 incidente",
                "III. Rio de Janeiro \u00e9 incidente",
            ),
        ]
        for original, corrigido in correcoes_afirmacoes_19:
            if texto.count(original) != 1:
                raise ValueError(
                    "OCR das afirmacoes da objetiva 19 mudou. "
                    "Revisar antes de corrigir."
                )
            texto = texto.replace(original, corrigido, 1)
        questao["texto"] = texto


        alternativas = questao["alternativas"]
        if [a["letra"] for a in alternativas] != list("ABCDE"):
            raise ValueError(
                "Alternativas inesperadas na objetiva 19."
            )
        alternativas_ocr_19 = [
            "el.",
            "le II.",
            "Ile IV.",
            ", le lv.",
            ",llle Iv.",
        ]
        textos_atuais = [
            alternativa["texto"]
            for alternativa in alternativas
        ]
        if textos_atuais != alternativas_ocr_19:
            raise ValueError(
                "OCR das alternativas da objetiva 19 mudou. "
                "Revisar antes de corrigir."
            )
        alternativas_corrigidas_19 = [
            "I e II.",
            "II e III.",
            "III e IV.",
            "I, II e IV.",
            "I, III e IV.",
        ]
        for alternativa, texto_corrigido in zip(
            alternativas,
            alternativas_corrigidas_19,
        ):
            alternativa["texto"] = texto_corrigido

    if numero in (14, 15):
        questao = revisar_alternativas_2017(questao)
        questao = revisar_enunciado_2017(questao)
        if numero == 15:
            auditoria = questao.get("revisao_manual", {})
            if not all(
                campo in auditoria
                for campo in ("alternativas_ocr", "texto_ocr")
            ):
                raise ValueError(
                    "Revisao da questao 15 incompleta; "
                    "verifique o resultado do OCR."
                )
    return questao

def corrigir_objetiva_23_2017(questao, caminho_pdf, pasta_saida):
    if questao["origem"]["pagina"] != 28:
        raise ValueError(
            "Pagina inesperada para a objetiva 23."
        )

    with pymupdf.open(caminho_pdf) as documento:
        pagina = documento[27]
        limites = pagina.rect

        recorte = (
            round(limites.x0 + limites.width * 0.05, 2),
            round(limites.y0 + limites.height * 0.205, 2),
            round(limites.x0 + limites.width * 0.95, 2),
            round(limites.y0 + limites.height * 0.62, 2),
        )

    questao = anexar_imagem_enunciado(
        questao=questao,
        caminho_pdf=caminho_pdf,
        pasta_saida=pasta_saida,
        recorte=recorte,
        nome_arquivo="questao_23_joins_sql.png",
    )

    questao["texto"] = (
        "No modelo de dados relacional, uma junção entre tabelas cria "
        "uma pseudo-tabela derivada de duas ou mais tabelas de acordo "
        "com os critérios especificados, similar às regras da teoria "
        "dos conjuntos. Nos conjuntos a seguir, as áreas hachuradas "
        "representam os resultados das consultas SQL (padrão) em que "
        "id é uma chave primária e fk uma chave estrangeira.\n\n"
        "Assinale a opção em que a declaração SQL é equivalente ao "
        "conjunto apresentado a seguir."
    )

    alternativas = questao["alternativas"]
    if [a["letra"] for a in alternativas] != list("ABCDE"):
        raise ValueError(
            "Alternativas inesperadas na objetiva 23."
        )

    alternativas_corrigidas_23 = [
        "SELECT * FROM Tabela1 t1 JOIN Tabela2 t2 ON t1.id = t2.fk;",
        "SELECT * FROM Tabela1 t1 RIGHT JOIN Tabela2 ON t1.id = t2.fk WHERE t2.fk <> NULL;",
        "SELECT * FROM Tabela1 t1 WHERE EXISTS (SELECT 1 FROM Tabela2 t2 WHERE t2.id = t1.fk);",
        "SELECT * FROM Tabela1 t1 RIGHT JOIN Tabela2 t2 ON t1.id = t2.fk WHERE t1.id IS NULL;",
        "SELECT * FROM Tabela1 t1 WHERE NOT EXISTS (SELECT 1 FROM Tabela2 t2 WHERE t2.id = t1.fk);",
    ]

    for alternativa, texto_corrigido in zip(
        alternativas,
        alternativas_corrigidas_23,
    ):
        alternativa["texto"] = texto_corrigido
    return questao


def corrigir_objetiva_24_2017(questao_24):
    texto_original_24 = questao_24.get("texto", "")
    alternativas_24 = questao_24.get("alternativas", [])
    if (
        questao_24.get("origem", {}).get("pagina") != 29
        or "QUANTIDADE NOTA DE CLIENTES" not in texto_original_24
        or "Considerando essa situa" not in texto_original_24
        or len(alternativas_24) != 5
        or [
            a.get("letra") for a in alternativas_24
        ] != list("ABCDE")
        or any(
            not isinstance(a.get("texto"), str)
            or a.get("imagem")
            for a in alternativas_24
        )
    ):
        raise ValueError(
            "Extracao da objetiva 24 mudou. "
            "Revisar antes de corrigir."
        )
    questao_24["texto"] = (
        "Em uma pesquisa de satisfa\u00e7\u00e3o com notas "
        "de 0 a 10, sendo 0 muito insatisfeito e 10 "
        "muito satisfeito, uma empresa construiu um "
        "quadro, mostrado a seguir, com o resumo das "
        "notas atribu\u00eddas pelos seus clientes aos "
        "servi\u00e7os recebidos.\n\n"
        "NOTA | QUANTIDADE DE CLIENTES\n"
        "0 | 0\n"
        "1 | 0\n"
        "2 | 0\n"
        "3 | 1\n"
        "4 | 2\n"
        "5 | 2\n"
        "6 | 2\n"
        "7 | 2\n"
        "8 | 2\n"
        "9 | 1\n"
        "10 | 0\n\n"
        "Considerando essa situa\u00e7\u00e3o e as "
        "informa\u00e7\u00f5es apresentadas, "
        "avalie as afirma\u00e7\u00f5es a seguir.\n\n"
        "I. A m\u00e9dia das notas dos clientes "
        "\u00e9 igual a 6,0.\n"
        "II. A mediana das notas dos clientes "
        "\u00e9 igual a 6,0.\n"
        "III. O desvio padr\u00e3o populacional "
        "\u00e9 menor do que 3,0.\n"
        "IV. O conjunto de dados \u00e9 amodal.\n"
        "V. Um cliente que atribuiu nota 3,0 "
        "encontra-se no 1\u00ba quartil.\n\n"
        "\u00c9 correto apenas o que se afirma em"
    )
    alternativas_corrigidas_24 = [
        "I, II e III.",
        "I, II e V.",
        "I, III e IV.",
        "II, IV e V.",
        "III, IV e V.",
    ]
    for alternativa, texto_corrigido in zip(
        alternativas_24,
        alternativas_corrigidas_24,
    ):
        alternativa["texto"] = texto_corrigido
    return questao_24

def corrigir_objetiva_26_2017(questao_26):
    """Recupera a objetiva 26 com base na pagina 30 do PDF original."""
    texto_original = questao_26.get("texto", "")
    alternativas = questao_26.get("alternativas", [])

    if (
        questao_26.get("tipo_questao") != "objetiva"
        or questao_26.get("numero_questao") != 26
        or questao_26.get("origem", {}).get("pagina") != 30
        or "Algumas linguagens de programação" not in texto_original
        or "SEBESTA" not in texto_original
        or len(alternativas) != 5
        or [a.get("letra") for a in alternativas] != list("ABCDE")
        or any(
            not isinstance(a.get("texto"), str)
            or a.get("imagem")
            for a in alternativas
        )
    ):
        raise ValueError(
            "Extracao da objetiva 26 mudou. "
            "Revisar antes de corrigir."
        )

    questao_26["texto"] = (
        "Algumas linguagens de programação obedecem a uma ordem "
        "específica no que diz respeito à avaliação de operadores. "
        "A precedência dos operadores aritméticos, relacionais e "
        "booleanos é demonstrada na tabela a seguir, na qual os "
        "operadores ++ e --, pré ou pós-fixados, respectivamente, "
        "incrementam ou decrementam a variável, como no exemplo: "
        "variável x com valor 0, resultado de ++x é igual a 1 e o "
        "de --x é igual a -1.\n\n"
        "Ordem de precedência (do maior para o menor) | Operadores\n"
        "1 | ++ e -- pós-fixados\n"
        "2 | + e - unários, ++ e -- pré-fixados, !\n"
        "3 | *, /, %\n"
        "4 | + e - binários\n"
        "5 | <, >, <=, >=\n"
        "6 | =, !=\n"
        "7 | &&\n"
        "8 | ||\n\n"
        "SEBESTA, R. W. Conceitos de linguagens de programação. "
        "Porto Alegre: Bookman, 2011 (adaptado).\n\n"
        "Considerando essas informações e sabendo que as variáveis "
        "a, b e c têm, em determinado momento, os valores 1, 2 e 0, "
        "respectivamente, assinale a opção em que o resultado da "
        "expressão apresentada corresponde ao da expressão "
        "-a * ++b - --c."
    )

    alternativas_corrigidas = [
        "a * b++ - --c",
        "--b > a * c",
        "--c/a * --b",
        "++c/--b * ++a",
        "-a * b++ - c--",
    ]

    for alternativa, texto_corrigido in zip(
        alternativas, alternativas_corrigidas
    ):
        alternativa["texto"] = texto_corrigido

    return questao_26


def corrigir_objetiva_27_2017(questao_27):
    """Recupera a objetiva 27 com base na pagina 30 do PDF."""
    texto_original = questao_27.get("texto", "")
    alternativas = questao_27.get("alternativas", [])

    if (
        questao_27.get("tipo_questao") != "objetiva"
        or questao_27.get("numero_questao") != 27
        or questao_27.get("origem", {}).get("pagina") != 30
        or "A forma como o conhecimento se apresenta" not in texto_original
        or "TAKEUCHI" not in texto_original
        or len(alternativas) != 5
        or [a.get("letra") for a in alternativas] != list("ABCDE")
        or any(
            not isinstance(a.get("texto"), str)
            or a.get("imagem")
            for a in alternativas
        )
    ):
        raise ValueError(
            "Extracao da objetiva 27 mudou. "
            "Revisar antes de corrigir."
        )

    questao_27["texto"] = (
        "A forma como o conhecimento se apresenta pode ser "
        "classificada em tácita e explícita. O conhecimento "
        "tácito é desenvolvido pelas experiências e relacionamentos "
        "pessoais ou profissionais de um indivíduo, não é "
        "mensurável e é pessoal. O conhecimento explícito é a "
        "disseminação, aplicação, transmissão, de maneira formal, "
        "do conhecimento adquirido.\n\n"
        "TAKEUCHI, H.; NONAKA, I. Gestão do conhecimento. "
        "Porto Alegre: Bookman, 2008 (adaptado).\n\n"
        "Considerando o desenvolvimento de software e a "
        "utilização do conhecimento tácito e explícito, "
        "avalie as afirmações a seguir.\n\n"
        "I. Durante as etapas de desenvolvimento do software, "
        "são utilizados tanto os conhecimentos pré existentes "
        "do indivíduo quanto os conhecimentos adquiridos "
        "durante o desenvolvimento.\n\n"
        "II. O uso do conhecimento explícito restringe-se "
        "às fases de levantamento dos requisitos, quando o "
        "usuário indica sua necessidade e as funcionalidades "
        "requeridas para o desenvolvimento do software.\n\n"
        "III. O uso do conhecimento tácito restringe-se às "
        "fases de desenvolvimento, quando se emprega conhecimento "
        "de transformação da necessidade do usuário e "
        "características técnicas para produzir um sistema "
        "de informação.\n\n"
        "É correto o que se afirma em"
    )

    alternativas_corrigidas = [
        "I, apenas.",
        "III, apenas.",
        "I e II, apenas.",
        "II e III, apenas.",
        "I, II e III.",
    ]

    for alternativa, texto_corrigido in zip(
        alternativas, alternativas_corrigidas
    ):
        alternativa["texto"] = texto_corrigido

    return questao_27
def corrigir_objetiva_29_2017(questao_29):
    """Recupera a objetiva 29 com base na pagina 31 do PDF."""
    texto_original = questao_29.get("texto", "")
    alternativas = questao_29.get("alternativas", [])

    if (
        questao_29.get("tipo_questao") != "objetiva"
        or questao_29.get("numero_questao") != 29
        or questao_29.get("origem", {}).get("pagina") != 31
        or "Uma empresa que vende produtos cosméticos" not in texto_original
        or "Revisão do plano de vendas" not in texto_original
        or "Apuração das vendas" not in texto_original
        or len(alternativas) != 5
        or [a.get("letra") for a in alternativas] != list("ABCDE")
        or any(
            not isinstance(a.get("texto"), str)
            or a.get("imagem")
            for a in alternativas
        )
    ):
        raise ValueError(
            "Extracao da objetiva 29 mudou. "
            "Revisar antes de corrigir."
        )

    questao_29["texto"] = (
        "Uma empresa que vende produtos cosméticos com vendas "
        "diretas conta com diferentes módulos de software que "
        "atendem aos níveis operacional, tático e estratégico. "
        "Após diagnóstico situacional, verificou-se a possibilidade "
        "de melhoria na operação e no suporte do processo "
        "\"Revisão do plano de vendas\", exibido na figura a seguir.\n\n"
        "Fluxo do processo:\n"
        "Setor de vendas -> Apuração das vendas\n"
        "Departamento de vendas -> Comparação com o previsto\n"
        "Diretoria de marketing -> Revisão do plano de vendas\n\n"
        "Os atores envolvidos no processo são o setor de vendas, "
        "o departamento de vendas e a diretoria de marketing. "
        "Inicialmente, o setor de vendas faz a apuração das vendas "
        "no período. Com base nessa informação, o departamento de "
        "vendas faz a comparação entre as vendas realizadas e as "
        "previstas. Por fim, a diretoria de marketing, baseada "
        "nessa comparação, realiza o plano de vendas.\n\n"
        "Nessa situação, caso se decida implementar a tecnologia "
        "BPMS (Business Process Management System), o impacto "
        "decorrente dessa implementação será"
    )

    alternativas_corrigidas = [
        "redução do tempo de envio e recebimento dos dados entre os níveis organizacionais.",
        "redução de despesas de vendas como decorrência da melhoria do processo.",
        "redução na quantidade de módulos independentes necessários para operar o sistema.",
        "maior precisão na previsão de vendas como decorrência da melhoria do processo.",
        "maior precisão no plano de vendas como decorrência da melhoria do processo.",
    ]

    for alternativa, texto_corrigido in zip(
        alternativas, alternativas_corrigidas
    ):
        alternativa["texto"] = texto_corrigido

    return questao_29

def corrigir_objetiva_30_2017(questao_30):
    """Recupera a objetiva 30 com base na pagina 32 do PDF."""
    texto_original = questao_30.get("texto", "")
    alternativas = questao_30.get("alternativas", [])

    if (
        questao_30.get("tipo_questao") != "objetiva"
        or questao_30.get("numero_questao") != 30
        or questao_30.get("origem", {}).get("pagina") != 32
        or "Para garantir a qualidade" not in texto_original
        or "gerenciamento de configuração" not in texto_original
        or len(alternativas) != 5
        or [a.get("letra") for a in alternativas] != list("ABCDE")
        or any(
            not isinstance(a.get("texto"), str)
            or a.get("imagem")
            for a in alternativas
        )
    ):
        raise ValueError(
            "Extracao da objetiva 30 mudou. "
            "Revisar antes de corrigir."
        )

    questao_30["texto"] = (
        "Para garantir a qualidade no desenvolvimento de software "
        "é indispensável definir processos para gerenciar mudanças "
        "no escopo do produto e configurações do software em "
        "desenvolvimento. Esses processos incluem atividades de "
        "planejamento, validação, verificação e gerenciamento de "
        "versões (mudanças ou releases).\n\n"
        "Considerando as informações apresentadas, avalie as "
        "afirmações a seguir.\n\n"
        "I. O gerenciamento de mudanças acompanha a solicitação "
        "de alterações no software, define os custos, seus impactos "
        "e quando estas devem ser implementadas.\n\n"
        "II. A revisão dos artefatos de software tem por objetivo "
        "armazenar a documentação em um repositório central.\n\n"
        "III. A verificação de software tem o objetivo de controle "
        "de versões da documentação.\n\n"
        "IV. A validação de software tem o objetivo de garantir "
        "que as necessidades e expectativas do cliente sejam "
        "atendidas.\n\n"
        "V. O gerenciamento de configuração controla a edição "
        "simultânea dos artefatos do software, mantém o controle "
        "das versões do software e recomenda a auditoria das "
        "configurações.\n\n"
        "É correto apenas o que se afirma em"
    )

    alternativas_corrigidas = [
        "I, II e III.",
        "I, II e IV.",
        "I, IV e V.",
        "II, III e V.",
        "III, IV e V.",
    ]

    for alternativa, texto_corrigido in zip(
        alternativas, alternativas_corrigidas
    ):
        alternativa["texto"] = texto_corrigido

    return questao_30

def corrigir_objetiva_31_2017(questao_31):
    """Recupera a objetiva 31 com base na pagina 32 do PDF."""
    texto_original = questao_31.get("texto", "")
    alternativas = questao_31.get("alternativas", [])

    if (
        questao_31.get("tipo_questao") != "objetiva"
        or questao_31.get("numero_questao") != 31
        or questao_31.get("origem", {}).get("pagina") != 32
        or "A cloud computing" not in texto_original
        or "Middleware" not in texto_original
        or "Ferramentas e aplicações" not in texto_original
        or len(alternativas) != 5
        or [a.get("letra") for a in alternativas] != list("ABCDE")
        or any(
            not isinstance(a.get("texto"), str)
            or a.get("imagem")
            for a in alternativas
        )
    ):
        raise ValueError(
            "Extracao da objetiva 31 mudou. "
            "Revisar antes de corrigir."
        )

    questao_31["texto"] = (
        "A cloud computing (computação em nuvem) tem o objetivo "
        "de fornecer recursos de hardware e software sob demanda "
        "a partir de servidores interligados pela internet, "
        "seguindo o princípio da computação em grid (grade). "
        "Uma arquitetura em grid é descrita por meio das quatro "
        "camadas a seguir.\n\n"
        "• Rede: executa a comunicação e se utiliza da parte física;\n"
        "• Recursos: formada pelos servidores de armazenamento "
        "e/ou processamento;\n"
        "• Middleware: formada pelo software responsável pela "
        "troca de informações;\n"
        "• Ferramentas e aplicações: representada pelos aplicativos.\n\n"
        "De acordo com o texto, avalie as afirmações a seguir.\n\n"
        "I. A camada de ferramentas e aplicações é responsável "
        "pela negociação das transações de dados no grid.\n\n"
        "II. A camada middleware é responsável pela "
        "interconectividade e comunicação entre os membros do grid.\n\n"
        "III. A camada de rede é responsável pela conectividade "
        "entre os diferentes membros do grid.\n\n"
        "IV. A camada de recursos é responsável pela segurança "
        "dos dados nas aplicações do grid.\n\n"
        "É correto apenas o que se afirma em"
    )

    alternativas_corrigidas = [
        "I e II.",
        "II e III.",
        "III e IV.",
        "I, II e IV.",
        "I, III e IV.",
    ]

    for alternativa, texto_corrigido in zip(
        alternativas, alternativas_corrigidas
    ):
        alternativa["texto"] = texto_corrigido

    return questao_31

def corrigir_objetiva_32_2017(questao_32):
    """Corrige a objetiva 32 com base na pagina 33 do PDF."""
    texto = questao_32.get("texto", "")
    alternativas = questao_32.get("alternativas", [])

    if (
        questao_32.get("tipo_questao") != "objetiva"
        or questao_32.get("numero_questao") != 32
        or questao_32.get("origem", {}).get("pagina") != 33
        or not isinstance(texto, str)
        or "A lei Sarbanes-Oxley" not in texto
        or "Governança de TI" not in texto
        or len(alternativas) != 5
        or [a.get("letra") for a in alternativas] != list("ABCDE")
        or any(
            not isinstance(a.get("texto"), str)
            or a.get("imagem")
            for a in alternativas
        )
    ):
        raise ValueError(
            "Extracao da objetiva 32 mudou. "
            "Revisar antes de corrigir."
        )

    correcoes_afirmacoes = {
        "\n\nIl. O atendimento": "\n\nI. O atendimento",
        "\n\nIl. A segurança": "\n\nII. A segurança",
        "\n\nIl. A integração": "\n\nIII. A integração",
    }

    for original, corrigido in correcoes_afirmacoes.items():
        if texto.count(original) != 1:
            raise ValueError(
                "Marcador de afirmacao nao encontrado "
                "de forma unica na objetiva 32."
            )

        texto = texto.replace(original, corrigido, 1)

    questao_32["texto"] = texto

    alternativas_corrigidas = [
        "I e II.",
        "I e III.",
        "II e IV.",
        "I, III e IV.",
        "II, III e IV.",
    ]

    for alternativa, texto_corrigido in zip(
        alternativas, alternativas_corrigidas
    ):
        alternativa["texto"] = texto_corrigido

    return questao_32

def corrigir_objetiva_33_2017(questao_33):
    """Corrige a objetiva 33 com base na pagina 34 do PDF."""
    texto = questao_33.get("texto", "")
    alternativas = questao_33.get("alternativas", [])

    if (
        questao_33.get("tipo_questao") != "objetiva"
        or questao_33.get("numero_questao") != 33
        or questao_33.get("origem", {}).get("pagina") != 34
        or not isinstance(texto, str)
        or "Tendo em vista que a informação" not in texto
        or "FONTES, E." not in texto
        or len(alternativas) != 5
        or [a.get("letra") for a in alternativas] != list("ABCDE")
        or any(
            not isinstance(a.get("texto"), str)
            or a.get("imagem")
            for a in alternativas
        )
    ):
        raise ValueError(
            "Extracao da objetiva 33 mudou. "
            "Revisar antes de corrigir."
        )

    correcoes_afirmacoes = {
        "\n\n| A proteção da informação":
            "\n\nI. A proteção da informação",
        "\n\nIl. A proteção da informação":
            "\n\nII. A proteção da informação",
        "\n\nIl. A presença de funcionários":
            "\n\nIII. A presença de funcionários",
        "\n\nIv. Os ataques cibernéticos":
            "\n\nIV. Os ataques cibernéticos",
    }

    for original, corrigido in correcoes_afirmacoes.items():
        if texto.count(original) != 1:
            raise ValueError(
                "Marcador de afirmacao nao encontrado "
                "de forma unica na objetiva 33."
            )

        texto = texto.replace(original, corrigido, 1)

    questao_33["texto"] = texto

    alternativas_corrigidas = [
        "II, apenas.",
        "I e III, apenas.",
        "II e IV, apenas.",
        "I, III e IV, apenas.",
        "I, II, III e IV.",
    ]

    for alternativa, texto_corrigido in zip(
        alternativas, alternativas_corrigidas
    ):
        alternativa["texto"] = texto_corrigido

    return questao_33

def corrigir_objetiva_34_2017(questao_34):
    """Corrige a objetiva 34 com base na pagina 34 do PDF."""
    texto = questao_34.get("texto", "")
    alternativas = questao_34.get("alternativas", [])

    if (
        questao_34.get("tipo_questao") != "objetiva"
        or questao_34.get("numero_questao") != 34
        or questao_34.get("origem", {}).get("pagina") != 34
        or not isinstance(texto, str)
        or "otermocluster" not in texto
        or "STALLINGS, W." not in texto
        or len(alternativas) != 5
        or [a.get("letra") for a in alternativas] != list("ABCDE")
        or any(
            not isinstance(a.get("texto"), str)
            or a.get("imagem")
            for a in alternativas
        )
    ):
        raise ValueError(
            "Extracao da objetiva 34 mudou. "
            "Revisar antes de corrigir."
        )

    correcoes = {
        "otermocluster": "o termo cluster",
        "\n\n|. Uma falha": "\n\nI. Uma falha",
        "\n\nIl. A interligação": "\n\nII. A interligação",
        "\n\nHI. A escalabilidade": "\n\nIII. A escalabilidade",
    }

    for original, corrigido in correcoes.items():
        if texto.count(original) != 1:
            raise ValueError(
                "Trecho da objetiva 34 nao encontrado "
                "de forma unica: " + repr(original)
            )

        texto = texto.replace(original, corrigido, 1)

    questao_34["texto"] = texto

    alternativas_corrigidas = [
        "I e III.",
        "II e IV.",
        "III e IV.",
        "I, II e III.",
        "I, II e IV.",
    ]

    for alternativa, texto_corrigido in zip(
        alternativas, alternativas_corrigidas
    ):
        alternativa["texto"] = texto_corrigido

    return questao_34


def main(
    executavel_tesseract=(
        r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    ),
):
    """Mapeia, recupera e exporta questoes intermediarias."""
    paginas = extrair_paginas(PDF)
    mapeadas = mapear_questoes_prova(
        paginas,
        str(PDF),
        executavel_tesseract=executavel_tesseract,
    )
    if len(mapeadas) != 40:
        raise RuntimeError(
            f"Mapeamento incompleto: {len(mapeadas)}/40 questoes."
        )
    planos = planejar_extracao_questoes(
        mapeadas,
        len(paginas),
    )
    recuperador = partial(
        recuperar_questao_2017,
        executavel_tesseract=executavel_tesseract,
        pasta_saida=IMAGENS,
    )
    resultado = extrair_questoes_planejadas(
        paginas=paginas,
        planos=planos,
        caminho_pdf=str(PDF),
        arquivo_origem=PDF.name,
        recuperador_ocr=recuperador,
        priorizar_ocr=True,
    )
    extraidas = resultado["extraidas"]
    falhas = resultado["falhas"]
    revisar = resultado["revisar"]
    # Recupera as alternativas visuais da objetiva 20.
    pendente_20 = any(
        item["tipo_questao"] == "objetiva"
        and item["numero_questao"] == 20
        for item in revisar
    )
    if pendente_20:
        encontradas = [
            questao for questao in extraidas
            if questao["tipo_questao"] == "objetiva"
            and questao["numero_questao"] == 20
        ]
        if len(encontradas) != 1:
            raise RuntimeError(
                "Objetiva 20 nao encontrada de forma unica."
            )
        questao_20 = encontradas[0]
        if questao_20["origem"]["pagina"] != 25:
            raise RuntimeError(
                "Pagina inesperada para a objetiva 20."
            )
        alternativas = (
            recuperar_alternativas_visuais_duas_colunas(
                caminho_pdf=PDF,
                numero_pagina=25,
                numero_questao=20,
                pasta_saida=SAIDA,
            )
        )
        if (
            len(alternativas) != 5
            or [a["letra"] for a in alternativas] != list("ABCDE")
            or not all(a.get("imagem") for a in alternativas)
        ):
            raise RuntimeError(
                "Alternativas visuais da objetiva 20 invalidas."
            )
        questao_20["alternativas"] = alternativas
        if questao_20["origem"]["pagina"] != 25:
            raise ValueError(
                "Pagina inesperada para a objetiva 20."
            )
        alternativas = questao_20["alternativas"]
        if (
            len(alternativas) != 5
            or [a["letra"] for a in alternativas] != list("ABCDE")
            or any(
                a.get("texto") is not None
                or a.get("imagem") != (
                    f"imagens/questao_20_{a['letra']}.png"
                )
                for a in alternativas
            )
        ):
            raise ValueError(
                "Alternativas da objetiva 20 mudaram. "
                "Revisar antes de corrigir."
            )
        texto_ocr_20 = questao_20["texto"]
        if (
            "S = (p" not in texto_ocr_20
            or "Python" in texto_ocr_20
        ):
            raise ValueError(
                "Texto original da objetiva 20 mudou. "
                "Revisar antes de corrigir."
            )
        questao_20["texto"] = (
            "Em uma sele\u00e7\u00e3o para uma vaga de "
            "programador, o setor de recursos humanos "
            "de uma empresa criou tr\u00eas senten\u00e7as "
            "essenciais para a escolha do candidato, "
            "representadas pelas vari\u00e1veis "
            "proposicionais p, q e r:\n\n"
            "\u2022 p: o candidato tem experi\u00eancia "
            "com a linguagem Python;\n"
            "\u2022 q: o candidato tem experi\u00eancia "
            "com a linguagem Java;\n"
            "\u2022 r: o candidato \u00e9 pouco "
            "experiente como programador.\n\n"
            "A partir das tr\u00eas senten\u00e7as "
            "criadas, foi gerada uma proposi\u00e7\u00e3o "
            "composta S para avalia\u00e7\u00e3o "
            "dos candidatos:\n"
            "S = (p \u2228 q) \u2227 "
            "(q \u2227 \u00ac r).\n\n"
            "Assinale a op\u00e7\u00e3o que representa "
            "corretamente a tabela-verdade do "
            "c\u00e1lculo proposicional S."
        )

        revisar = [
            item for item in revisar
            if not (
                item["tipo_questao"] == "objetiva"
                and item["numero_questao"] == 20
            )
        ]
    # Corrige a codificacao da objetiva 22 apos a extracao.
    questoes_22 = [
        item for item in extraidas
        if item.get("tipo_questao") == "objetiva"
        and item.get("numero_questao") == 22
    ]
    if len(questoes_22) == 1:
        questao_22 = questoes_22[0]
        texto_ocr_22 = questao_22.get("texto", "")
        if "\u019a" in texto_ocr_22:
            alternativas_22 = questao_22["alternativas"]
            if (
                questao_22["origem"]["pagina"] != 27
                or "hosts" not in texto_ocr_22
                or len(alternativas_22) != 5
                or [
                    a["letra"] for a in alternativas_22
                ] != list("ABCDE")
                or any(
                    "\u019a" not in a.get("texto", "")
                    or a.get("imagem")
                    for a in alternativas_22
                )
            ):
                raise ValueError(
                    "Extracao da objetiva 22 mudou. "
                    "Revisar antes de corrigir."
                )
            questao_22["texto"] = (
                "A tend\u00eancia atual de desenvolver "
                "aplica\u00e7\u00f5es que possam ser utilizadas "
                "em nuvem otimiza o desempenho de "
                "m\u00e1quinas locais, munidas de poucos "
                "recursos computacionais, em uma rede "
                "e garante a possibilidade desses "
                "computadores utilizarem outros recursos "
                "computacionais de maior desempenho, "
                "bem como a inser\u00e7\u00e3o de novos hosts "
                "neste ambiente computacional, sem "
                "comprometimento do sistema como um todo."
                "\n\n"
                "Esse cen\u00e1rio pressup\u00f5e a "
                "utiliza\u00e7\u00e3o de sistema "
                "operacional com"
            )
            textos_corrigidos_22 = [
                "arquitetura monol\u00edtica.",
                "arquiteturas em camadas.",
                "arquitetura monocamadas.",
                "arquiteturas cliente-servidor.",
                "arquiteturas de m\u00e1quinas virtuais.",
            ]
            for alternativa, texto_corrigido in zip(
                alternativas_22,
                textos_corrigidos_22,
            ):
                alternativa["texto"] = texto_corrigido
    questoes_23 = [
        (indice, item)
        for indice, item in enumerate(extraidas)
        if item.get("tipo_questao") == "objetiva"
        and item.get("numero_questao") == 23
    ]
    if len(questoes_23) == 1:
        indice_23, questao_23 = questoes_23[0]
        if questao_23.get("origem", {}).get("pagina") == 28:
            if "Tabela1" not in questao_23.get("texto", ""):
                raise ValueError(
                    "Texto da objetiva 23 mudou. Revisar."
                )
            extraidas[indice_23] = corrigir_objetiva_23_2017(
                questao=questao_23,
                caminho_pdf=PDF,
                pasta_saida=IMAGENS,
            )
    # Recupera a objetiva 24 com base na pagina 29 da prova.
    questoes_24 = [
        item for item in extraidas
        if item.get("tipo_questao") == "objetiva"
        and item.get("numero_questao") == 24
    ]
    if len(questoes_24) > 1:
        raise ValueError(
            "Objetiva 24 encontrada mais de uma vez."
        )
    if len(questoes_24) == 1 and (
        questoes_24[0].get("origem", {}).get("pagina") == 29
    ):
        corrigir_objetiva_24_2017(questoes_24[0])

    # Corrige residuo de OCR na alternativa E da objetiva 25.
    questoes_25 = [
        questao for questao in extraidas
        if questao.get("tipo_questao") == "objetiva"
        and questao.get("numero_questao") == 25
    ]

    if len(questoes_25) != 1:
        raise ValueError(
            "Objetiva 25 nao encontrada de forma unica."
        )

    questao_25 = questoes_25[0]
    alternativas_25 = questao_25.get("alternativas", [])

    if (
        questao_25.get("origem", {}).get("pagina") != 29
        or len(alternativas_25) != 5
        or [a.get("letra") for a in alternativas_25] != list("ABCDE")
        or alternativas_25[4].get("texto")
        != "Calcular a faixa de crédito de cliente. alia."
    ):
        raise ValueError(
            "Extracao da objetiva 25 mudou. "
            "Revisar antes de corrigir."
        )

    alternativas_25[4]["texto"] = (
        "Calcular a faixa de crédito de cliente."
    )

    # Recupera a objetiva 26 com base no PDF original.
    questoes_26 = [
        questao for questao in extraidas
        if questao.get("tipo_questao") == "objetiva"
        and questao.get("numero_questao") == 26
    ]

    if len(questoes_26) != 1:
        raise ValueError(
            "Objetiva 26 nao encontrada de forma unica."
        )

    corrigir_objetiva_26_2017(questoes_26[0])

    # Recupera a objetiva 27 com base no PDF original.
    questoes_27 = [
        questao for questao in extraidas
        if questao.get("tipo_questao") == "objetiva"
        and questao.get("numero_questao") == 27
    ]

    if len(questoes_27) != 1:
        raise ValueError(
            "Objetiva 27 nao encontrada de forma unica."
        )

    corrigir_objetiva_27_2017(questoes_27[0])

    # Corrige caractere indevido na objetiva 28.
    questoes_28 = [
        questao for questao in extraidas
        if questao.get("tipo_questao") == "objetiva"
        and questao.get("numero_questao") == 28
    ]

    if len(questoes_28) != 1:
        raise ValueError(
            "Objetiva 28 nao encontrada de forma unica."
        )

    questao_28 = questoes_28[0]
    texto_28 = questao_28.get("texto", "")

    if (
        questao_28.get("origem", {}).get("pagina") != 31
        or not isinstance(texto_28, str)
        or texto_28.count("atrasou O projeto") != 1
        or len(questao_28.get("alternativas", [])) != 5
    ):
        raise ValueError(
            "Extracao da objetiva 28 mudou. "
            "Revisar antes de corrigir."
        )

    questao_28["texto"] = texto_28.replace(
        "atrasou O projeto",
        "atrasou o projeto",
        1,
    )

    # Recupera a objetiva 29 com base no PDF original.
    questoes_29 = [
        questao for questao in extraidas
        if questao.get("tipo_questao") == "objetiva"
        and questao.get("numero_questao") == 29
    ]

    if len(questoes_29) != 1:
        raise ValueError(
            "Objetiva 29 nao encontrada de forma unica."
        )

    corrigir_objetiva_29_2017(questoes_29[0])

    # Recupera a objetiva 30 com base no PDF original.
    questoes_30 = [
        questao for questao in extraidas
        if questao.get("tipo_questao") == "objetiva"
        and questao.get("numero_questao") == 30
    ]

    if len(questoes_30) != 1:
        raise ValueError(
            "Objetiva 30 nao encontrada de forma unica."
        )

    corrigir_objetiva_30_2017(questoes_30[0])

    # Recupera a objetiva 31 com base no PDF original.
    questoes_31 = [
        questao for questao in extraidas
        if questao.get("tipo_questao") == "objetiva"
        and questao.get("numero_questao") == 31
    ]

    if len(questoes_31) != 1:
        raise ValueError(
            "Objetiva 31 nao encontrada de forma unica."
        )

    corrigir_objetiva_31_2017(questoes_31[0])

    # Recupera a objetiva 32 com base no PDF original.
    questoes_32 = [
        questao for questao in extraidas
        if questao.get("tipo_questao") == "objetiva"
        and questao.get("numero_questao") == 32
    ]

    if len(questoes_32) != 1:
        raise ValueError(
            "Objetiva 32 nao encontrada de forma unica."
        )

    corrigir_objetiva_32_2017(questoes_32[0])

    # Recupera a objetiva 33 com base no PDF original.
    questoes_33 = [
        questao for questao in extraidas
        if questao.get("tipo_questao") == "objetiva"
        and questao.get("numero_questao") == 33
    ]

    if len(questoes_33) != 1:
        raise ValueError(
            "Objetiva 33 nao encontrada de forma unica."
        )

    corrigir_objetiva_33_2017(questoes_33[0])

    # Recupera a objetiva 34 com base no PDF original.
    questoes_34 = [
        questao for questao in extraidas
        if questao.get("tipo_questao") == "objetiva"
        and questao.get("numero_questao") == 34
    ]

    if len(questoes_34) != 1:
        raise ValueError(
            "Objetiva 34 nao encontrada de forma unica."
        )

    corrigir_objetiva_34_2017(questoes_34[0])

    if falhas or revisar or len(extraidas) != 40:
        detalhes = [
            f"{item['tipo_questao']} "
            f"{item['numero_questao']:02d}: "
            f"{item.get('erro', item.get('motivo', 'Pendente'))}"
            for item in falhas + revisar
        ]
        mensagem = (
            f"Extracao incompleta: {len(extraidas)}/40 questoes; "
            f"{len(falhas)} falhas; "
            f"{len(revisar)} pendencias de revisao."
        )
        if detalhes:
            mensagem += "\n" + "\n".join(detalhes)
        raise RuntimeError(mensagem)
    arquivos = salvar_questoes_json(
        extraidas,
        SAIDA,
    )
    print("ENADE 2017 - QUESTOES INTERMEDIARIAS")
    print("=" * 55)
    print(f"Questoes extraidas: {len(extraidas)}")
    print(f"JSONs gerados: {len(arquivos)}")
    print(f"Diretorio: {SAIDA}")

if __name__ == "__main__":
    main()
