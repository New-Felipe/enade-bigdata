"""Gera os JSONs intermediarios da prova ENADE 2021."""

from pathlib import Path

from extractor.extractor import extrair_paginas
from extractor.segmenter import (
    mapear_questoes_prova,
    planejar_extracao_questoes,
    extrair_questoes_planejadas,
)
from extractor.gerador_json import salvar_questoes_json


PDF = Path(
    "data/raw/enade/2021/sistemas_de_informacao/"
    "enade_2021_sistemas_de_informacao_prova.pdf"
)

SAIDA = Path(
    "data/processed/enade/2021/"
    "sistemas_de_informacao/questoes"
)


def corrigir_objetiva_01_2021(questao):
    """Corrige espacos indevidos conferidos na pagina 5 do PDF."""

    if (
        questao.get("tipo_questao") != "objetiva"
        or questao.get("numero_questao") != 1
        or questao.get("origem", {}).get("pagina") != 5
    ):
        raise ValueError(
            "Questao inesperada para a correcao da objetiva 01."
        )

    texto = questao.get("texto")
    alternativas = questao.get("alternativas")

    if (
        not isinstance(texto, str)
        or not isinstance(alternativas, list)
        or len(alternativas) != 5
        or any(not isinstance(a, dict) for a in alternativas)
        or [a.get("letra") for a in alternativas] != list("ABCDE")
        or any(not isinstance(a.get("texto"), str) for a in alternativas)
    ):
        raise ValueError("Estrutura da objetiva 01 inesperada.")

    correcoes = {
        "ati ngissem": "atingissem",
        "esti mati va": "estimativa",
        "difi culdade": "dificuldade",
        "qualifi ca\u00e7\u00e3o": "qualifica\u00e7\u00e3o",
        "afi rmar": "afirmar",
        "demogr\u00e1fi co": "demogr\u00e1fico",
        "efi c\u00e1cia": "efic\u00e1cia",
        "pol\u00edti cas": "pol\u00edticas",
        "repeti ndo-se": "repetindo-se",
        "confl itos": "conflitos",
    }

    conteudo = "\n".join(
        [texto] + [a["texto"] for a in alternativas]
    )

    for original in correcoes:
        if conteudo.count(original) != 1:
            raise ValueError(
                "Trecho de OCR nao encontrado exatamente uma vez: "
                + repr(original)
            )

    for original, corrigido in correcoes.items():
        texto = texto.replace(original, corrigido)

    questao["texto"] = texto

    for alternativa in alternativas:
        texto_alternativa = alternativa["texto"]

        for original, corrigido in correcoes.items():
            texto_alternativa = texto_alternativa.replace(
                original, corrigido
            )

        alternativa["texto"] = texto_alternativa

    return questao

