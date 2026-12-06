# Roteiro de Demonstração do Pipeline Backend — Issue #54 (Fase 1)

> **Objetivo:** orientar uma demonstração reproduzível, auditável e honesta de todos os componentes de backend já integrados e validados da plataforma ENADE Big Data.
> **Fronteira explícita:** este roteiro cobre **exclusivamente o backend** (PDF → Extração → Kafka → Elasticsearch → API REST/Redis/Segurança → Exportação → Métricas). A demonstração visual no navegador (login web, busca visual, listas na UI e capturas de tela) depende da conclusão da **Issue #52 (PR #60)** e será incorporada na Fase 2.

---

## Pré-requisitos do Ambiente (Windows PowerShell)

1. Docker Desktop ativo.
2. Ambiente virtual Python com dependências instaladas:
   ```powershell
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt -r extractor\requirements.txt
   ```
3. Arquivo `.env` local (copiado de `.env.example`, nunca versionado) preenchido para testes com a pilha de segurança (`openldap`, `kdc`, `kafka-krb5`, `elasticsearch-sec`).
4. PDFs oficiais do INEP (ENADE 2021 — Sistemas de Informação) baixados conforme `data/catalogo.json` em:
   - `data/raw/enade/2021/sistemas_de_informacao/enade_2021_sistemas_de_informacao_prova.pdf`
   - `data/raw/enade/2021/sistemas_de_informacao/enade_2021_sistemas_de_informacao_gabarito.pdf`

---

## Parte 1 — Demonstração Ponta a Ponta em Infraestrutura Isolada (Seguro para Dados Persistentes)

Esta sequência usa `docker-compose.bench53.yml` (portas `39092`, `19200`, `26379`) para demonstrar o fluxo completo **sem alterar** volumes ou índices dos containers persistentes `enade-*`.

### Passo 1. Subir Kafka, Elasticsearch e Redis isolados

```powershell
docker compose -p enade-bench53 -f docker-compose.bench53.yml up -d --wait
```

### Passo 2. Extrair e gerar os 40 JSONs canônicos do ENADE 2021 (+ 9 imagens PNG)

```powershell
.\.venv\Scripts\python.exe -m extractor.gerar_questoes
.\.venv\Scripts\python.exe -m extractor.gerar_canonicos
```

**Evidência esperada:** `40` questões analisadas, `40` JSONs canônicos em `data/processed/enade/2021/sistemas_de_informacao/questoes_canonicas/`, `0` pendências e `9` arquivos PNG em `questoes_canonicas/imagens/`.

### Passo 3. Criar tópicos Kafka e índice Elasticsearch com o mapping oficial

```powershell
docker exec bench53-kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:9092 --create --if-not-exists --topic enade-questoes --partitions 3 --replication-factor 1
docker exec bench53-kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:9092 --create --if-not-exists --topic enade-questoes-dlq --partitions 3 --replication-factor 1
```

```powershell
@'
import json
from pathlib import Path
from elasticsearch import Elasticsearch
es = Elasticsearch("http://127.0.0.1:19200")
if not es.indices.exists(index="enade-questoes"):
    cfg = json.loads(Path("docs/elasticsearch/indice-questoes.json").read_text(encoding="utf-8"))
    es.indices.create(index="enade-questoes", **cfg)
es.close()
'@ | .\.venv\Scripts\python.exe -
```

### Passo 4. Validar (`--dry-run`) e publicar o lote canônico no Kafka

```powershell
.\.venv\Scripts\python.exe -m producer.publicar_lote_canonico `
  --diretorio data/processed/enade/2021/sistemas_de_informacao/questoes_canonicas `
  --dry-run

.\.venv\Scripts\python.exe -m producer.publicar_lote_canonico `
  --diretorio data/processed/enade/2021/sistemas_de_informacao/questoes_canonicas `
  --bootstrap-servers 127.0.0.1:39092 `
  --topico enade-questoes
```

**Evidência esperada:** `Arquivos=40 | Validos=40 | Invalidos=0 | Publicados=40 | FalhasEnvio=0`.

### Passo 5. Executar o consumidor real (validação + DLQ + indexação + commit manual)

```powershell
$env:KAFKA_BOOTSTRAP_SERVERS = "127.0.0.1:39092"
$env:KAFKA_GROUP_ID = "enade-validacao-demo"
$env:KAFKA_CONSUMER_TIMEOUT_MS = "5000"
$env:ELASTICSEARCH_URL = "http://127.0.0.1:19200"
$env:REDIS_URL = "redis://127.0.0.1:26379/0"
$env:REDIS_INVALIDAR_NO_CONSUMO = "true"
.\.venv\Scripts\python.exe .\consumer\consumir_questoes.py
```

Conferir contagem indexada (`40`) e lag zero (`0`):

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:19200/enade-questoes/_count"
docker exec bench53-kafka /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server localhost:9092 --describe --group enade-validacao-demo
```

### Passo 6. Subir a API REST autenticada (OpenLDAP LDAPS + Redis + Elasticsearch)

Com `enade-openldap` ativo (`docker compose --env-file .env up -d openldap`) e as variáveis de `.env` carregadas na sessão:

```powershell
$env:ELASTICSEARCH_URL = "http://127.0.0.1:19200"
$env:REDIS_URL = "redis://127.0.0.1:26379/0"
$env:IMAGENS_BASE_DIR = "data/processed/enade"
.\.venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

### Passo 7. Demonstrar Health, Auth LDAP/JWT, RBAC, Cache Redis, Sessões e Exportação

Em outro terminal PowerShell:

```powershell
# 1. Health e Readiness
Invoke-RestMethod "http://127.0.0.1:8000/health"
Invoke-RestMethod "http://127.0.0.1:8000/health/ready"

