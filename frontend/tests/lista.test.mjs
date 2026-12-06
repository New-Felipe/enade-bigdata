import assert from 'node:assert/strict'
import { mock, test } from 'node:test'
import {
  adicionarQuestaoLista,
  obterListaQuestoes,
  removerQuestaoLista,
} from '../src/services/lista.ts'

test('consulta lista persistente com autenticação JWT', async () => {
  const lista = {
    session_id: 'sessao-teste-123',
    usuario: 'usuario-teste',
    total: 1,
    limite_itens: 100,
    ttl_segundos: 1800,
    criada_em: '2026-12-06T12:00:00',
    atualizada_em: '2026-12-06T12:00:00',
    questoes: ['enade-sistemas-de-informacao-2017-ce-obj-q24'],
    itens: [],
  }

  const fetchMock = mock.method(
    globalThis,
    'fetch',
    async () =>
      new Response(JSON.stringify(lista), {
        status: 200,
        headers: {
          'Content-Type': 'application/json',
        },
      }),
  )

  try {
    const resultado = await obterListaQuestoes('token-teste')

    assert.deepEqual(resultado, lista)
    assert.equal(fetchMock.mock.callCount(), 1)

    const chamada = fetchMock.mock.calls[0]

    assert.equal(
      chamada.arguments[0],
      '/api/lista?incluir_questoes=true',
    )

    assert.equal(
      chamada.arguments[1].headers.Authorization,
      'Bearer token-teste',
    )
  } finally {
    fetchMock.mock.restore()
  }
})

test('informa quando a autenticação da lista expira', async () => {
  const fetchMock = mock.method(
    globalThis,
    'fetch',
    async () => new Response(null, { status: 401 }),
  )

  try {
    await assert.rejects(
      obterListaQuestoes('token-expirado'),
      {
        message: 'Sessão expirada ou não autenticada.',
      },
    )

    assert.equal(fetchMock.mock.callCount(), 1)
  } finally {
    fetchMock.mock.restore()
  }
})

test('informa quando o serviço de listas está indisponível', async () => {
  const fetchMock = mock.method(
    globalThis,
    'fetch',
    async () => new Response(null, { status: 503 }),
  )

  try {
    await assert.rejects(
      obterListaQuestoes('token-teste'),
      {
        message: 'O serviço de listas está temporariamente indisponível.',
      },
    )

    assert.equal(fetchMock.mock.callCount(), 1)
  } finally {
    fetchMock.mock.restore()
  }
})

test('adiciona questão à lista persistente com JWT', async () => {
  const respostaApi = {
    session_id: 'sessao-teste-123',
    usuario: 'estudante1',
    total: 1,
    limite_itens: 50,
    ttl_segundos: 3600,
    criada_em: '2026-12-06T12:00:00',
    atualizada_em: '2026-12-06T12:00:00',
    questoes: ['enade-sistemas-de-informacao-2017-ce-obj-q24'],
    adicionada: true,
  }

  const fetchMock = mock.method(
    globalThis,
    'fetch',
    async () =>
      new Response(JSON.stringify(respostaApi), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
  )

  try {
    const resultado = await adicionarQuestaoLista(
      'enade-sistemas-de-informacao-2017-ce-obj-q24',
      'token-teste',
      'sessao-teste-123',
    )

    assert.deepEqual(resultado, respostaApi)
    assert.equal(fetchMock.mock.callCount(), 1)

    const chamada = fetchMock.mock.calls[0]

    assert.equal(chamada.arguments[0], '/api/lista/questoes')
    assert.equal(chamada.arguments[1].method, 'POST')
    assert.equal(
      chamada.arguments[1].headers.Authorization,
      'Bearer token-teste',
    )
    assert.equal(
      chamada.arguments[1].headers['Content-Type'],
      'application/json',
    )

    assert.deepEqual(JSON.parse(chamada.arguments[1].body), {
      questao_id: 'enade-sistemas-de-informacao-2017-ce-obj-q24',
      session_id: 'sessao-teste-123',
    })
  } finally {
    fetchMock.mock.restore()
  }
})

test('adiciona questão usando a sessão ativa do usuário', async () => {
  const respostaApi = {
    session_id: 'sessao-ativa-123',
    usuario: 'estudante1',
    total: 1,
    limite_itens: 50,
    ttl_segundos: 3600,
    criada_em: '2026-12-06T12:00:00',
    atualizada_em: '2026-12-06T12:00:00',
    questoes: ['enade-sistemas-de-informacao-2017-ce-obj-q24'],
    adicionada: true,
  }

  const fetchMock = mock.method(
    globalThis,
    'fetch',
    async () =>
      new Response(JSON.stringify(respostaApi), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
  )

  try {
    const resultado = await adicionarQuestaoLista(
      'enade-sistemas-de-informacao-2017-ce-obj-q24',
      'token-teste',
    )

    const chamada = fetchMock.mock.calls[0]

    assert.equal(fetchMock.mock.callCount(), 1)
    assert.equal(resultado.session_id, 'sessao-ativa-123')
    assert.deepEqual(JSON.parse(chamada.arguments[1].body), {
      questao_id: 'enade-sistemas-de-informacao-2017-ce-obj-q24',
    })
  } finally {
    fetchMock.mock.restore()
  }
})

test('remove questão da lista persistente com JWT', async () => {
  const respostaApi = {
    session_id: 'sessao-teste-123',
    usuario: 'estudante1',
    total: 0,
    limite_itens: 50,
    ttl_segundos: 3600,
    criada_em: '2026-12-06T12:00:00',
    atualizada_em: '2026-12-06T12:05:00',
    questoes: [],
  }

  const fetchMock = mock.method(
    globalThis,
    'fetch',
    async () =>
      new Response(JSON.stringify(respostaApi), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
  )

  try {
    const resultado = await removerQuestaoLista(
      'enade-sistemas-de-informacao-2017-ce-obj-q24',
      'token-teste',
      'sessao-teste-123',
    )

    assert.deepEqual(resultado, respostaApi)
    assert.equal(fetchMock.mock.callCount(), 1)

    const chamada = fetchMock.mock.calls[0]

    assert.equal(
      chamada.arguments[0],
      '/api/lista/questoes/enade-sistemas-de-informacao-2017-ce-obj-q24?session_id=sessao-teste-123',
    )
    assert.equal(chamada.arguments[1].method, 'DELETE')
    assert.equal(
      chamada.arguments[1].headers.Authorization,
      'Bearer token-teste',
    )
  } finally {
    fetchMock.mock.restore()
  }
})