def corrigir_objetiva_04_2021(questao):
    """Corrige erros de OCR conferidos na pagina 9 do PDF."""

    if (
        questao.get("tipo_questao") != "objetiva"
        or questao.get("numero_questao") != 4
        or questao.get("origem", {}).get("pagina") != 9
    ):
        raise ValueError(
            "Questao inesperada para a correcao da objetiva 04."
        )

    texto = questao.get("texto")
    alternativas = questao.get("alternativas")

    if (
        not isinstance(texto, str)
        or not isinstance(alternativas, list)
        or len(alternativas) != 5
        or any(not isinstance(a, dict) for a in alternativas)
        or [a.get("letra") for a in alternativas] != list("ABCDE")
        or any(not isinstance(a.get("texto"), str) for a in alternativas)
    ):
        raise ValueError("Estrutura da objetiva 04 inesperada.")

    # Original, corrigido, quantidade esperada.
    correcoes = [
        ("aplicati vos", "aplicativos", 1),
        ("profi ssionais", "profissionais", 1),
        ("benef\u00ed cios", "benef\u00edcios", 1),
        ("ati vidade", "atividade", 1),
        ("afi rmaram", "afirmaram", 1),
        ("moti vos", "motivos", 1),
        ("fi cam", "ficam", 1),
        ("empregat\u00ed cio", "empregat\u00edcio", 1),
        ("justifi cativa", "justificativa", 2),
        ("Gig Economy ,", "Gig Economy,", 1),
        ("\u2015\npelas", "\u2015 pelas", 1),
    ]

    blocos = [texto] + [a["texto"] for a in alternativas]

    # Valida todas as ocorrencias antes de modificar a questao.
    for original, _, quantidade_esperada in correcoes:
        quantidade = sum(
            bloco.count(original) for bloco in blocos
        )

        if quantidade != quantidade_esperada:
            raise ValueError(
                "Ocorrencia inesperada na objetiva 04: "
                f"{original!r}. Esperadas: {quantidade_esperada}; "
                f"encontradas: {quantidade}."
            )

    def aplicar_correcoes(conteudo):
        for original, corrigido, _ in correcoes:
            conteudo = conteudo.replace(original, corrigido)
        return conteudo

    questao["texto"] = aplicar_correcoes(texto)

    for alternativa in alternativas:
        alternativa["texto"] = aplicar_correcoes(
            alternativa["texto"]
        )

    return questao

def corrigir_objetiva_09_2021(questao):
    """Corrige o nome Automotivo na objetiva 09, pagina 17."""

    if (
        questao.get("tipo_questao") != "objetiva"
        or questao.get("numero_questao") != 9
        or questao.get("origem", {}).get("pagina") != 17
    ):
        raise ValueError(
            "Questao inesperada para a correcao da objetiva 09."
        )

    texto = questao.get("texto")
    alternativas = questao.get("alternativas")

    if (
        not isinstance(texto, str)
        or not isinstance(alternativas, list)
        or len(alternativas) != 5
        or any(not isinstance(a, dict) for a in alternativas)
        or [a.get("letra") for a in alternativas] != list("ABCDE")
    ):
        raise ValueError("Estrutura da objetiva 09 inesperada.")

    original = "Automo\u019fvo"
    corrigido = "Automotivo"

    if (
        texto.count(original) != 1
        or texto.count(corrigido) != 1
    ):
        raise ValueError(
            "Ocorrencias inesperadas de Automotivo na objetiva 09."
        )

    questao["texto"] = texto.replace(
        original,
        corrigido,
        1,
    )

    return questao

def corrigir_objetiva_09_2021(questao):
    """Corrige o nome Automotivo na objetiva 09, pagina 17."""

    if (
        questao.get("tipo_questao") != "objetiva"
        or questao.get("numero_questao") != 9
        or questao.get("origem", {}).get("pagina") != 17
    ):
        raise ValueError(
            "Questao inesperada para a correcao da objetiva 09."
        )

    texto = questao.get("texto")
    alternativas = questao.get("alternativas")

    if (
        not isinstance(texto, str)
        or not isinstance(alternativas, list)
        or len(alternativas) != 5
        or any(not isinstance(a, dict) for a in alternativas)
        or [a.get("letra") for a in alternativas] != list("ABCDE")
    ):
        raise ValueError("Estrutura da objetiva 09 inesperada.")

    original = "Automo\u019fvo"
    corrigido = "Automotivo"

    if (
        texto.count(original) != 1
        or texto.count(corrigido) != 1
    ):
        raise ValueError(
            "Ocorrencias inesperadas de Automotivo na objetiva 09."
        )

    questao["texto"] = texto.replace(
        original,
        corrigido,
        1,
    )

    return questao
