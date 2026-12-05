# ENADE Big Data — Frontend

Interface web para pesquisa, visualização e organização de questões do Exame Nacional de Desempenho dos Estudantes (ENADE).

Desenvolvida com **React, TypeScript e Vite**, consumindo a API REST do projeto ENADE Big Data.

## 1. Requisitos

- Node.js e npm.
- Python e dependências do backend instaladas no ambiente virtual `.venv`.
- Docker Desktop.
- Elasticsearch configurado pelo `docker-compose.yml` da raiz do projeto.

## 2. Executando o projeto

Os comandos abaixo consideram o Windows PowerShell.

### 2.1. Iniciar o Elasticsearch

Na raiz do repositório:

```powershell
docker compose up -d elasticsearch
```

Verificar a disponibilidade:

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:9200"
```

### 2.2. Iniciar a API REST

Na raiz do repositório:

```powershell
.\.venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8001
```

A API ficará disponível em `http://127.0.0.1:8001`.

O Elasticsearch precisa estar acessível e conter o índice de questões para que as pesquisas retornem resultados.

### 2.3. Iniciar o frontend

Abra outro terminal:

```powershell
cd frontend
npm.cmd install
npm.cmd run dev -- --host 127.0.0.1 --port 5175 --strictPort
```

Acesse:

`http://127.0.0.1:5175/`

As portas 8001 e 5175 foram escolhidas para evitar conflitos com outros projetos locais.

## 3. Integração com a API

O frontend utiliza o proxy de desenvolvimento configurado em `vite.config.ts`.

As requisições para `/api` são encaminhadas ao FastAPI em `http://127.0.0.1:8001`.

Endpoints utilizados:

| Método | Endpoint | Finalidade |
|---|---|---|
| GET | `/api/questoes` | Pesquisa textual e filtros |
| GET | `/api/questoes/{questao_id}` | Consulta detalhada |
| GET | `/health` | Verificação da API |

O endpoint `/api/estatisticas` também está disponível no backend, mas ainda não foi integrado à interface.

O proxy do Vite funciona durante o desenvolvimento local. A implantação em produção exige configuração própria para acesso à API.

## 4. Funcionalidades

- Pesquisa textual de questões do ENADE.
- Filtros combinados por ano, curso e tipo de questão.
- Seleção do limite de resultados, até 50 questões.
- Exibição de texto-base, enunciado e alternativas.
- Consulta detalhada por identificador.
- Lista temporária de questões selecionadas.
- Adição e remoção de questões, sem duplicatas.
- Exportação local da lista em JSON.
- Estados básicos de carregamento, erro e ausência de resultados.
- Layout responsivo.

## 5. Limitações atuais

- A API de pesquisa ainda não disponibiliza paginação por página ou deslocamento.
- A lista de questões é mantida apenas na memória do navegador e não possui persistência no Redis.
- A exportação JSON é realizada localmente, sem endpoint de exportação.
- A exportação PDF ainda não está implementada.
- Login, logout e permissões por perfil dependem da integração com os mecanismos de autenticação e autorização do backend.
- A interface ainda não oferece filtros por área e tipo de conteúdo.
- A renderização de conteúdos especiais, como imagens, fórmulas, tabelas e diagramas, precisa de validação e implementação adicional.

## 6. Validação

Na pasta `frontend`, execute:

```powershell
npm.cmd run build
npm.cmd run lint
```

O primeiro comando valida o TypeScript e gera os arquivos de produção em `dist/`.

O segundo executa o ESLint.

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