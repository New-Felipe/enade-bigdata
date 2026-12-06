#!/usr/bin/env bash
set -euo pipefail

ES_URL="${ELASTICSEARCH_URL:-https://elasticsearch-sec:9200}"
CA_CRT="${ELASTICSEARCH_CA_CERTS:-/usr/share/elasticsearch/config/certs/ca.crt}"
ELASTIC_PW="${ELASTIC_SEC_PASSWORD:?ELASTIC_SEC_PASSWORD must be set}"
API_USER="${ELASTIC_API_USER:-svc_api}"
API_PW="${ELASTIC_API_PASSWORD:?ELASTIC_API_PASSWORD must be set}"
CONSUMER_USER="${ELASTIC_CONSUMER_USER:-svc_consumer}"
CONSUMER_PW="${ELASTIC_CONSUMER_PASSWORD:?ELASTIC_CONSUMER_PASSWORD must be set}"
INDICE="${ELASTICSEARCH_INDEX:-enade-questoes}"
MAPPING_FILE="${ELASTICSEARCH_MAPPING_FILE:-/usr/local/share/enade/indice-questoes.json}"

if [ ! -f "${CA_CRT}" ]; then
    echo "[es-bootstrap] ERRO: Certificado CA nao encontrado em ${CA_CRT}." >&2
    exit 1
fi

# Passa credencial administrativa via stdin (-K -) para nunca expor senha em argv/logs
es_status() {
    local method="$1"
    local path="$2"
    local body="${3:-}"
    if [ -n "${body}" ]; then
        printf 'user = "elastic:%s"\n' "${ELASTIC_PW}" | curl -sS --max-time 15 -o /tmp/es_resp.json -w '%{http_code}' \
            --cacert "${CA_CRT}" -K - -X "${method}" \
            -H "Content-Type: application/json" \
            --data-binary "${body}" \
            "${ES_URL}${path}"
    elif [ "${method}" = "HEAD" ]; then
        printf 'user = "elastic:%s"\n' "${ELASTIC_PW}" | curl -sS --max-time 15 -o /dev/null -w '%{http_code}' \
            --cacert "${CA_CRT}" -K - --head \
            "${ES_URL}${path}"
    else
        printf 'user = "elastic:%s"\n' "${ELASTIC_PW}" | curl -sS --max-time 15 -o /tmp/es_resp.json -w '%{http_code}' \
            --cacert "${CA_CRT}" -K - -X "${method}" \
            "${ES_URL}${path}"
    fi
}

es_status_file() {
    local method="$1"
    local path="$2"
    local file_path="$3"
    printf 'user = "elastic:%s"\n' "${ELASTIC_PW}" | curl -sS --max-time 15 -o /tmp/es_resp.json -w '%{http_code}' \
        --cacert "${CA_CRT}" -K - -X "${method}" \
        -H "Content-Type: application/json" \
        --data-binary "@${file_path}" \
        "${ES_URL}${path}"
}

# Aguarda Elasticsearch HTTPS responder autenticado
for _ in $(seq 1 30); do
    code="$(es_status GET /_cluster/health || true)"
    if [ "${code}" = "200" ]; then
        break
    fi
    sleep 2
done

if [ "$(es_status GET /_cluster/health)" != "200" ]; then
    echo "[es-bootstrap] ERRO: Elasticsearch HTTPS indisponivel ou credencial administrativa invalida." >&2
    exit 1
fi

# 1. Role de leitura minima para a API REST (cria somente se ausente)
if [ "$(es_status GET /_security/role/enade_api_reader)" = "404" ]; then
    rc="$(es_status PUT /_security/role/enade_api_reader "{\"indices\":[{\"names\":[\"${INDICE}\"],\"privileges\":[\"read\"]}]}")"
    if [ "${rc}" != "200" ]; then
        echo "[es-bootstrap] ERRO ao criar role enade_api_reader (HTTP ${rc})." >&2
        exit 1
    fi
    echo "[es-bootstrap] Role enade_api_reader criada."
else
    echo "[es-bootstrap] Role enade_api_reader ja existente (preservada)."
fi