# 2. Login real via OpenLDAP LDAPS (substitua pelos valores do .env local)
$tokEst = (Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/auth/login" -ContentType "application/json" -Body '{"username":"estudante1","password":"<SENHA_ESTUDANTE>"}').access_token
$tokProf = (Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/auth/login" -ContentType "application/json" -Body '{"username":"professor1","password":"<SENHA_PROFESSOR>"}').access_token
$hdrEst = @{ Authorization = "Bearer $tokEst" }
$hdrProf = @{ Authorization = "Bearer $tokProf" }

# 3. Busca com cache MISS -> HIT (observe o cabeçalho X-Cache)
(Invoke-WebRequest "http://127.0.0.1:8000/api/questoes?termo=UML&ano=2021&tipo_questao=objetiva" -Headers $hdrEst).Headers["X-Cache"]
(Invoke-WebRequest "http://127.0.0.1:8000/api/questoes?termo=UML&ano=2021&tipo_questao=objetiva" -Headers $hdrEst).Headers["X-Cache"]

# 4. Recuperação por ID (Q09 com diagrama UML e Q33 anulada com 5 alternativas gráficas)
Invoke-RestMethod "http://127.0.0.1:8000/api/questoes/enade-sistemas-de-informacao-2021-ce-obj-q09" -Headers $hdrEst
Invoke-RestMethod "http://127.0.0.1:8000/api/questoes/enade-sistemas-de-informacao-2021-ce-obj-q33" -Headers $hdrEst

# 5. RBAC: professor acessa estatísticas e métricas de cache; estudante recebe 403
Invoke-RestMethod "http://127.0.0.1:8000/api/estatisticas" -Headers $hdrProf
Invoke-RestMethod "http://127.0.0.1:8000/api/metricas/cache" -Headers $hdrProf

# 6. Sessão persistente, lista e exportação PDF com imagens reais (gravando em $env:TEMP para manter o repositório limpo)
$sess = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/sessoes" -Headers $hdrEst
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/lista/questoes" -Headers $hdrEst -ContentType "application/json" -Body (@{ questao_id = "enade-sistemas-de-informacao-2021-ce-obj-q09"; session_id = $sess.session_id } | ConvertTo-Json)
Invoke-WebRequest -Uri "http://127.0.0.1:8000/api/lista/exportar/pdf?session_id=$($sess.session_id)" -Headers $hdrEst -OutFile "$env:TEMP\demo_estudante.pdf"
Invoke-WebRequest -Method Post -Uri "http://127.0.0.1:8000/api/exportar/pdf" -Headers $hdrProf -ContentType "application/json" -Body '{"questao_ids":["enade-sistemas-de-informacao-2021-ce-obj-q09","enade-sistemas-de-informacao-2021-ce-obj-q33"],"incluir_gabarito":true}' -OutFile "$env:TEMP\demo_professor.pdf"
```

### Passo 8. Limpar o ambiente isolado após a demonstração

```powershell
docker compose -p enade-bench53 -f docker-compose.bench53.yml down -v
```

---

## Parte 2 — Demonstração da Pilha de Segurança Serviço-a-Serviço (`docker-compose.security.yml`)

```powershell
# Verificar saúde da pilha segura (OpenLDAP, KDC, Kafka SASL_SSL/GSSAPI, Elasticsearch HTTPS)
docker ps --filter "name=enade-" --format "table {{.Names}}\t{{.Status}}"

# Listar tópicos e ACLs de menor privilégio no Kafka Kerberos (SASL_SSL/GSSAPI)
docker exec enade-kafka-krb5 bash -c "KAFKA_OPTS='-Djava.security.auth.login.config=/etc/kafka/jaas/kafka_server_jaas.conf -Djava.security.krb5.conf=/etc/krb5.conf' /opt/kafka/bin/kafka-acls.sh --bootstrap-server kafka-krb5:9094 --command-config /etc/kafka/jaas/client_gssapi.properties --list"

# Executar suíte real de segurança (LDAPS, StartTLS, RBAC, Elasticsearch HTTPS e menor privilégio svc_api)
$env:RUN_LIVE_SECURITY_TESTS = "1"
.\.venv\Scripts\python.exe -m pytest tests/test_integracao_ldap_real.py tests/test_seguranca_servicos.py -v
```

---

## Parte 3 — Apresentação das Métricas e Gráficos da Issue #53

- Abrir o relatório técnico completo em [relatorio_issue53.md](../evidencias/issue53/relatorio_issue53.md) e os 7 gráficos PNG em `docs/evidencias/issue53/graficos/`.
- Validar matematicamente todas as tabelas e cabeçalhos dos gráficos ao vivo:
  ```powershell
  .\.venv\Scripts\python.exe -m pytest tests/test_benchmarks_issue53.py -v
  ```
- **Nota obrigatória durante a apresentação:** explicitar sempre as limitações experimentais (máquina única local, pilha experimental Kafka/ES sem TLS/GSSAPI, `enade-openldap` em modo somente leitura, ausência de ganho do `p99` sob concorrência `c=8` com cache Redis e caráter experimental do consumidor de benchmark).

---

## Parte 4 — Comandos de Regressão Completa do Backend

```powershell
.\.venv\Scripts\python.exe scripts\validar_modelo.py
.\.venv\Scripts\python.exe -m pytest -q
```

---

## Itens Reservados para a Fase 2 (Dependentes da Issue #52 / PR #60)

- Execução do servidor frontend (`frontend/`) apontando para a API REST autenticada.
- Tela de login LDAP/JWT e comportamento visual por perfil (`estudante` vs. `professor`).
- Busca interativa, filtros, exibição de diagramas/alternativas gráficas e gestão visual de listas no navegador.
- Download de JSON/PDF disparado pela interface web e capturas de tela reais do fluxo completo.
