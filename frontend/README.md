# ENADE Big Data — Frontend

Interface web para pesquisa, visualização e organização de questões do Exame Nacional de Desempenho dos Estudantes (ENADE).

Desenvolvida com **React, TypeScript e Vite**, consumindo a API REST do projeto ENADE Big Data.

## 1. Requisitos

- Node.js e npm.
- Python e dependências do backend instaladas no ambiente virtual `.venv`.
- Docker Desktop.
- Elasticsearch, Redis e OpenLDAP configurados pelo `docker-compose.yml` da raiz do projeto.
- Arquivo `.env` configurado com as variáveis necessárias para a API e a autenticação.

## 2. Executando o projeto

Os comandos abaixo consideram o Windows PowerShell.

### 2.1. Iniciar os serviços Docker

Na raiz do repositório, execute:

```powershell
docker compose up -d elasticsearch redis openldap
```

Os serviços utilizados são:

- Elasticsearch: armazenamento e busca das questões.
- Redis: gerenciamento das listas persistentes.
- OpenLDAP: autenticação dos usuários.

Verifique os containers:

```powershell
docker ps
```

### 2.2. Iniciar a API REST

Na raiz do repositório, configure o arquivo `.env`
com as variáveis necessárias para os serviços.

Nunca versione senhas, tokens ou certificados privados.

Inicie a API:

```powershell
.\.venv\Scripts\python.exe -c "from dotenv import load_dotenv; load_dotenv(); import uvicorn; uvicorn.run('api.main:app', host='127.0.0.1', port=8001)"
```

A API ficará disponível em:

`http://127.0.0.1:8001`

O Elasticsearch deve conter questões indexadas para que
as pesquisas retornem resultados.

### 2.3. Iniciar o frontend

Abra outro terminal e execute:

```powershell
cd frontend
npm install
npm run dev -- --host 127.0.0.1 --port 5174 --strictPort
```

Acesse:

`http://127.0.0.1:5174/`

O frontend utiliza o proxy do Vite para se comunicar
com a API REST na porta 8001.


## 3. Integração com a API

O frontend utiliza o proxy de desenvolvimento configurado em `vite.config.ts`.

As requisições para `/api` são encaminhadas ao FastAPI em `http://127.0.0.1:8001`.

Endpoints utilizados:

| Método | Endpoint | Finalidade |
|---|---|---|
| POST | `/api/auth/login` | Autenticação LDAP/JWT |
| GET | `/api/questoes` | Pesquisa textual, filtros e paginação |
| GET | `/api/questoes/{questao_id}` | Consulta detalhada |
| GET | `/api/lista` | Consulta da lista persistente no Redis |
| POST | `/api/lista/questoes` | Adição de questão à lista |
| DELETE | `/api/lista/questoes/{questao_id}` | Remoção de questão |
| GET | `/api/lista/exportar/json` | Exportação JSON |
| GET | `/api/lista/exportar/pdf` | Exportação PDF |
| GET | `/health` | Verificação da API |

O endpoint `/api/estatisticas` também está disponível no backend, mas ainda não foi integrado à interface.

O proxy do Vite funciona durante o desenvolvimento local. A implantação em produção exige configuração própria para acesso à API.


## 4. Funcionalidades

- Login e logout com autenticação LDAP/JWT.
- Perfis Estudante e Professor, com permissões específicas.
- Busca textual de questões ENADE.
- Filtros combinados por ano, curso, área, tipo de conteúdo e tipo de questão.
- Paginação e estados de carregamento, erro e ausência de resultados.
- Exibição de enunciados, alternativas e metadados.
- Visualização de imagens disponibilizadas pela API com autenticação.
- Consulta detalhada das questões.
- Adição e remoção de questões em lista persistente no Redis.
- Recuperação da lista ao realizar login.
- Exportação de questões em JSON e PDF pelo backend.
- Exportação com gabarito para professores autorizados.
- Layout responsivo com adaptação dos filtros e botões para telas menores.

## 5. Limitações e observações

- Os resultados dependem das questões existentes no índice Elasticsearch.
- No ambiente local verificado em 06/12/2026, havia duas questões indexadas: uma de 2017 e uma de 2023. Não havia questões de 2021.
- Imagens são suportadas quando disponibilizadas pela API. A apresentação de fórmulas, tabelas e diagramas complexos ainda precisa de validação específica.
- O proxy do Vite é utilizado no desenvolvimento. A implantação em produção exige configuração própria para comunicação com a API.
- A autorização efetiva é realizada pelo backend; a ocultação de controles no frontend é complementar.

## 6. Validação

Na pasta `frontend`, execute:

```powershell
npm run lint
npm run build
npm test
```

A validação realizada em 06/12/2026 apresentou:

- ESLint aprovado.
- Build TypeScript/Vite aprovado.
- 22 testes automatizados aprovados.
- Exportação JSON e PDF validada com os perfis Estudante e Professor.
- Exportação com gabarito confirmada para Professor.
- Verificação visual inicial da interface em modo móvel.

## 7. Organização do código

- `src/App.tsx`: interface principal e estados da aplicação.
- `src/App.css`: estilos da interface.
- `src/index.css`: estilos globais.
- `src/services/questoes.ts`: comunicação com a API de questões.
- `src/types/questao.ts`: interfaces TypeScript.
- `vite.config.ts`: configuração do Vite e proxy de desenvolvimento.

## 8. Acompanhamento

Desenvolvimento relacionado à **Issue #52 — Implementar interface web para busca e gerenciamento de questões ENADE**.

Repositório: https://github.com/New-Felipe/enade-bigdata

Branch de desenvolvimento: `feat/issue-52-frontend`.