# 2. Role de escrita minima para o consumidor Kafka (cria somente se ausente)
if [ "$(es_status GET /_security/role/enade_consumer_writer)" = "404" ]; then
    rc="$(es_status PUT /_security/role/enade_consumer_writer "{\"indices\":[{\"names\":[\"${INDICE}\"],\"privileges\":[\"read\",\"write\",\"create_index\"]}]}")"
    if [ "${rc}" != "200" ]; then
        echo "[es-bootstrap] ERRO ao criar role enade_consumer_writer (HTTP ${rc})." >&2
        exit 1
    fi
    echo "[es-bootstrap] Role enade_consumer_writer criada."
else
    echo "[es-bootstrap] Role enade_consumer_writer ja existente (preservada)."
fi

# 3. Usuario de servico da API (cria somente se ausente, sem sobrescrever senha existente)
if [ "$(es_status GET "/_security/user/${API_USER}")" = "404" ]; then
    rc="$(es_status POST "/_security/user/${API_USER}" "{\"password\":\"${API_PW}\",\"roles\":[\"enade_api_reader\"],\"full_name\":\"Servico API ENADE (somente leitura)\"}")"
    if [ "${rc}" != "200" ]; then
        echo "[es-bootstrap] ERRO ao criar usuario ${API_USER} (HTTP ${rc})." >&2
        exit 1
    fi
    echo "[es-bootstrap] Usuario ${API_USER} criado com role enade_api_reader."
else
    echo "[es-bootstrap] Usuario ${API_USER} ja existente (preservado sem alterar senha)."
fi

# 4. Usuario de servico do consumidor Kafka (cria somente se ausente)
if [ "$(es_status GET "/_security/user/${CONSUMER_USER}")" = "404" ]; then
    rc="$(es_status POST "/_security/user/${CONSUMER_USER}" "{\"password\":\"${CONSUMER_PW}\",\"roles\":[\"enade_consumer_writer\"],\"full_name\":\"Servico Consumidor Kafka ENADE\"}")"
    if [ "${rc}" != "200" ]; then
        echo "[es-bootstrap] ERRO ao criar usuario ${CONSUMER_USER} (HTTP ${rc})." >&2
        exit 1
    fi
    echo "[es-bootstrap] Usuario ${CONSUMER_USER} criado com role enade_consumer_writer."
else
    echo "[es-bootstrap] Usuario ${CONSUMER_USER} ja existente (preservado sem alterar senha)."
fi

# 5. Garante existencia do indice sem apagar ou recriar indice existente
if [ "$(es_status HEAD "/${INDICE}")" = "404" ]; then
    if [ -f "${MAPPING_FILE}" ]; then
        rc="$(es_status_file PUT "/${INDICE}" "${MAPPING_FILE}")"
    else
        rc="$(es_status PUT "/${INDICE}" '{"mappings":{"properties":{"ano":{"type":"integer"},"curso":{"type":"keyword"},"tipo_questao":{"type":"keyword"},"enunciado":{"type":"text"}}}}')"
    fi
    if [ "${rc}" != "200" ]; then
        echo "[es-bootstrap] ERRO ao criar indice ${INDICE} (HTTP ${rc})." >&2
        exit 1
    fi
    echo "[es-bootstrap] Indice ${INDICE} criado com mapping canonico."
else
    echo "[es-bootstrap] Indice ${INDICE} ja existente (preservado)."
    # Garante aditivamente os campos de imagem introduzidos na PR #57 sem apagar/recriar o indice
    rc="$(es_status PUT "/${INDICE}/_mapping" '{"properties":{"imagens_enunciado":{"type":"keyword"},"alternativas":{"properties":{"imagem":{"type":"keyword"}}}}}')"
    if [ "${rc}" != "200" ]; then
        echo "[es-bootstrap] ERRO ao sincronizar campos aditivos do mapping de ${INDICE} (HTTP ${rc})." >&2
        exit 1
    fi
    echo "[es-bootstrap] Mapping aditivo de ${INDICE} sincronizado (imagens_enunciado e alternativas.imagem)."
fi

rm -f /tmp/es_resp.json
echo "[es-bootstrap] Bootstrap de seguranca do Elasticsearch concluido com sucesso."
