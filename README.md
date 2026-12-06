
# ENADE Big Data

Plataforma distribuída para processamento, indexação e busca sobre o acervo histórico de provas do ENADE.

O projeto tem como objetivo transformar provas em PDF em documentos estruturados e pesquisáveis, utilizando processamento distribuído, mensageria, indexação full-text, cache e autenticação com perfis de acesso.

## Arquitetura do projeto

Fluxo principal:

PDFs → Extração e Estruturação → Apache Kafka → Elasticsearch → API / Redis → Cliente Web

O Apache Kafka é responsável pelo transporte das questões estruturadas entre os serviços.

### Pipeline Kafka

1. O produtor publica questões ENADE em formato JSON.
2. As mensagens são enviadas ao tópico `enade-questoes`.
3. O consumidor recebe e valida os documentos.
4. Mensagens inválidas são encaminhadas à Dead Letter Queue (DLQ).
5. Questões válidas são indexadas no Elasticsearch utilizando o campo `id` como identificador determinístico (`_id`).
6. O consumidor confirma os offsets somente após o envio à DLQ ou a indexação bem-sucedida.

A integração inicial com o Elasticsearch (indexação, busca por enunciado, filtros por ano/curso/tipo e agregações) está implementada na etapa atual da Issue #49; evoluções adicionais de busca e filtros permanecem previstas para entregas posteriores.

### Segurança implementada (Issue #51)

- **OpenLDAP com TLS obrigatório** (`ldaps://` e StartTLS) para autenticação de usuários (`ou=users`) e resolução de perfis (`cn=estudantes`, `cn=professores` em `ou=groups`).
- **FastAPI com autenticação LDAP + JWT HS256 de curta duração + RBAC** (`estudante` e `professor`), rate limiting contra força bruta e documentação OpenAPI com `BearerAuth`.
- **MIT Kerberos KDC (`ENADE.LOCAL`)** em Docker com keytabs protegidos para autenticação serviço-a-serviço.
- **Apache Kafka seguro (`docker-compose.security.yml`)** com `SASL_SSL` + `GSSAPI` (TLS com verificação estrita de hostname + autenticação Kerberos + SPN dedicado por listener `kafka/kafka-krb5` e `kafka/localhost`) em todos os listeners (`INTERNAL`, `EXTERNAL`, `CONTROLLER`), keytabs isolados em volumes dedicados por serviço e ACLs de menor privilégio (`StandardAuthorizer`, deny-by-default).
- **Clientes Python Kerberos/GSSAPI isolados (`security/python-client/`)** em container Linux com `gssapi`, `krb5-user`, CA pública e keytab exclusivo por serviço para execução real de `producer/publicar_questao.py` e `consumer/consumir_questoes.py`.
- **Elasticsearch seguro (`docker-compose.security.yml`)** com `xpack.security.enabled=true`, HTTPS TLS (CA RFC 5280 verificada) e bootstrap idempotente (`elasticsearch-sec-bootstrap`) criando as roles e contas de menor privilégio `svc_api` (`enade_api_reader`) e `svc_consumer` (`enade_consumer_writer`) — alternativa oficial suportada na licença Basic, pois o realm Kerberos nativo do Elasticsearch exige licença comercial Platinum/Enterprise.

## Tecnologias

