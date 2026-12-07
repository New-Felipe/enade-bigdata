import type { Questao } from '../types/questao'

export interface SessaoLista {
  session_id: string
  usuario: string
  total: number
  limite_itens: number
  ttl_segundos: number
  criada_em: string
  atualizada_em: string
  questoes: string[]
  itens?: Questao[] | null
}

export async function obterListaQuestoes(
  token: string,
): Promise<SessaoLista> {
  const resposta = await fetch(
    '/api/lista?incluir_questoes=true',
    {
      headers: {
        Authorization: `Bearer ${token}`,
      },
    },
  )

  if (!resposta.ok) {
    if (resposta.status === 401) {
      throw new Error('Sessão expirada ou não autenticada.')
    }

    if (resposta.status === 503) {
      throw new Error(
        'O serviço de listas está temporariamente indisponível.',
      )
    }

    throw new Error('Não foi possível carregar a lista de questões.')
  }

  return (await resposta.json()) as SessaoLista
}

export interface RespostaAdicionarQuestaoLista extends SessaoLista {
  adicionada: boolean
}

export async function adicionarQuestaoLista(
  questaoId: string,
  token: string,
  sessionId?: string,
): Promise<RespostaAdicionarQuestaoLista> {
  const resposta = await fetch('/api/lista/questoes', {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${token}`,
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({
      questao_id: questaoId,
      ...(sessionId ? { session_id: sessionId } : {}),
    }),
  })

  if (!resposta.ok) {
    if (resposta.status === 401) {
      throw new Error('Sessão expirada ou não autenticada.')
    }

    if (resposta.status === 403) {
      throw new Error('Acesso negado à lista solicitada.')
    }

    if (resposta.status === 404) {
      throw new Error('Questão não encontrada no acervo.')
    }

    if (resposta.status === 422) {
      throw new Error('Questão inválida ou limite da lista excedido.')
    }

    if (resposta.status === 503) {
      throw new Error(
        'O serviço de listas está temporariamente indisponível.',
      )
    }

    throw new Error('Não foi possível adicionar a questão à lista.')
  }

  return (await resposta.json()) as RespostaAdicionarQuestaoLista
}

export async function removerQuestaoLista(
  questaoId: string,
  token: string,
  sessionId?: string,
): Promise<SessaoLista> {
  const parametros = sessionId
    ? `?session_id=${encodeURIComponent(sessionId)}`
    : ''

  const resposta = await fetch(
    `/api/lista/questoes/${encodeURIComponent(questaoId)}${parametros}`,
    {
      method: 'DELETE',
      headers: {
        Authorization: `Bearer ${token}`,
      },
    },
  )

  if (!resposta.ok) {
    if (resposta.status === 401) {
      throw new Error('Sessão expirada ou não autenticada.')
    }

    if (resposta.status === 403) {
      throw new Error('Acesso negado à lista solicitada.')
    }

    if (resposta.status === 404) {
      throw new Error('Questão ou sessão não encontrada.')
    }

    if (resposta.status === 503) {
      throw new Error(
        'O serviço de listas está temporariamente indisponível.',
      )
    }

    throw new Error('Não foi possível remover a questão da lista.')
  }

  return (await resposta.json()) as SessaoLista
}
