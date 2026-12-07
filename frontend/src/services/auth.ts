export type Perfil = 'estudante' | 'professor'

export interface RespostaLogin {
  access_token: string
  token_type: 'bearer'
  expires_in: number
  username: string
  perfis: Perfil[]
}

export async function realizarLogin(
  username: string,
  password: string,
): Promise<RespostaLogin> {
  const resposta = await fetch('/api/auth/login', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({ username, password }),
  })

  if (!resposta.ok) {
    if (resposta.status === 401) {
      throw new Error('Usuário ou senha inválidos.')
    }

    if (resposta.status === 503) {
      throw new Error('Serviço de autenticação temporariamente indisponível.')
    }

    throw new Error('Não foi possível realizar o login.')
  }

  return (await resposta.json()) as RespostaLogin
}