#!/usr/bin/env bash
set -euo pipefail

CERT_DIR="/certs"
CA_KEY="${CERT_DIR}/ca.key"
CA_CRT="${CERT_DIR}/ca.crt"
SRV_KEY="${CERT_DIR}/kafka.key"
SRV_CSR="${CERT_DIR}/kafka.csr"
SRV_CRT="${CERT_DIR}/kafka.crt"
EXT_FILE="${CERT_DIR}/kafka.ext"
KEYSTORE="${CERT_DIR}/kafka.keystore.p12"
STORE_PW="${KAFKA_TLS_STORE_PASSWORD:?KAFKA_TLS_STORE_PASSWORD must be set}"

mkdir -p "${CERT_DIR}"

NEEDS_GEN=0
if [ ! -f "${CA_CRT}" ] || [ ! -f "${SRV_CRT}" ] || [ ! -f "${SRV_KEY}" ] || [ ! -f "${KEYSTORE}" ]; then
    NEEDS_GEN=1
elif ! openssl x509 -in "${CA_CRT}" -noout -text 2>/dev/null | grep -q "Certificate Sign"; then
    echo "[kafka-tls] Regenerando CA com extensoes RFC 5280..."
    NEEDS_GEN=1
fi

if [ "${NEEDS_GEN}" = "1" ]; then
    echo "[kafka-tls] Gerando CA local RFC 5280 e keystore PKCS12 para Kafka SASL_SSL..."
    openssl req -x509 -newkey rsa:2048 -nodes -days 365 \
        -keyout "${CA_KEY}" \
        -out "${CA_CRT}" \
        -subj "/CN=ENADE Kafka Local CA/O=ENADE Big Data" \
        -addext "basicConstraints=critical,CA:TRUE" \
        -addext "keyUsage=critical,keyCertSign,cRLSign" \
        -addext "subjectKeyIdentifier=hash" >/dev/null 2>&1

    openssl req -newkey rsa:2048 -nodes \
        -keyout "${SRV_KEY}" \
        -out "${SRV_CSR}" \
        -subj "/CN=kafka-krb5/O=ENADE Big Data" >/dev/null 2>&1

    cat > "${EXT_FILE}" <<EOF
authorityKeyIdentifier=keyid,issuer
basicConstraints=CA:FALSE
keyUsage=digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth,clientAuth
subjectAltName=DNS:kafka-krb5,DNS:enade-kafka-krb5,DNS:localhost,IP:127.0.0.1
EOF

    openssl x509 -req -in "${SRV_CSR}" \
        -CA "${CA_CRT}" -CAkey "${CA_KEY}" -CAcreateserial \
        -out "${SRV_CRT}" -days 365 -sha256 -extfile "${EXT_FILE}" >/dev/null 2>&1

    KAFKA_P12_PW="${STORE_PW}" openssl pkcs12 -export \
        -in "${SRV_CRT}" \
        -inkey "${SRV_KEY}" \
        -certfile "${CA_CRT}" \
        -name kafka \
        -out "${KEYSTORE}" \
        -passout env:KAFKA_P12_PW >/dev/null 2>&1

    rm -f "${SRV_CSR}" "${EXT_FILE}"
fi

# Kafka executa como UID 1000 (appuser)
chown 1000:1000 "${CA_CRT}" "${SRV_CRT}" "${KEYSTORE}"
chmod 0644 "${CA_CRT}" "${SRV_CRT}"
chmod 0400 "${KEYSTORE}"
chmod 0600 "${CA_KEY}" "${SRV_KEY}"

# Exporta apenas o certificado publico da CA para clientes (nunca chaves/keystores)
if [ -d "/public" ]; then
    cp "${CA_CRT}" /public/ca.crt
    chmod 0644 /public/ca.crt
fi

echo "[kafka-tls] Certificados TLS e keystore Kafka prontos."
