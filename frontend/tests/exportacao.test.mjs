import assert from 'node:assert/strict'
import { mock, test } from 'node:test'
import {
  exportarListaJSON,
  exportarListaPDF,
} from '../src/services/exportacao.ts'

test('exporta lista persistente em JSON com autenticação JWT', async () => {
  const conteudo = {
    total: 1,
    questoes: [
      {
        id: 'enade-sistemas-de-informacao-2017-ce-obj-q24',
      },
    ],
  }

  const fetchMock = mock.method(
    globalThis,
    'fetch',
    async () =>
      new Response(JSON.stringify(conteudo), {
        status: 200,
        headers: {
          'Content-Type': 'application/json; charset=utf-8',
        },
      }),
  )

  try {
    const arquivo = await exportarListaJSON('token-teste')

    assert.ok(arquivo instanceof Blob)
    assert.deepEqual(JSON.parse(await arquivo.text()), conteudo)
    assert.equal(fetchMock.mock.callCount(), 1)

    const chamada = fetchMock.mock.calls[0]

    assert.equal(
      chamada.arguments[0],
      '/api/lista/exportar/json',
    )
    assert.equal(chamada.arguments[1].method, 'GET')
    assert.equal(
      chamada.arguments[1].headers.Authorization,
      'Bearer token-teste',
    )
  } finally {
    fetchMock.mock.restore()
  }
})

test('rejeita exportação JSON sem autenticação válida', async () => {
  const fetchMock = mock.method(
    globalThis,
    'fetch',
    async () => new Response(null, { status: 401 }),
  )

  try {
    await assert.rejects(
      exportarListaJSON('token-expirado'),
      {
        message: 'Sessão expirada ou não autenticada.',
      },
    )

    assert.equal(fetchMock.mock.callCount(), 1)
  } finally {
    fetchMock.mock.restore()
  }
})

test('rejeita exportação JSON de lista vazia ou acima do limite', async () => {
  const fetchMock = mock.method(
    globalThis,
    'fetch',
    async () => new Response(null, { status: 422 }),
  )

  try {
    await assert.rejects(
      exportarListaJSON('token-teste'),
      {
        message: 'A lista está vazia ou excede o limite de exportação.',
      },
    )

    assert.equal(fetchMock.mock.callCount(), 1)
  } finally {
    fetchMock.mock.restore()
  }
})

test('rejeita exportação quando a API retorna conteúdo que não é JSON', async () => {
  const fetchMock = mock.method(
    globalThis,
    'fetch',
    async () =>
      new Response('<html>Erro inesperado</html>', {
        status: 200,
        headers: {
          'Content-Type': 'text/html',
        },
      }),
  )

  try {
    await assert.rejects(
      exportarListaJSON('token-teste'),
      {
        message: 'O servidor retornou um arquivo JSON inválido.',
      },
    )

    assert.equal(fetchMock.mock.callCount(), 1)
  } finally {
    fetchMock.mock.restore()
  }
})

test('exporta lista persistente em PDF com autenticação JWT', async () => {
  const conteudoPDF = '%PDF-1.4\nPDF de teste'

  const fetchMock = mock.method(
    globalThis,
    'fetch',
    async () =>
      new Response(conteudoPDF, {
        status: 200,
        headers: {
          'Content-Type': 'application/pdf',
        },
      }),
  )

  try {
    const arquivo = await exportarListaPDF('token-teste')

    assert.ok(arquivo instanceof Blob)
    assert.equal(arquivo.type, 'application/pdf')
    assert.equal(await arquivo.text(), conteudoPDF)
    assert.equal(fetchMock.mock.callCount(), 1)

    const chamada = fetchMock.mock.calls[0]

    assert.equal(
      chamada.arguments[0],
      '/api/lista/exportar/pdf',
    )
    assert.equal(chamada.arguments[1].method, 'GET')
    assert.equal(
      chamada.arguments[1].headers.Authorization,
      'Bearer token-teste',
    )
  } finally {
    fetchMock.mock.restore()
  }
})

test('rejeita exportação PDF sem autenticação válida', async () => {
  const fetchMock = mock.method(
    globalThis,
    'fetch',
    async () => new Response(null, { status: 401 }),
  )

  try {
    await assert.rejects(
      exportarListaPDF('token-expirado'),
      {
        message: 'Sessão expirada ou não autenticada.',
      },
    )

    assert.equal(fetchMock.mock.callCount(), 1)
  } finally {
    fetchMock.mock.restore()
  }
})

test('rejeita exportação quando a API não retorna PDF', async () => {
  const fetchMock = mock.method(
    globalThis,
    'fetch',
    async () =>
      new Response('Conteúdo inválido', {
        status: 200,
        headers: {
          'Content-Type': 'text/plain',
        },
      }),
  )

  try {
    await assert.rejects(
      exportarListaPDF('token-teste'),
      {
        message: 'O servidor retornou um arquivo PDF inválido.',
      },
    )

    assert.equal(fetchMock.mock.callCount(), 1)
  } finally {
    fetchMock.mock.restore()
  }
})
