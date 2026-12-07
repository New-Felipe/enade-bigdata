import type { Questao, RespostaBuscaQuestoes } from '../types/questao'

export interface FiltrosBusca {
  ano?: number
  curso?: string
  tipo_questao?: 'objetiva' | 'discursiva'
  area?: string
  tipo_conteudo?: 'FG' | 'CE'
  limite?: number
  pagina?: number
}

export async function buscarQuestoes(
  termo: string,
  filtros: FiltrosBusca = {},
  token?: string,
): Promise<RespostaBuscaQuestoes> {
  const termoNormalizado = termo.trim()

  if (!termoNormalizado) {
    throw new Error('Informe um termo para pesquisar.')
  }

  const parametros = new URLSearchParams({
    termo: termoNormalizado,
  })

  if (filtros.ano !== undefined) {
    parametros.set('ano', String(filtros.ano))
  }

  if (filtros.curso?.trim()) {
    parametros.set('curso', filtros.curso.trim())
  }

  if (filtros.tipo_questao) {
    parametros.set('tipo_questao', filtros.tipo_questao)
  }

  if (filtros.area) {
  parametros.set('area', filtros.area)
  }

  if (filtros.tipo_conteudo) {
    parametros.set('tipo_conteudo', filtros.tipo_conteudo)
  }

  if (filtros.limite !== undefined) {
    parametros.set('limite', String(filtros.limite))
  }

  if (filtros.pagina !== undefined) {
  parametros.set('pagina', String(filtros.pagina))
  }

  const resposta = await fetch(
    `/api/questoes?${parametros.toString()}`,
    {
      headers: token
        ? { Authorization: `Bearer ${token}` }
        : {},
    },
  )

  if (!resposta.ok) {
    if (resposta.status === 503) {
      throw new Error(
        'O serviço de busca está temporariamente indisponível.',
      )
    }

    throw new Error('Não foi possível pesquisar as questões.')
  }

  return (await resposta.json()) as RespostaBuscaQuestoes
}


export async function obterQuestaoPorId(
  id: string,
  token?: string,
): Promise<Questao> {
  const resposta = await fetch(
    `/api/questoes/${encodeURIComponent(id)}`,
    {
      headers: token
        ? { Authorization: `Bearer ${token}` }
        : {},
    },
  )

  if (!resposta.ok) {
    if (resposta.status === 404) {
      throw new Error('Questão não encontrada.')
    }

    if (resposta.status === 503) {
      throw new Error('O serviço de busca está temporariamente indisponível.')
    }

    throw new Error('Não foi possível carregar os detalhes da questão.')
  }

  return (await resposta.json()) as Questao
}

export function obterUrlImagemQuestao(
  questaoId: string,
  caminhoImagem: string,
): string {
  const nomeArquivo = caminhoImagem.split('/').pop()

  if (!nomeArquivo || !/^imagens\/[^/\\]+\.(png|jpe?g|webp)$/i.test(caminhoImagem)) {
    throw new Error('Caminho de imagem inválido.')
  }

  return `/api/questoes/${encodeURIComponent(questaoId)}/imagens/${encodeURIComponent(nomeArquivo)}`
}

export async function carregarImagemQuestao(
  questaoId: string,
  caminhoImagem: string,
  token: string,
): Promise<string> {
  const url = obterUrlImagemQuestao(questaoId, caminhoImagem)

  const resposta = await fetch(url, {
    headers: {
      Authorization: `Bearer ${token}`,
    },
  })

  if (!resposta.ok) {
    throw new Error('Não foi possível carregar a imagem da questão.')
  }

  const imagem = await resposta.blob()

  if (!imagem.type.startsWith('image/')) {
    throw new Error('O servidor retornou um arquivo de imagem inválido.')
  }

  return URL.createObjectURL(imagem)
}