#!/usr/bin/env bash
set -euo pipefail

KRB5_REALM="${KRB5_REALM:-ENADE.LOCAL}"
KRB5_MASTER_KEY="${KRB5_MASTER_KEY:?KRB5_MASTER_KEY must be set}"
KRB5_ADMIN_PASSWORD="${KRB5_ADMIN_PASSWORD:?KRB5_ADMIN_PASSWORD must be set}"
KRB5_TEST_USER="${KRB5_TEST_USER:-teste_krb}"
KRB5_TEST_USER_PASSWORD="${KRB5_TEST_USER_PASSWORD:-}"
KAFKA_KEYTAB_UID="${KAFKA_KEYTAB_UID:-1000}"
KAFKA_KEYTAB_GID="${KAFKA_KEYTAB_GID:-1000}"

KEYTAB_DIR="/var/krb5/keytabs"
INIT_MARKER="/var/lib/krb5kdc/.enade_kdc_initialized"

mkdir -p /var/lib/krb5kdc /etc/krb5kdc "${KEYTAB_DIR}"
echo "*/admin@${KRB5_REALM} *" > /etc/krb5kdc/kadm5.acl

if [ ! -f "${INIT_MARKER}" ]; then
    echo "[kdc] Inicializando base Kerberos para realm ${KRB5_REALM}..."
    rm -f /var/lib/krb5kdc/principal* /var/lib/krb5kdc/.k5.* "${KEYTAB_DIR}"/*.keytab

    kdb5_util create -s -r "${KRB5_REALM}" -P "${KRB5_MASTER_KEY}"

    # Principal administrativo (senha via stdin para nao expor em argv e suportar caracteres especiais)
    printf '%s\n%s\n' "${KRB5_ADMIN_PASSWORD}" "${KRB5_ADMIN_PASSWORD}" | kadmin.local -q "addprinc admin/admin@${KRB5_REALM}" >/dev/null

    # Principal interno de healthcheck do proprio KDC
    kadmin.local -q "addprinc -randkey healthcheck/kdc@${KRB5_REALM}"
    kadmin.local -q "ktadd -k ${KEYTAB_DIR}/healthcheck.keytab healthcheck/kdc@${KRB5_REALM}"
    chmod 0600 "${KEYTAB_DIR}/healthcheck.keytab"

    # Broker Kafka seguro (DNS interno kafka-krb5 e localhost para testes locais)
    kadmin.local -q "addprinc -randkey kafka/kafka-krb5@${KRB5_REALM}"
    kadmin.local -q "addprinc -randkey kafka/localhost@${KRB5_REALM}"
    kadmin.local -q "ktadd -k ${KEYTAB_DIR}/kafka.keytab kafka/kafka-krb5@${KRB5_REALM} kafka/localhost@${KRB5_REALM}"

    # Servicos clientes (producer, consumer e api sem permissao de escrita no Kafka)
    kadmin.local -q "addprinc -randkey producer/enade@${KRB5_REALM}"
    kadmin.local -q "ktadd -k ${KEYTAB_DIR}/producer.keytab producer/enade@${KRB5_REALM}"

    kadmin.local -q "addprinc -randkey consumer/enade@${KRB5_REALM}"
    kadmin.local -q "ktadd -k ${KEYTAB_DIR}/consumer.keytab consumer/enade@${KRB5_REALM}"

    kadmin.local -q "addprinc -randkey api/enade@${KRB5_REALM}"
    kadmin.local -q "ktadd -k ${KEYTAB_DIR}/api.keytab api/enade@${KRB5_REALM}"

    # Usuario opcional para validacao de autenticacao por senha via kinit
    if [ -n "${KRB5_TEST_USER_PASSWORD}" ]; then
        printf '%s\n%s\n' "${KRB5_TEST_USER_PASSWORD}" "${KRB5_TEST_USER_PASSWORD}" | kadmin.local -q "addprinc ${KRB5_TEST_USER}@${KRB5_REALM}" >/dev/null
    fi

    # Protecao estrita dos keytabs (sem leitura world-readable; owner=UID 1000 para broker/clientes Kafka)
    chown "${KAFKA_KEYTAB_UID}:${KAFKA_KEYTAB_GID}" \
        "${KEYTAB_DIR}/kafka.keytab" \
        "${KEYTAB_DIR}/producer.keytab" \
        "${KEYTAB_DIR}/consumer.keytab" \
        "${KEYTAB_DIR}/api.keytab"
    chmod 0400 \
        "${KEYTAB_DIR}/kafka.keytab" \
        "${KEYTAB_DIR}/producer.keytab" \
        "${KEYTAB_DIR}/consumer.keytab" \
        "${KEYTAB_DIR}/api.keytab"

    touch "${INIT_MARKER}"
    echo "[kdc] Base Kerberos ${KRB5_REALM} e keytabs gerados com sucesso."
fi

# Distribui cada keytab para seu volume isolado por servico (migracao nao destrutiva)
for svc in kafka producer consumer api; do
    DEST_DIR="/var/krb5/isolated/${svc}"
    if [ -d "${DEST_DIR}" ] && [ -f "${KEYTAB_DIR}/${svc}.keytab" ]; then
        cp "${KEYTAB_DIR}/${svc}.keytab" "${DEST_DIR}/${svc}.keytab"
        chown "${KAFKA_KEYTAB_UID}:${KAFKA_KEYTAB_GID}" "${DEST_DIR}/${svc}.keytab"
        chmod 0400 "${DEST_DIR}/${svc}.keytab"
    fi
done

kadmind
exec krb5kdc -n