- Python
- PyMuPDF 2.1
- Apache Kafka 3.9.1
- kafka-python 3.0.13
- JSON Schema / jsonschema 4.26.0
- SQLite
- Elasticsearch 8.15.3 / elasticsearch 8.15.1
- Redis
- Docker / Docker Compose
- OpenLDAP 2.5 (TLS/StartTLS) e `ldap3 2.9.1`
- JWT (`PyJWT 2.10.1`) e RBAC (Estudante / Professor)
- MIT Kerberos KDC (realm `ENADE.LOCAL`, SASL/GSSAPI)
- FastAPI 0.165.0 / Uvicorn 0.54.0 / Pydantic
- HTTPX 0.28.1 (testes HTTP)
- Frontend web (em desenvolvimento na Issue #52 / PR #60 — pendente de integração na Fase 2 da Issue #54)

## Estrutura do projeto

```text
.
├── api/
│   ├── auth/
│   │   ├── __init__.py
│   │   ├── config.py
│   │   ├── dependencies.py
│   │   ├── ldap_client.py
│   │   ├── models.py
│   │   ├── rate_limit.py
│   │   ├── routes.py
│   │   └── tokens.py
│   ├── __init__.py
│   ├── cache.py
│   ├── complemento_routes.py
│   ├── config.py
│   ├── elasticsearch_client.py
│   ├── exportacao.py
│   ├── main.py
│   ├── redis_client.py
│   ├── routes.py
│   ├── schemas.py
│   └── sessoes.py
├── benchmarks/
│   └── issue53/
├── consumer/
│   ├── consultas.py
│   ├── consumir_questoes.py
│   ├── dlq.py
│   ├── idempotencia.py
│   └── indexacao.py
├── data/
│   ├── catalogo.json
│   ├── processed/
│   └── raw/
├── docs/
│   ├── elasticsearch/
│   │   └── indice-questoes.json
│   ├── entrega_final/
│   │   ├── arquitetura_e_integracao.md
│   │   ├── matriz_requisitos_issue54.md
│   │   └── roteiro_demonstracao_backend.md
│   ├── evidencias/
│   │   ├── issue53/
│   │   └── validacao_documental_issue47.csv
│   ├── exemplos/
│   ├── schemas/
│   └── modelo-questao.md
├── extractor/
│   ├── exemplos/
│   │   ├── discursiva_01.json
│   │   └── objetiva_01.json
│   ├── extractor.py
│   ├── gerador_json.py
│   ├── gerar_canonicos.py
│   ├── gerar_canonicos_2017.py
│   ├── gerar_questoes.py
│   ├── gerar_questoes_2017.py
│   ├── requirements.txt
│   └── segmenter.py
├── frontend/                   # Em desenvolvimento na Issue #52 (PR #60)
├── producer/
│   ├── publicar_lote_canonico.py
│   └── publicar_questao.py
├── scripts/
│   └── validar_modelo.py
├── security/
│   ├── elasticsearch/
│   │   ├── bootstrap_security.sh
│   │   └── generate_certs.sh
│   ├── kerberos/
│   │   ├── Dockerfile
│   │   ├── configure_kafka_acls.sh
│   │   ├── entrypoint.sh
│   │   ├── generate_kafka_tls.sh
│   │   ├── jaas/
│   │   ├── kdc.conf
│   │   └── krb5.conf
│   ├── ldap/
│   │   ├── Dockerfile
│   │   ├── bootstrap.example.ldif
│   │   └── entrypoint.sh
│   └── python-client/
│       ├── Dockerfile
│       └── requirements-gssapi.txt
├── tests/
│   ├── test_api.py
│   ├── test_auth_rbac.py
│   ├── test_benchmarks_issue53.py
│   ├── test_consultas_elasticsearch.py
│   ├── test_consumer_kafka.py
│   ├── test_integracao_ldap_real.py
│   ├── test_integracao_pipeline_issue54.py
│   ├── test_mapping_elasticsearch.py
│   ├── test_redis_sessoes_exportacao.py
│   ├── test_segmenter.py
│   └── test_seguranca_servicos.py
├── .env.example
├── .gitignore
├── docker-compose.bench53.yml
├── docker-compose.security.yml
├── docker-compose.yml
├── requirements.txt
└── README.md
```

## Funcionalidades implementadas

### Modelo estruturado de questões

- Modelo JSON para questões objetivas e discursivas.
- Validação com JSON Schema.
- Validações semânticas adicionais.
- Exemplos de documentos ENADE.

### Extração e segmentação de questões — Issue #3

- Extração textual de PDFs do ENADE com PyMuPDF.
- Segmentação de questões objetivas e discursivas (incluindo múltiplas páginas e duas colunas).
- Identificação de alternativas A–E quando reconhecíveis e sinalização de casos para revisão.
- Exportação de arquivos JSON intermediários individuais com rastreabilidade de arquivo e página de origem.
- Exclusão de páginas de rascunho e do questionário de percepção da prova.
- Suíte automatizada de testes de regressão.

Os documentos gerados diretamente pela segmentação (Issue #3) são intermediários; a conversão para o Schema canônico, associação de gabarito e recuperação de imagens foram implementadas na Issue #47 (`extractor/gerar_canonicos.py` e `extractor/gerar_canonicos_2017.py`).

### Mensageria com Apache Kafka — Issue #48

- Produtor de questões estruturadas em JSON.
- Consumidor com validação das mensagens.
- Tópico principal `enade-questoes`.
- Dead Letter Queue `enade-questoes-dlq`.
- Particionamento por chave da mensagem.
- Grupo de consumidores `enade-validacao`.
- Deduplicação local com SQLite.
- Confirmação manual de offsets por partição.
- Tratamento de falhas no envio à DLQ.
- Recuperação após falha controlada.
- Logs estruturados de publicação e consumo.
- Testes automatizados do consumidor.

A deduplicação local com SQLite foi desenvolvida como protótipo na Issue #48.
Na implementação atual, o consumidor utiliza o Elasticsearch como destino
de persistência, identificando os documentos pelo ID da questão.

### Indexação e consultas com Elasticsearch — Issue #49

- Elasticsearch 8.15.3 executado em contêiner Docker.
- Índice `enade-questoes` com mapping estruturado.
- Analisador `brazilian` para pesquisas textuais em português.
- Integração entre consumidor Kafka e Elasticsearch.
- Validação das questões antes da indexação.
- Identificadores determinísticos para evitar documentos duplicados.
- Atualização do documento quando o mesmo ID é reprocessado.
- Confirmação manual do offset após indexação bem-sucedida.
- Preservação do offset em caso de falha na indexação.
- Recuperação de mensagens pendentes após falhas.
- Busca textual por enunciado com pontuação de relevância.
- Filtros combinados por ano, curso e tipo de questão.
- Highlight para destacar os termos encontrados.
- Agregações estatísticas por ano, curso e tipo de questão.
- Testes automatizados de consultas e integração com Kafka.

### API REST com FastAPI — Issue #50 (primeira entrega)

- Aplicação HTTP em FastAPI com schemas Pydantic aderentes ao modelo canônico de questões ENADE.
- Reaproveitamento direto das consultas e agregações em `consumer/consultas.py` e do índice `enade-questoes`.
- Endpoint `GET /health` para verificação de disponibilidade da API, independente do Elasticsearch.
- Endpoint `GET /api/questoes` para busca textual por enunciado com filtros opcionais (`ano`, `curso`, `tipo_questao`), `limite` (padrão 10, máximo 50), `score` e `highlight`.
- Endpoint `GET /api/questoes/{questao_id}` para recuperação individual por identificador, com validação de formato e retorno HTTP 404 para questões inexistentes.
- Endpoint `GET /api/estatisticas` para agregações por ano, curso e tipo de questão.
- Tratamento controlado de erros HTTP (404, 422, 503 e 500) sem exposição de stack traces ou dados sensíveis; HTTP 503 indica indisponibilidade do Elasticsearch ou ausência/indisponibilidade do índice `enade-questoes`.
- Configuração por variáveis de ambiente para URL, timeout e retentativas do cliente Elasticsearch.
- Documentação interativa OpenAPI/Swagger (`/docs` e `/openapi.json`) com exemplos compatíveis com o schema canônico.

Cache com Redis, gestão de sessões, exportação JSON/PDF e autenticação LDAP/JWT/RBAC encontram-se implementados na `main` (detalhados nas seções de Segurança e Complementação da API REST abaixo).

## Funcionalidades pendentes / em andamento

- **Interface web (Issue #52 / PR #60):** em desenvolvimento separado; pendente de conclusão e integração com a API REST autenticada.
- **Fase 2 da Issue #54:** habilitação coordenada de CORS na API, validação ponta a ponta no navegador (PDF → API → Interface Web), capturas de tela da UI e apresentação final completa.
- **Evoluções incrementais planejadas (pós-entrega base):** ampliação de filtros/busca além de `enunciado` (em coordenação com PR #60), lista de revogação JWT (`jti`) em Redis e catalogação oficial do ENADE 2017 em `data/catalogo.json`.

## Execução

Os comandos abaixo foram preparados para Windows com PowerShell, a partir da raiz do repositório.

### 1. Iniciar a infraestrutura

```powershell
docker compose up -d
```

Verificar os containers:

```powershell
docker compose ps
```

O ambiente utiliza Kafka, Elasticsearch e Redis.

### 2. Preparar o ambiente Python

Criar o ambiente virtual, caso ainda não exista:

```powershell
py -m venv .venv
```

Instalar as dependências:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 3. Configurar os tópicos Kafka

O ambiente utiliza um broker Kafka com persistência em volume Docker.

Portas utilizadas:

- `localhost:29092`: comunicação dos programas executados no Windows.
- `kafka:9092`: comunicação interna entre containers Docker.

Criar o tópico principal:

```powershell
docker exec enade-kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:9092 --create --if-not-exists --topic enade-questoes --partitions 3 --replication-factor 1
```

Criar a Dead Letter Queue:

```powershell
docker exec enade-kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:9092 --create --if-not-exists --topic enade-questoes-dlq --partitions 3 --replication-factor 1
```

Ambos os tópicos possuem três partições e fator de replicação 1, adequado ao ambiente local com um único broker.

O produtor utiliza o identificador da questão como chave da mensagem. Assim, mensagens com o mesmo ID são direcionadas à mesma partição, mantendo-se a configuração de particionamento.

### 3.1. Criar o índice Elasticsearch

O Elasticsearch utiliza o índice `enade-questoes` para armazenar as questões validadas pelo consumidor Kafka.

O mapping está definido em:

`docs/elasticsearch/indice-questoes.json`

Ele configura os tipos dos campos, os filtros estruturados e o analisador `brazilian` para buscas textuais em português.

Após iniciar a infraestrutura e instalar as dependências Python, execute no PowerShell:

```powershell
@'
import json
from pathlib import Path
from elasticsearch import Elasticsearch

cliente = Elasticsearch("http://localhost:9200")
indice = "enade-questoes"

try:
    if cliente.indices.exists(index=indice):
        print("Indice ja existe:", indice)
    else:
        caminho = Path("docs/elasticsearch/indice-questoes.json")
        configuracao = json.loads(caminho.read_text(encoding="utf-8"))

        cliente.indices.create(
            index=indice,
            **configuracao,
        )
        print("Indice criado:", indice)
finally:
    cliente.close()
'@ | .\.venv\Scripts\python.exe -
```

O comando cria o índice somente quando ele ainda não existe, evitando erros em execuções posteriores.

Para verificar a quantidade de documentos armazenados:

```powershell
Invoke-RestMethod -Uri "http://localhost:9200/enade-questoes/_count"
```

**Importante:** o índice deve existir antes da execução do consumidor, pois seu mapping define a estrutura e os analisadores utilizados nas pesquisas.

### 4. Publicar questões no Kafka (unitário ou lote canônico)

**Publicação unitária (exemplo único):**

```powershell
.\.venv\Scripts\python.exe .\producer\publicar_questao.py
```

O produtor publica o documento disponível em `docs/exemplos/questao-objetiva.json` (ou o arquivo indicado em `QUESTAO_ARQUIVO`).

**Publicação em lote dos JSONs canônicos gerados pelo extrator (Issue #54):**

```powershell
# Validação prévia sem conectar ao broker (--dry-run)
.\.venv\Scripts\python.exe -m producer.publicar_lote_canonico --diretorio data/processed/enade/2021/sistemas_de_informacao/questoes_canonicas --dry-run

# Publicação no tópico enade-questoes com chave determinística (id) e acks=all
.\.venv\Scripts\python.exe -m producer.publicar_lote_canonico --diretorio data/processed/enade/2021/sistemas_de_informacao/questoes_canonicas
```

Os logs informam o identificador da questão, o tópico, a partição e o offset. Ambos os produtores reutilizam a configuração opcional de segurança `SASL_SSL`/`GSSAPI` via variáveis de ambiente.

### 5. Executar o consumidor

```powershell
.\.venv\Scripts\python.exe .\consumer\consumir_questoes.py
```


O consumidor:

1. Recebe as mensagens do tópico principal `enade-questoes`.
2. Verifica a codificação e a estrutura JSON.
3. Valida o JSON Schema e as regras semânticas.
4. Encaminha mensagens inválidas à DLQ e confirma seus offsets somente após o envio bem-sucedido.
5. Indexa as questões válidas no Elasticsearch, utilizando o ID da questão como identificador do documento.
6. Atualiza o documento existente quando uma questão com o mesmo ID é reprocessada.
7. Confirma o offset de uma questão válida somente após a indexação bem-sucedida.
8. Preserva o offset pendente caso a indexação falhe, permitindo o reprocessamento.


O consumidor pertence ao grupo `enade-validacao` e encerra a execução após aproximadamente 30 segundos sem novas mensagens.

### 6. Consultar os offsets

```powershell
docker exec enade-kafka /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server localhost:9092 --describe --group enade-validacao
```

Informações importantes:

- `CURRENT-OFFSET`: próxima posição confirmada pelo grupo.
- `LOG-END-OFFSET`: posição final disponível no tópico.
- `LAG`: quantidade de mensagens pendentes.

Um `LAG` igual a zero indica que, naquele momento, o grupo não possui mensagens pendentes na partição.

### 7. Consultar questões no Elasticsearch

As consultas estão implementadas no módulo `consumer/consultas.py`.

A função `buscar_questoes()` permite pesquisar questões pelo enunciado, aplicando filtros opcionais por ano, curso e tipo de questão.

A função `agregar_questoes()` retorna estatísticas agrupadas por ano, curso e tipo.

Para executar um exemplo de busca e agregação, utilize o PowerShell na raiz do repositório:

```powershell
@'
from elasticsearch import Elasticsearch
from consumer.consultas import buscar_questoes, agregar_questoes

cliente = Elasticsearch("http://localhost:9200")

try:
    resposta = buscar_questoes(
        cliente,
        "bancos",
        ano=2023,
        tipo_questao="objetiva",
    )

    print("Questoes encontradas:", resposta["hits"]["total"]["value"])

    for questao in resposta["hits"]["hits"]:
        print("ID:", questao["_id"])
        print("Pontuacao:", questao["_score"])
        print("Highlight:", questao.get("highlight", {}))

    estatisticas = agregar_questoes(cliente)

    for nome in ("por_ano", "por_curso", "por_tipo"):
        print("\nAgregacao:", nome)

        for grupo in estatisticas["aggregations"][nome]["buckets"]:
            print(grupo["key"], ":", grupo["doc_count"])
finally:
    cliente.close()
'@ | .\.venv\Scripts\python.exe -
```

O Elasticsearch calcula a relevância textual por meio do campo `_score`.

O highlight destaca os termos encontrados utilizando marcações `<em>`.

As agregações utilizam os campos estruturados do índice para produzir contagens por categoria.

Os resultados dependem dos documentos já indexados.

### 8. Executar a API REST

A primeira entrega da API REST está implementada no pacote `api/`.

**Pré-requisito:** o Elasticsearch deve estar acessível e o índice `enade-questoes` deve estar criado (conforme a seção 3.1) antes de executar consultas. Caso o Elasticsearch esteja indisponível ou o índice `enade-questoes` não exista/esteja indisponível, os endpoints de consulta (`/api/questoes`, `/api/questoes/{questao_id}` e `/api/estatisticas`) retornam HTTP 503 sem expor detalhes internos, enquanto `GET /health` permanece respondendo HTTP 200.

Variáveis de ambiente opcionais suportadas:

- `ELASTICSEARCH_URL` (padrão: `http://127.0.0.1:9200`)
- `ELASTICSEARCH_REQUEST_TIMEOUT` (padrão: `5.0` segundos)
- `ELASTICSEARCH_MAX_RETRIES` (padrão: `0`)
- `ELASTICSEARCH_RETRY_ON_TIMEOUT` (padrão: `false`)

Para iniciar o servidor localmente na raiz do repositório:

```powershell
.\.venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

Endpoints disponíveis:

- `GET /health`: verificação de disponibilidade do processo HTTP da API.
- `GET /api/questoes?termo=<texto>&ano=<ano>&curso=<curso>&tipo_questao=<objetiva|discursiva>&limite=<1..50>`: busca textual com filtros e destaque.
- `GET /api/questoes/{questao_id}`: recuperação de questão individual pelo identificador.
- `GET /api/estatisticas`: estatísticas agregadas por ano, curso e tipo de questão.
- `GET /docs` e `GET /openapi.json`: documentação interativa Swagger e especificação OpenAPI.

Exemplos de consulta via PowerShell:

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8000/health"
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/questoes?termo=bancos&ano=2023&tipo_questao=objetiva&limite=10"
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/questoes/enade-sistemas-de-informacao-2023-ce-obj-q01"
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/estatisticas"
```

## Confiabilidade e tratamento de falhas

### Dead Letter Queue (DLQ)

Mensagens com payload ausente (`value=None`), JSON malformado ou documentos rejeitados pela validação são encaminhados ao tópico `enade-questoes-dlq`.

O registro enviado à DLQ contém:

- Tópico de origem.
- Partição de origem.
- Offset de origem.
- Motivo da rejeição.
- Conteúdo original codificado em Base64 (`null` quando o payload está ausente e `""` quando o payload é vazio `b""`).

O offset da mensagem original é confirmado somente após o envio bem-sucedido à DLQ.

Se o envio falhar, a exceção é propagada, preservando a possibilidade de reprocessamento.

### Idempotência e persistência no Elasticsearch

Na Issue #48, foi desenvolvido um mecanismo de deduplicação local
utilizando SQLite, implementado em `consumer/idempotencia.py`.

Esse módulo permanece no repositório como parte do histórico
de desenvolvimento, mas não é utilizado pelo consumidor atual.

A partir da Issue #49, as questões válidas são persistidas
diretamente no índice `enade-questoes` do Elasticsearch.

A função `indexar_questao()`, implementada em
`consumer/indexacao.py`, utiliza o campo `id` da questão
como identificador do documento (`_id`).

Esse mecanismo permite:

- Criar um documento quando o identificador ainda não existe.
- Atualizar o documento existente quando o mesmo ID é reprocessado.
- Evitar a criação de múltiplos documentos com o mesmo identificador.
- Reprocessar mensagens após falhas sem duplicar documentos no índice.

O consumidor confirma o offset do Kafka somente após a operação
de indexação ser concluída com sucesso.

Se a indexação falhar, a exceção é propagada e o offset não é
confirmado, permitindo uma nova tentativa de processamento.

**Limitação importante:** Kafka e Elasticsearch não participam de
uma transação distribuída. Portanto, se o processo falhar após a
indexação, mas antes da confirmação do offset, a mensagem poderá
ser processada novamente.

O uso de IDs determinísticos impede a criação de documentos
duplicados nesse cenário, mas uma nova indexação pode atualizar
o documento existente.

O mecanismo foi validado com testes automatizados e com uma
simulação controlada de falha utilizando Kafka e Elasticsearch reais.

### Controle de offsets

O consumidor utiliza:

`enable_auto_commit=False`

A função `confirmar_mensagem()` confirma explicitamente o offset seguinte ao da mensagem processada, na partição correspondente.

O procedimento evita confirmar indiscriminadamente as posições atuais de todas as partições do consumidor.

### Recuperação de falhas

A recuperação de falhas foi validada com o Kafka real em dois cenários.

**Cenário 1 — Falha no envio à DLQ**

1. Uma mensagem inválida foi publicada no Kafka.
2. Foi simulada uma falha no envio à DLQ.
3. O consumidor encerrou sem confirmar o offset.
4. O Kafka manteve a mensagem pendente, com `LAG = 1`.
5. O consumidor foi executado novamente.
6. A mensagem foi encaminhada à DLQ com sucesso.
7. O offset avançou e o `LAG` retornou a zero.

**Cenário 2 — Falha na indexação do Elasticsearch**

1. Uma questão válida foi publicada no tópico `enade-questoes`.
2. Foi simulada uma falha durante a indexação.
3. O consumidor propagou a exceção e encerrou suas conexões.
4. O Kafka preservou a mensagem na partição 2, offset 8.
5. O grupo `enade-validacao` permaneceu com `CURRENT-OFFSET = 8` e `LAG = 1`.
6. O consumidor foi executado novamente, sem a falha simulada.
7. A questão foi indexada com sucesso no Elasticsearch.
8. O Kafka confirmou o próximo offset (`9`).
9. O `LAG` retornou a zero.
10. O índice permaneceu com apenas um documento, sem duplicação.

Esses testes demonstram que o consumidor permite o reprocessamento
de mensagens após falhas controladas e reinicialização manual.

A indexação utiliza o ID da questão como identificador do documento
no Elasticsearch, permitindo atualizar um registro existente quando
uma mensagem é processada novamente.

**Limitações:** não há reinicialização automática do consumidor nem
transação distribuída entre Kafka e Elasticsearch. Uma mensagem pode
ser reprocessada caso ocorra falha após a indexação e antes da
confirmação do offset.

## Logs

Produtor e consumidor utilizam o módulo `logging` do Python.

Os registros contêm:

- Data e horário.
- Nível de severidade.
- Origem do evento.
- Informações da mensagem e do processamento.

Principais níveis:

- `INFO`: publicação e consumo de questões, indexação no Elasticsearch, confirmação do processamento e encerramento de conexões.
- `WARNING`: mensagens com JSON malformado, payload ausente ou questões rejeitadas pela validação.
- `ERROR`: falhas de publicação, envio à DLQ, confirmação de offsets, validação, indexação no Elasticsearch ou fechamento de recursos, com detalhes para diagnóstico.


Os logs de indexação incluem:

- Identificador da questão.
- Resultado da operação no Elasticsearch (`created` ou `updated`).
- Partição Kafka de origem.
- Offset da mensagem.

Quando ocorre uma falha na indexação, o consumidor registra o erro e
propaga a exceção sem confirmar o offset da mensagem.

As mensagens informativas internas da biblioteca Kafka são reduzidas
para facilitar a análise dos logs da aplicação.

## Testes

### Testes automatizados do Kafka

Executar:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_consumer_kafka.py" -v
```

Cenários cobertos:

1. Confirmação individual de offsets.
2. Propagação e registro de falhas durante o commit.
3. Falha da DLQ com JSON malformado.
4. Falha da DLQ com questão rejeitada pelo schema.
5. Reprocessamento após falha temporária no envio à DLQ.
6. Tratamento de mensagens com payload ausente (`value=None`).
7. Diferenciação entre payload ausente e payload vazio (`b""`).
8. Indexação de questões válidas sem encaminhamento à DLQ.
9. Rejeição semântica de questões inválidas.
10. Reprocessamento de mensagens com o mesmo ID no Elasticsearch.
11. Falha na indexação Elasticsearch sem confirmação do offset.
12. Indexação bem-sucedida com confirmação do próximo offset.
13. Fechamento seguro dos recursos, preservando a exceção original.
14. Validação do campo `id` e tratamento de falhas no produtor Kafka.


**Resultado: 19 testes automatizados de Kafka aprovados, incluindo testes do produtor e do consumidor.**

### Testes automatizados das consultas Elasticsearch

Executar:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_consultas_elasticsearch.py" -v
```


Cenários cobertos:

1. Busca textual com highlight.
2. Busca com filtros combinados.
3. Agregações por ano, curso e tipo de questão.

**Resultado: 3 testes de consultas aprovados.**

### Testes automatizados da API REST

Executar:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_api.py" -v
```

Cenários cobertos:

1. Verificação de `/health` independente do Elasticsearch.
2. Busca textual válida com preservação de campos, `score`, `highlight` e ocultação de metadados internos do Elasticsearch.
3. Busca sem resultados e filtros individuais/combinados por `ano`, `curso`, `tipo_questao` e `limite` (padrão 10, mínimo 1, máximo 50).
4. Validação de entradas inválidas (HTTP 422) em `termo`, `ano`, `curso`, `tipo_questao`, `limite` e `questao_id`.
5. Recuperação por ID para questões objetivas e discursivas, e retorno HTTP 404 para IDs inexistentes.
6. Agregações estatísticas válidas e com índice vazio.
7. Indisponibilidade do Elasticsearch, índice ausente e erro interno inesperado (HTTP 503 e 500) sem vazamento de detalhes internos.
8. Compatibilidade com `ObjectApiResponse`, ciclo de vida (`lifespan`), configurações por variáveis de ambiente (incluindo rejeição de timeouts não finitos), sanitização de URL, preservação de `imagens_enunciado` e alternativas textuais, exclusivamente gráficas ou mistas, conformidade da serialização com o JSON Schema canônico e validação dos exemplos OpenAPI.

**Resultado: 31 testes automatizados da API aprovados.**

### Executar todos os testes

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

**Resultado consolidado da suíte offline (`tests/`):** `287 passed, 23 skipped, 195 subtests passed` (os `23` skips correspondem exclusivamente a testes condicionais de PDFs locais/Tesseract e serviços ao vivo com `RUN_LIVE_SECURITY_TESTS=1` ou `RUN_LIVE_REDIS_TESTS=1`).

Com a pilha de segurança ativa (`enade-openldap` e `enade-elasticsearch-sec`):

```powershell
$env:RUN_LIVE_SECURITY_TESTS = "1"
.\.venv\Scripts\python.exe -m pytest tests/test_integracao_ldap_real.py tests/test_seguranca_servicos.py -v
```

Também foram executados testes integrados reais ponta a ponta com PDFs oficiais do ENADE 2021, Kafka, Elasticsearch, Redis, OpenLDAP LDAPS e exportação PDF com imagens reais (documentados em [docs/entrega_final/arquitetura_e_integracao.md](docs/entrega_final/arquitetura_e_integracao.md)).

### Validação do modelo ENADE

Para executar o validador de documentos:

```powershell
.\.venv\Scripts\python.exe .\scripts\validar_modelo.py
```

O validador verifica os exemplos, o JSON Schema e as regras semânticas aplicáveis.

## Segurança

Credenciais e arquivos sensíveis não devem ser versionados. Utilize `.env.example` como referência para configurações locais.

- O perfil base (`docker-compose.yml`) mantém Kafka `PLAINTEXT` e Elasticsearch sem TLS apenas para desenvolvimento local isolado; não deve ser exposto à internet.
- O perfil seguro (`docker-compose.security.yml` + OpenLDAP + MIT Kerberos KDC) implementa autenticação LDAP sobre TLS/StartTLS, JWT HS256 + RBAC na API, Kafka `SASL_SSL`/GSSAPI com ACLs deny-by-default e Elasticsearch HTTPS com contas de menor privilégio (detalhes na seção **Segurança, Autenticação LDAP, RBAC e Kerberos — Issue #51**).

## Documentação

A documentação técnica do projeto é mantida na pasta `docs/`.

### Modelo de dados

- [Modelo estruturado de questão ENADE](docs/modelo-questao.md)
- [JSON Schema](docs/schemas/questao.schema.json)
- [Exemplo de questão objetiva](docs/exemplos/questao-objetiva.json)
- [Exemplo de questão discursiva](docs/exemplos/questao-discursiva.json)

## Acervo de documentos do ENADE

Os arquivos brutos utilizados pelo projeto são obtidos do portal oficial do Instituto Nacional de Estudos e Pesquisas Educacionais Anísio Teixeira (Inep).

O acervo é organizado por ano e curso, permitindo identificar os documentos utilizados na extração e garantir a rastreabilidade das questões até sua fonte original.

### Estrutura de armazenamento

```text
data/
├── catalogo.json
└── raw/
    └── enade/
        ├── 2021/
        │   └── sistemas_de_informacao/
        │       ├── enade_2021_sistemas_de_informacao_prova.pdf
        │       └── enade_2021_sistemas_de_informacao_gabarito.pdf
        └── 2023/
            └── sistemas_de_informacao/
```

A estrutura pode ser ampliada conforme novos cursos e edições forem adicionados. Diretórios ainda sem documentos são mantidos com arquivos `.gitkeep`.

### Padrão de nomenclatura

Os arquivos seguem o padrão:

`enade_<ano>_<curso>_<tipo>.pdf`

Exemplos:

- `enade_2021_sistemas_de_informacao_prova.pdf`
- `enade_2021_sistemas_de_informacao_gabarito.pdf`

### Origem e obtenção dos documentos

Os documentos devem ser obtidos de fontes oficiais do Inep:

- [Provas e gabaritos do ENADE 2021](https://www.gov.br/inep/pt-br/areas-de-atuacao/avaliacao-e-exames-educacionais/enade/provas-e-gabaritos/2021)
- [Provas e gabaritos do ENADE 2023](https://www.gov.br/inep/pt-br/areas-de-atuacao/avaliacao-e-exames-educacionais/enade/provas-e-gabaritos/2023)

Para recuperar os arquivos, consulte o campo `origem` no arquivo `data/catalogo.json`, baixe cada PDF e salve-o no caminho indicado pelo campo `caminho`.

O catálogo é a referência para identificar quais documentos pertencem ao acervo do projeto.

### Catálogo dos documentos

O arquivo `data/catalogo.json` registra:

- Ano da edição.
- Curso.
- Tipo do documento.
- Nome padronizado do arquivo.
- Caminho relativo no repositório.
- URL oficial de origem.

Essas informações permitirão que o pipeline de extração identifique o PDF de origem de cada questão.

### Controle de versionamento

Os PDFs brutos armazenados em `data/raw/` são ignorados pelo Git para evitar o versionamento de arquivos grandes.

São versionados somente a estrutura de diretórios, os arquivos `.gitkeep`, o catálogo JSON e a documentação.

Os PDFs precisam ser baixados novamente ao clonar o repositório, seguindo as URLs e os caminhos registrados no catálogo.

A extração e a segmentação textual a partir desses PDFs estão documentadas na seção seguinte.

## Extração e segmentação de questões — Issue #3

O projeto possui um extrator em Python capaz de identificar e segmentar questões de provas do ENADE, gerando arquivos JSON individuais.

### Funcionalidades implementadas

- Extração textual de documentos PDF utilizando PyMuPDF.
- Identificação de questões objetivas e discursivas.
- Tratamento de questões distribuídas entre páginas.
- Identificação de questões em duas colunas.
- Separação das alternativas A–E quando reconhecíveis.
- Registro do arquivo e das páginas de origem.
- Sinalização de questões que precisam de revisão.

### Instalação

Na raiz do repositório, dentro do ambiente virtual (`.venv`), instale as dependências do projeto e do extrator:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r extractor/requirements.txt
```


### Execução — ENADE 2021

Após baixar os arquivos oficiais da prova e do gabarito do ENADE 2021 de Sistemas de Informação e organizá-los nos caminhos indicados no catálogo, execute os comandos na raiz do projeto.

**1. Gerar as questões intermediárias**

```powershell
python -m extractor.gerar_questoes
```

Os JSONs intermediários serão gerados em:

`data/processed/enade/2021/sistemas_de_informacao/questoes/`

**2. Gerar as questões canônicas e recuperar as imagens**

```powershell
python -m extractor.gerar_canonicos
```

Esse procedimento realiza a conversão para o modelo canônico, associa as informações do gabarito e recupera os conteúdos visuais previstos no processamento.

Os JSONs canônicos serão gerados em:

`data/processed/enade/2021/sistemas_de_informacao/questoes_canonicas/`

As imagens recuperadas serão armazenadas em:

`data/processed/enade/2021/sistemas_de_informacao/questoes_canonicas/imagens/`

O relatório de processamento será salvo em:

`data/processed/enade/2021/sistemas_de_informacao/relatorio_processamento.json`

**3. Resultados esperados**

Após o processamento completo:

- 40 questões analisadas.
- 40 JSONs canônicos gerados.
- Nenhuma pendência de geração.

Os arquivos produzidos em `data/processed/` são ignorados pelo Git. Para reproduzi-los, é necessário disponibilizar localmente os PDFs originais e executar novamente os geradores.


### Testes automatizados

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_segmenter -v
```

Os testes de `tests/test_segmenter.py` dependem do PDF oficial do ENADE 2021 em `data/raw/enade/2021/sistemas_de_informacao/` e são ignorados automaticamente (`skipped`) quando o arquivo não está presente no ambiente.

### Exemplos de questões extraídas

O diretório `extractor/exemplos/` contém dois arquivos JSON
gerados a partir da prova ENADE 2021 de Sistemas de Informação:

- `objetiva_01.json`: exemplo de questão objetiva,
  com enunciado, alternativas A–E e rastreabilidade.
- `discursiva_01.json`: exemplo de questão discursiva,
  sem alternativas e com registro da página de origem.

Os exemplos preservam a saída textual do extrator,
incluindo eventuais imperfeições de espaçamento do PDF.

O processamento também identifica páginas finais compostas
exclusivamente por rascunho, evitando incluí-las no intervalo
de conteúdo das questões.

A comparação visual com a prova original foi realizada
para as questões objetiva 01 e discursiva 01.


### Resultados e validação — ENADE 2021

O pipeline processa a prova do ENADE 2021 de Sistemas de Informação, composta por 40 questões: 35 objetivas e cinco discursivas.

Após as melhorias implementadas, o processamento contempla:

- Extração e segmentação das 40 questões.
- Conversão dos documentos para o modelo canônico.
- Associação das respostas ao gabarito oficial.
- Recuperação de conteúdos visuais relevantes.
- Correções textuais específicas para preservar o conteúdo original.
- Validação dos documentos gerados com JSON Schema.

#### Recuperação de conteúdos visuais

Foram implementados tratamentos específicos para questões que possuem elementos gráficos:

- **Objetiva 09:** recuperação do diagrama UML.
- **Objetiva 10:** recuperação do gráfico.
- **Objetiva 21:** recuperação do esquema relacional.
- **Objetiva 32:** recuperação do diagrama de sequência.
- **Objetiva 33:** recuperação das alternativas apresentadas como imagens.

As imagens definitivas são armazenadas nos diretórios de saída do processamento e referenciadas pelos documentos canônicos correspondentes.

#### Correções textuais

O extrator também contempla correções controladas em questões com problemas de extração textual, incluindo as objetivas 01, 04, 09 e 32 e a discursiva 01.

#### Resultado final

Na execução validada do pipeline de 2021, foram obtidos:

- **40 questões analisadas.**
- **40 documentos canônicos gerados.**
- **Nenhuma pendência de geração.**

As correções e recuperações foram acompanhadas por conferência documental com os PDFs originais, conforme as evidências da Issue #47.

Os documentos PDF originais e os arquivos gerados em `data/processed/` permanecem fora do controle de versão, conforme as regras do `.gitignore`.


## Processamento do ENADE 2017 — Issue #47

O projeto possui um pipeline para processamento da prova do ENADE 2017 de Sistemas de Informação, utilizando extração textual com PyMuPDF, reconhecimento óptico de caracteres (OCR) com Tesseract e recuperação de conteúdos visuais.

O processamento contempla questões objetivas e discursivas, preservando seus enunciados, alternativas, imagens e informações de origem.

### Pré-requisitos

- Python com as dependências do extrator instaladas.
- Tesseract OCR instalado, com suporte ao idioma português.
- Arquivos oficiais da prova e do gabarito do ENADE 2017.

Os PDFs devem estar organizados em:

```text
data/raw/enade/2017/sistemas_de_informacao/
├── enade_2017_sistemas_de_informacao_prova.pdf
└── enade_2017_sistemas_de_informacao_gabarito.pdf
```

O extrator utiliza, por padrão, o executável do Tesseract no caminho `C:\Program Files\Tesseract-OCR\tesseract.exe`. Em outros ambientes, esse caminho deve ser ajustado.

### 1. Extração das questões intermediárias

Na raiz do projeto, execute:

```powershell
python -m extractor.gerar_questoes_2017
```

Esse procedimento realiza o mapeamento da prova, a segmentação das questões e a recuperação dos conteúdos que necessitam de OCR ou tratamento específico.

Os arquivos JSON intermediários são gerados em:

`data/processed/enade/2017/sistemas_de_informacao/questoes/`

O processamento contempla 35 questões objetivas e cinco discursivas, totalizando 40 questões.

### 2. Simulação da conversão canônica

Antes de gerar os documentos definitivos, execute:

```powershell
python -m extractor.gerar_canonicos_2017
```

Por padrão, esse comando funciona em modo de simulação, realizando:

- Associação das questões ao gabarito oficial.
- Classificação em Formação Geral (FG) e Componente Específico (CE).
- Conversão para o modelo canônico do projeto.
- Validação dos documentos com JSON Schema.
- Verificação das imagens referenciadas.

A simulação não grava novos arquivos JSON canônicos.

### 3. Geração dos documentos canônicos

Após validar a simulação, execute:

```powershell
python -c "from extractor.gerar_canonicos_2017 import main; main(gravar=True)"
```

Os documentos canônicos são gerados em:

`data/processed/enade/2017/sistemas_de_informacao/questoes_canonicas/`

O relatório de processamento é armazenado em:

`data/processed/enade/2017/sistemas_de_informacao/relatorio_processamento.json`

As imagens associadas aos documentos canônicos são armazenadas na subpasta `questoes_canonicas/imagens/`.

### 4. Tratamento de questões especiais

Algumas questões exigem recuperação específica para preservar informações que não podem ser obtidas corretamente apenas pela extração textual.

Entre os tratamentos implementados estão:

- Recuperação de uma tirinha na questão objetiva 04.
- Preservação do infográfico da questão objetiva 05.
- Extração das cinco alternativas visuais da questão objetiva 20.
- Recuperação do diagrama UML e da continuação textual da questão objetiva 21, distribuída entre duas páginas.
- Preservação da imagem do cafezal na questão discursiva 04.
- Recuperação da tabela de competições da questão discursiva 05.

O projeto utiliza módulos de recuperação especializados e testes automatizados para verificar esses casos.

### 5. Associação do gabarito

O gabarito oficial do ENADE 2017 contempla as 35 questões objetivas.

A questão objetiva 14 está oficialmente anulada e é representada com os campos:

- `gabarito: null`
- `anulada: true`

As cinco questões discursivas não possuem respostas de múltipla escolha no PDF de gabarito utilizado. Por esse motivo, são representadas com:

- `alternativas: []`
- `gabarito: null`
- `anulada: false`

Essa representação é compatível com o schema canônico do projeto.

### 6. Testes automatizados

Para executar a suíte completa de testes, utilize:

```powershell
python -m unittest discover -s tests -q
```

Os testes verificam a segmentação, a recuperação de conteúdos, o tratamento de imagens, a conversão dos documentos e outras funcionalidades do projeto.

### Resultados obtidos

Na execução e validação do processamento do ENADE 2017 de Sistemas de Informação, foram confirmados:

| Indicador | Resultado |
|---|---|
| Questões identificadas e extraídas | 40 |
| Questões objetivas | 35 |
| Questões discursivas | 5 |
| JSONs intermediários gerados | 40 |
| JSONs canônicos gerados e validados | 40 |
| Identificadores canônicos únicos | 40 |
| Imagens previstas e referenciadas no pipeline | 18 |
| Pendências na validação final (execução com PDFs locais) | 0 |
| Suíte automatizada (`tests/`, execução offline sem PDFs/Tesseract) | 205 aprovados, 6 ignorados condicionalmente (`skipped`), 0 falhas/erros |
| Validador do modelo (`scripts/validar_modelo.py`) | 53 testes + 2 exemplos aprovados |

Os documentos canônicos são validados conforme o schema do projeto (`docs/schemas/questao.schema.json`), incluindo a verificação das questões, dos identificadores, das imagens e do relatório de processamento.

### Limitações conhecidas

- Os PDFs oficiais do ENADE 2017 e 2021 não são versionados no repositório; atualmente `data/catalogo.json` cataloga apenas os arquivos de 2021, devendo os arquivos oficiais de 2017 ser posicionados manualmente em `data/raw/enade/2017/sistemas_de_informacao/`.
- O pipeline OCR de 2017 utiliza por padrão o executável Windows `C:\Program Files\Tesseract-OCR\tesseract.exe` e contém verificações de pós-processamento sensíveis a variações de reconhecimento entre versões do Tesseract.
- Índices `enade-questoes` já criados no Elasticsearch com o mapping anterior da `main` (`dynamic: "strict"`, sem `imagens_enunciado` e `alternativas.imagem`) exigem atualização do mapping ou recriação do índice antes de indexar documentos com imagens.
- A planilha de evidência documental em `docs/evidencias/validacao_documental_issue47.csv` ainda possui itens pendentes de preenchimento de colunas e de conferência independente contra os PDFs oficiais do Inep.

### Armazenamento e versionamento

Os arquivos produzidos em `data/processed/` são ignorados pelo Git, assim como os PDFs brutos armazenados em `data/raw/`.

Para reproduzir o processamento em outro ambiente, é necessário disponibilizar os documentos oficiais nos caminhos esperados, instalar as dependências e executar as etapas de extração e conversão.

Os JSONs intermediários não devem ser validados diretamente contra o schema canônico, pois representam uma estrutura anterior à conversão.

## Segurança, Autenticação LDAP, RBAC e Kerberos — Issue #51

> **Integração com a `main`:** construída originalmente sobre a entrega da API REST (Issue #50 / PR #58) e integrada à `main` junto ao processamento ENADE 2017/2021 e schema canônico atualizado (Issue #47 / PR #57).

### Arquitetura de segurança

| Camada | Mecanismo | Responsabilidade |
| --- | --- | --- |
| Usuários finais → API REST | OpenLDAP (`ldaps://` / StartTLS) + JWT HS256 | Validação de credenciais contra o diretório, resolução de grupos (`estudantes`, `professores`) e emissão de token Bearer de curta duração. |
| Autorização na API REST | RBAC no servidor (`api/auth/dependencies.py`) | Controle estrito por perfil: `estudante` consulta questões; `professor` acessa consultas e `/api/estatisticas`. |
| Broker Kafka ↔ Serviços | MIT Kerberos KDC (`ENADE.LOCAL`) + `SASL_SSL` (TLS + GSSAPI) + ACLs | Criptografia de transporte TLS (verificação estrita de hostname), autenticação mútua por tickets/keytabs isolados por serviço, SPN dedicado por listener (`kafka/kafka-krb5` e `kafka/localhost`) e autorização `StandardAuthorizer` (deny-by-default). |
| API / Consumidor → Elasticsearch | HTTPS TLS (CA RFC 5280 verificada) + contas de menor privilégio | Confidencialidade em trânsito e separação de privilégios provisionada por `elasticsearch-sec-bootstrap`: `svc_api` (`enade_api_reader`, somente leitura) e `svc_consumer` (`enade_consumer_writer`, escrita restrita a `enade-questoes`). |

### Pré-requisitos e configuração (`.env`)

1. Copie `.env.example` para `.env` (ignorado pelo Git) e preencha **todas** as senhas e o `JWT_SECRET_KEY` (mínimo 32 caracteres aleatórios). Nunca versione `.env`, `.keytab`, `.crt` ou `.key`.
2. As variáveis de expiração de JWT e rate limiting seguem exatamente os nomes lidos por `api/auth/config.py`: `JWT_ACCESS_TOKEN_EXPIRE_SECONDS`, `AUTH_LOGIN_MAX_ATTEMPTS`, `AUTH_LOGIN_WINDOW_SECONDS` e `AUTH_TRUSTED_PROXIES`. A API executa validação **fail-fast no startup (`lifespan`)**, impedindo inicialização com configurações de segurança ausentes ou inválidas.
3. Instale as dependências Python: `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`.

### Subindo a infraestrutura de segurança (Docker)

Serviços de identidade (OpenLDAP + Kerberos KDC com volumes de keytab isolados por serviço):

```powershell
docker compose --env-file .env up -d --build openldap kdc
```

Overlay serviço-a-serviço seguro (Kafka `SASL_SSL`/GSSAPI + Elasticsearch HTTPS + bootstrap idempotente de roles/usuários, **preservando intactos** `enade-kafka`, `enade-elasticsearch` e seus volumes):

```powershell
docker compose -f docker-compose.yml -f docker-compose.security.yml --env-file .env up -d openldap kdc kafka-krb5 elasticsearch-sec elasticsearch-sec-bootstrap
```

Aplicar os tópicos e ACLs de menor privilégio no Kafka Kerberos:

```powershell
docker exec enade-kafka-krb5 bash -c "tr -d '\r' < /usr/local/bin/configure_kafka_acls.sh | bash"
```

### Executando clientes Python reais com Kerberos `SASL_SSL` (Fluxo B)

Como `kafka-python` exige a extensão nativa `gssapi` e bibliotecas MIT Kerberos (não instaladas globalmente no Windows), o projeto fornece um container Linux isolado em `security/python-client/` sob o perfil `clients` do `docker-compose.security.yml`, onde cada serviço recebe **exclusivamente** seu próprio volume de keytab e as CAs públicas:

```powershell
# Construir imagem de cliente Python com gssapi + krb5-user
docker compose -f docker-compose.yml -f docker-compose.security.yml --env-file .env --profile clients build python-producer-krb5

# Publicar questão com producer/enade@ENADE.LOCAL sobre SASL_SSL
docker compose -f docker-compose.yml -f docker-compose.security.yml --env-file .env --profile clients run --rm --no-deps python-producer-krb5 bash -c "kinit -kt /var/krb5/keytab/producer.keytab producer/enade@ENADE.LOCAL && python /app/producer/publicar_questao.py"

# Consumir e indexar no Elasticsearch HTTPS com consumer/enade@ENADE.LOCAL e svc_consumer
docker compose -f docker-compose.yml -f docker-compose.security.yml --env-file .env --profile clients run --rm --no-deps python-consumer-krb5 bash -c "kinit -kt /var/krb5/keytab/consumer.keytab consumer/enade@ENADE.LOCAL && python /app/consumer/consumir_questoes.py"
```

### Usuários de teste e matriz de permissões RBAC

Quando `LDAP_TEST_ESTUDANTE_PASSWORD` e `LDAP_TEST_PROFESSOR_PASSWORD` são definidos no `.env`, o bootstrap idempotente do OpenLDAP provisiona:

- `estudante1` (grupo `cn=estudantes,ou=groups,dc=enade,dc=local` → perfil `estudante`)
- `professor1` (grupo `cn=professores,ou=groups,dc=enade,dc=local` → perfil `professor`)

| Endpoint | Público | `estudante` | `professor` |
| --- | --- | --- | --- |
| `GET /health` | 200 | 200 | 200 |
| `POST /api/auth/login` | 200 / 401 / 403 / 429 | — | — |
| `GET /api/auth/me` | 401 | 200 | 200 |
| `GET /api/questoes` | 401 | 200 | 200 |
| `GET /api/questoes/{questao_id}` | 401 | 200 | 200 |
| `GET /api/estatisticas` | 401 | **403** | 200 |

### Validação manual da autenticação e RBAC

```powershell
# Login como professor e consulta de estatísticas
$login = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/auth/login" -ContentType "application/json" -Body '{"username":"professor1","password":"<senha-professor>"}'
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/estatisticas" -Headers @{ Authorization = "Bearer $($login.access_token)" }
```

### Execução dos testes automatizados

Testes unitários e HTTP (`TestClient`) sem necessidade de containers:

```powershell
.\.venv\Scripts\python.exe -B -W default -m unittest discover -s tests -v
```

Testes completos incluindo integração **real** contra OpenLDAP (`ldaps://` e StartTLS) e Elasticsearch HTTPS (`enade-elasticsearch-sec`):

```powershell
$env:RUN_LIVE_SECURITY_TESTS = "1"
# Carregue as variáveis do seu .env no processo antes de executar
.\.venv\Scripts\python.exe -B -W default -m unittest discover -s tests -v
```

### Recomendações para produção e limitações técnicas conhecidas

- **Licenciamento Kerberos no Elasticsearch:** o realm Kerberos nativo do Elasticsearch (`xpack.security.authc.realms.kerberos`) requer licença comercial **Platinum/Enterprise**, não disponível na licença gratuita Basic usada em `elasticsearch:8.15.3`. Como alternativa real suportada na licença Basic, o projeto implementa `xpack.security.enabled=true` + HTTPS TLS com CA RFC 5280 + bootstrap idempotente (`elasticsearch-sec-bootstrap`) com contas dedicadas de menor privilégio (`svc_api` somente leitura e `svc_consumer` somente escrita em `enade-questoes`).
- **Tokens JWT stateless:** a API emite JWTs HS256 de curta duração (`JWT_ACCESS_TOKEN_EXPIRE_SECONDS=900` por padrão) com claim `jti`. Alterações de grupo ou desativação no LDAP passam a refletir após a expiração do token atual; para revogação imediata em produção, recomenda-se lista de revogação (`jti`) em Redis.
- **Rate limiting em memória:** o limitador em `api/auth/rate_limit.py` utiliza relógio monotônico, limpa chaves expiradas, impõe teto de memória (prevenção de DoS) e ignora `X-Forwarded-For` salvo para proxies explicitamente listados em `AUTH_TRUSTED_PROXIES`. Em implantações com múltiplas réplicas, migre os contadores para Redis.
- **Serviços originais de desenvolvimento (`docker-compose.yml`):** os serviços originais `kafka` (`PLAINTEXT`), `elasticsearch` (`xpack.security.enabled=false`) e `redis` permanecem preservados em `docker-compose.yml` para compatibilidade com as entregas das Issues #48, #49 e #50. Em produção, utilize exclusivamente o perfil seguro (ou substitua os serviços padrão), ative TLS na borda HTTP da FastAPI (proxy reverso Nginx/Traefik/Ingress) e substitua certificados locais por PKI corporativa/ACME e cofre de segredos (Vault/KMS).
- **Rotação segura de CA do OpenLDAP (volumes legados):** novas inicializações geram automaticamente CA conforme RFC 5280 (`basicConstraints=critical,CA:TRUE` e `keyUsage=critical,keyCertSign,cRLSign`). Para volumes pré-existentes com CA antiga sem `keyUsage`, o `entrypoint.sh` emite aviso explícito sem sobrescrever chaves em uso; para rotacionar com segurança: (1) faça backup dos certificados atuais em `/etc/ldap/certs/`, (2) pare `enade-openldap`, (3) substitua o volume `openldap-certs` (mantendo `openldap-data` intacto), (4) reinicie `enade-openldap` para gerar nova CA/servidor e exportar `security/ldap/secrets/ca.crt` e (5) reinicie os clientes LDAP para carregar a nova CA.

### Complementação da API REST — Redis, Cache, Sessões, Listas, Exportação e Readiness (Issue #50)

- **Cliente Redis (`api/redis_client.py`):** configuração via variáveis de ambiente (`REDIS_URL` ou `REDIS_HOST`/`REDIS_PORT`/`REDIS_DB`, timeouts, TLS opcional `rediss://`, credenciais mascaradas em `repr` e logs) e ciclo de vida gerenciado no `lifespan` da FastAPI.
- **Cache de consultas (`api/cache.py`):** chaves determinísticas SHA-256 por namespace e versão lógica (`epoch`), TTL configurável (`CACHE_TTL_BUSCA_SEGUNDOS`, `CACHE_TTL_QUESTAO_SEGUNDOS`, `CACHE_TTL_ESTATISTICAS_SEGUNDOS`), cabeçalho `X-Cache: HIT|MISS|BYPASS`, fallback transparente para o Elasticsearch quando o Redis está indisponível e métricas básicas (`GET /api/metricas/cache`, perfil `professor`).
- **Estratégia de invalidação:** incremento atômico de versão lógica (`POST /api/cache/invalidar`, perfil `professor`) e gancho opcional *best-effort* pós-indexação no consumidor Kafka (`REDIS_INVALIDAR_NO_CONSUMO=true`). Quando apenas o TTL está ativo, o cache oferece consistência eventual limitada ao TTL configurado.
- **Sessões e listas persistentes (`api/sessoes.py`):** identificadores aleatórios de 256 bits (`secrets.token_urlsafe(32)`), proprietário derivado exclusivamente do JWT validado (nunca usando o token bruto como chave), isolamento entre usuários com bloqueio HTTP `403` em acesso cruzado, deduplicação, limite de itens (`SESSAO_LISTA_MAX_ITENS`) e TTL (`SESSAO_LISTA_TTL_SEGUNDOS`). Endpoints: `POST /api/sessoes`, `GET /api/sessoes/{session_id}`, `DELETE /api/sessoes/{session_id}`, `GET /api/lista`, `POST /api/lista/questoes`, `DELETE /api/lista/questoes/{questao_id}` e `DELETE /api/lista`.
- **Exportação JSON e PDF (`api/exportacao.py`):** endpoints `GET /api/lista/exportar/{json|pdf}` e `POST /api/exportar/{json|pdf}` preservando enunciado, alternativas, imagens (com proteção contra *path traversal* sob `IMAGENS_BASE_DIR`), metadados, rastreabilidade, questões discursivas e anuladas. Política RBAC de gabarito: `professor` pode incluir/omitir gabarito oficial (padrão `true`); `estudante` exporta caderno de estudo sem gabarito oficial (padrão `false`, recebendo HTTP `403` caso solicite `incluir_gabarito=true`).
- **Readiness (`GET /health/ready`):** preserva `GET /health` (liveness) e adiciona verificação leve de conectividade com Elasticsearch e Redis (HTTP `200` saudável / `503` degradado) sem expor credenciais ou detalhes internos.

### Desempenho, Confiabilidade e Resiliência — Issue #53

- **Infraestrutura experimental isolada:** [docker-compose.bench53.yml](docker-compose.bench53.yml) (projeto `-p enade-bench53`, rede/volumes/portas dedicados, sem interferência nos serviços persistentes `enade-*`).
- **Suíte reproduzível:** `benchmarks/issue53/` (`runner.py`, `bench_ingestao_lag.py`, `bench_http_redis.py`, `bench_resiliencia.py`, `estatisticas.py`, `graficos.py`) e testes automatizados em `tests/test_benchmarks_issue53.py`.
- **Evidências e relatório técnico:** [Análise Experimental de Desempenho, Confiabilidade e Resiliência](docs/evidencias/issue53/relatorio_issue53.md), CSVs brutos/consolidados e 7 gráficos PNG em `docs/evidencias/issue53/graficos/`.

### Integração e Preparação da Entrega Final — Issue #54 (Fase 1 — Backend)

> **Estado:** Fase 1 (backend integrado, validado e documentado) concluída localmente; **Issue #54 permanece aberta** aguardando a conclusão da interface web (**Issue #52 / PR #60**) para a Fase 2 (integração frontend ↔ backend e apresentação final).

- **Arquitetura integrada, contratos da API e consolidação de evidências:** [docs/entrega_final/arquitetura_e_integracao.md](docs/entrega_final/arquitetura_e_integracao.md)
- **Matriz completa de requisitos (Issue #54):** [docs/entrega_final/matriz_requisitos_issue54.md](docs/entrega_final/matriz_requisitos_issue54.md)
- **Roteiro de demonstração do pipeline backend:** [docs/entrega_final/roteiro_demonstracao_backend.md](docs/entrega_final/roteiro_demonstracao_backend.md)
- **Publicador em lote de questões canônicas:** `producer/publicar_lote_canonico.py` e testes em `tests/test_integracao_pipeline_issue54.py`.

## Próximos passos (Fase 2 — Pós-Issue #52)

- Conclusão e revisão da interface web (**Issue #52 / PR #60**).
- Configuração coordenada de CORS em `api/main.py` e validação ponta a ponta no navegador (PDF oficial → API autenticada → Interface Web).
- Capturas de tela reais da interface, validação de fluxos visuais de `estudante` e `professor` e finalização da apresentação acadêmica para encerramento da Issue #54.

## Disciplina

Projeto desenvolvido para a disciplina de Big Data do curso de Sistemas de Informação.