def corrigir_objetiva_32_2021(questao):
    """Corrige ligaturas da objetiva 32, pagina 35 do PDF."""

    if (
        questao.get("tipo_questao") != "objetiva"
        or questao.get("numero_questao") != 32
        or questao.get("origem", {}).get("pagina") != 35
    ):
        raise ValueError(
            "Questao inesperada para a correcao da objetiva 32."
        )

    texto = questao.get("texto")
    alternativas = questao.get("alternativas")

    if (
        not isinstance(texto, str)
        or not isinstance(alternativas, list)
        or len(alternativas) != 5
        or any(not isinstance(a, dict) for a in alternativas)
        or [a.get("letra") for a in alternativas] != list("ABCDE")
        or any(not isinstance(a.get("texto"), str) for a in alternativas)
    ):
        raise ValueError("Estrutura da objetiva 32 inesperada.")

    # Original, corrigido, quantidade esperada.
    correcoes = [
        ("veri\ufb01carTodos()", "verificarTodos()", 1),
        ("de\ufb01nirVaga()", "definirVaga()", 2),
        ("vaga de\ufb01nida", "vaga definida", 1),
    ]

    # Confere todas as ocorrencias antes de modificar o texto.
    for original, _, quantidade in correcoes:
        if texto.count(original) != quantidade:
            raise ValueError(
                "Ocorrencia inesperada na objetiva 32: "
                f"{original!r}"
            )

    if texto.count("\ufb01") != 4:
        raise ValueError(
            "Quantidade inesperada de ligaturas na objetiva 32."
        )

    for original, corrigido, _ in correcoes:
        texto = texto.replace(original, corrigido)

    questao["texto"] = texto

    return questao
def corrigir_discursiva_01_2021(questao):
    """Corrige a extracao da discursiva 01 de Formacao Geral de 2021."""

    if (
        questao.get("tipo_questao") != "discursiva"
        or questao.get("numero_questao") != 1
        or questao.get("origem", {}).get("pagina") != 2
        or questao.get("origem", {}).get("arquivo") != "enade_2021_sistemas_de_informacao_prova.pdf"
    ):
        raise ValueError(
            "Questao inesperada para a correcao da discursiva 01."
        )

    texto = questao.get("texto")

    if not isinstance(texto, str):
        raise ValueError(
            "Enunciado da discursiva 01 ausente ou invalido."
        )

    # Original, corrigido, quantidade esperada.
    correcoes = [
        ("tEXtO ii", "TEXTO II", 1),
        ("tEXtO i", "TEXTO I", 1),
        ("discuti r", "discutir", 1),
        ("justifi car", "justificar", 1),
        ("ati vidades", "atividades", 2),
        ("semi\u00f3ti cas", "semi\u00f3ticas", 1),
        ("remeti dos", "remetidos", 1),
        ("semioti za\u00e7\u00e3o", "semiotiza\u00e7\u00e3o", 1),
        ("questi ona", "questiona", 1),
        ("debati dos", "debatidos", 1),
        ("Cap\u00edtulo i", "Cap\u00edtulo I", 1),
        ("Coleti vos", "Coletivos", 1),
        ("disti n\u00e7\u00e3o", "distin\u00e7\u00e3o", 1),
        ("ati vidade", "atividade", 1),
        ("cient\u00ed fi ca", "cient\u00edfica", 1),
        ("educati vas", "educativas", 1),
        ("garanti r", "garantir", 1),
        ("art\u00ed stica", "art\u00edstica", 1),
        (
            "direito, arte e liberdade.",
            "Direito, arte e liberdade.",
            1,
        ),
    ]

    texto_corrigido = texto
    total = 0

    for original, corrigido, quantidade in correcoes:
        encontrado = texto_corrigido.count(original)

        if encontrado != quantidade:
            raise ValueError(
                "Ocorrencia inesperada na discursiva 01: "
                f"{original!r}. Esperado: {quantidade}, "
                f"encontrado: {encontrado}."
            )

        texto_corrigido = texto_corrigido.replace(
            original, corrigido
        )
        total += encontrado

    if total != 20:
        raise ValueError(
            f"Total inesperado de correcoes: {total}."
        )

    questao["texto"] = texto_corrigido

    return questao

