#!/usr/bin/env bash
set -euo pipefail

CERT_DIR="/certs"
CA_KEY="${CERT_DIR}/ca.key"
CA_CRT="${CERT_DIR}/ca.crt"
HTTP_KEY="${CERT_DIR}/http.key"
HTTP_CSR="${CERT_DIR}/http.csr"
HTTP_CRT="${CERT_DIR}/http.crt"
EXT_FILE="${CERT_DIR}/http.ext"

mkdir -p "${CERT_DIR}"

NEEDS_GEN=0
if [ ! -f "${CA_CRT}" ] || [ ! -f "${HTTP_CRT}" ] || [ ! -f "${HTTP_KEY}" ]; then
    NEEDS_GEN=1
elif ! openssl x509 -in "${CA_CRT}" -noout -text 2>/dev/null | grep -q "Certificate Sign"; then
    echo "[es-certs] Regenerando CA com extensoes RFC 5280 (basicConstraints + keyCertSign)..."
    NEEDS_GEN=1
fi

if [ "${NEEDS_GEN}" = "1" ]; then
    echo "[es-certs] Gerando CA local e certificado TLS HTTPS para Elasticsearch..."
    openssl req -x509 -newkey rsa:2048 -nodes -days 365 \
        -keyout "${CA_KEY}" \
        -out "${CA_CRT}" \
        -subj "/CN=ENADE ES Local CA/O=ENADE Big Data" \
        -addext "basicConstraints=critical,CA:TRUE" \
        -addext "keyUsage=critical,keyCertSign,cRLSign" \
        -addext "subjectKeyIdentifier=hash" >/dev/null 2>&1

    openssl req -newkey rsa:2048 -nodes \
        -keyout "${HTTP_KEY}" \
        -out "${HTTP_CSR}" \
        -subj "/CN=elasticsearch-sec/O=ENADE Big Data" >/dev/null 2>&1

    cat > "${EXT_FILE}" <<EOF
authorityKeyIdentifier=keyid,issuer
basicConstraints=CA:FALSE
keyUsage=digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectAltName=DNS:elasticsearch-sec,DNS:enade-elasticsearch-sec,DNS:localhost,IP:127.0.0.1
EOF

    openssl x509 -req -in "${HTTP_CSR}" \
        -CA "${CA_CRT}" -CAkey "${CA_KEY}" -CAcreateserial \
        -out "${HTTP_CRT}" -days 365 -sha256 -extfile "${EXT_FILE}" >/dev/null 2>&1

    rm -f "${HTTP_CSR}" "${EXT_FILE}"
fi

# Elasticsearch container executa como UID 1000 (elasticsearch)
chown 1000:1000 "${CA_CRT}" "${HTTP_CRT}" "${HTTP_KEY}"
chmod 0644 "${CA_CRT}" "${HTTP_CRT}"
chmod 0600 "${HTTP_KEY}" "${CA_KEY}"

# Exporta apenas certificado publico da CA para validacao TLS no host/API
if [ -d "/public" ]; then
    cp "${CA_CRT}" /public/ca.crt
    chmod 0644 /public/ca.crt
fi

echo "[es-certs] Certificados TLS prontos."