def main():
    paginas = extrair_paginas(PDF)

    mapeadas = mapear_questoes_prova(paginas, str(PDF))

    planos = planejar_extracao_questoes(
        mapeadas,
        len(paginas),
    )

    resultado = extrair_questoes_planejadas(
        paginas=paginas,
        planos=planos,
        caminho_pdf=str(PDF),
        arquivo_origem=PDF.name,
        continuacoes={
            ("objetiva", 5): (11, 6),
            ("objetiva", 29): (33, 30),
        },
    )

    if resultado["falhas"] or len(resultado["extraidas"]) != 40:
        raise RuntimeError(
            "Extracao incompleta. Verifique as falhas antes de exportar."
        )

        # Corrige a objetiva 01 de Formacao Geral com base no PDF original.
    questoes_01 = [
        questao for questao in resultado["extraidas"]
        if questao.get("tipo_questao") == "objetiva"
        and questao.get("numero_questao") == 1
        and questao.get("origem", {}).get("pagina") == 5
    ]

    if len(questoes_01) != 1:
        raise ValueError(
            "Objetiva 01 de 2021 nao encontrada de forma unica."
        )

    corrigir_objetiva_01_2021(questoes_01[0])

    # Corrige a objetiva 04 de Formacao Geral com base no PDF original.
    questoes_04 = [
        questao for questao in resultado["extraidas"]
        if questao.get("tipo_questao") == "objetiva"
        and questao.get("numero_questao") == 4
        and questao.get("origem", {}).get("pagina") == 9
    ]

    if len(questoes_04) != 1:
        raise ValueError(
            "Objetiva 04 de 2021 nao encontrada de forma unica."
        )

    corrigir_objetiva_04_2021(questoes_04[0])

        # Corrige o nome Automotivo na objetiva 09 de 2021.
    questoes_09 = [
        questao for questao in resultado["extraidas"]
        if questao.get("tipo_questao") == "objetiva"
        and questao.get("numero_questao") == 9
        and questao.get("origem", {}).get("pagina") == 17
    ]

    if len(questoes_09) != 1:
        raise ValueError(
            "Objetiva 09 de 2021 nao encontrada de forma unica."
        )

    corrigir_objetiva_09_2021(questoes_09[0])

        # Corrige as ligaturas do diagrama da objetiva 32 de 2021.
    questoes_32 = [
        questao for questao in resultado["extraidas"]
        if questao.get("tipo_questao") == "objetiva"
        and questao.get("numero_questao") == 32
        and questao.get("origem", {}).get("pagina") == 35
    ]

    if len(questoes_32) != 1:
        raise ValueError(
            "Objetiva 32 de 2021 nao encontrada de forma unica."
        )

    corrigir_objetiva_32_2021(questoes_32[0])

        # Corrige os problemas textuais da discursiva 01 de 2021.
    questoes_discursivas_01 = [
        questao for questao in resultado["extraidas"]
        if questao.get("tipo_questao") == "discursiva"
        and questao.get("numero_questao") == 1
        and questao.get("origem", {}).get("pagina") == 2
        and questao.get("origem", {}).get("arquivo")
        == "enade_2021_sistemas_de_informacao_prova.pdf"
    ]

    if len(questoes_discursivas_01) != 1:
        raise ValueError(
            "Discursiva 01 de 2021 nao encontrada de forma unica."
        )

    corrigir_discursiva_01_2021(questoes_discursivas_01[0])

    arquivos = salvar_questoes_json(
        resultado["extraidas"],
        SAIDA,
    )

    print(f"JSONs gerados: {len(arquivos)}")
    print(f"Diretorio: {SAIDA}")
    print(f"Questoes para revisao: {len(resultado['revisar'])}")

    for item in resultado["revisar"]:
        print(
            f"Revisar: {item['tipo_questao']} "
            f"{item['numero_questao']:02d}"
        )


if __name__ == "__main__":
    main()
