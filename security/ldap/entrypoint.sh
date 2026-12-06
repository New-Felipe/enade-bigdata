#!/usr/bin/env bash
set -euo pipefail

LDAP_DOMAIN="${LDAP_DOMAIN:-enade.local}"
LDAP_BASE_DN="${LDAP_BASE_DN:-dc=enade,dc=local}"
LDAP_ORG="${LDAP_ORG:-ENADE Big Data}"
LDAP_ADMIN_DN="${LDAP_ADMIN_DN:-cn=admin,${LDAP_BASE_DN}}"
LDAP_ADMIN_PASSWORD="${LDAP_ADMIN_PASSWORD:?LDAP_ADMIN_PASSWORD must be set}"
LDAP_BIND_USER="${LDAP_BIND_USER:-svc-api}"
LDAP_BIND_PASSWORD="${LDAP_BIND_PASSWORD:?LDAP_BIND_PASSWORD must be set}"
LDAP_REQUIRE_TLS="${LDAP_REQUIRE_TLS:-true}"

LDAP_TEST_ESTUDANTE_UID="${LDAP_TEST_ESTUDANTE_UID:-estudante1}"
LDAP_TEST_ESTUDANTE_PASSWORD="${LDAP_TEST_ESTUDANTE_PASSWORD:-}"
LDAP_TEST_PROFESSOR_UID="${LDAP_TEST_PROFESSOR_UID:-professor1}"
LDAP_TEST_PROFESSOR_PASSWORD="${LDAP_TEST_PROFESSOR_PASSWORD:-}"

CERT_DIR="/etc/ldap/certs"
CA_KEY="${CERT_DIR}/ca.key"
CA_CRT="${CERT_DIR}/ca.crt"
SRV_KEY="${CERT_DIR}/server.key"
SRV_CSR="${CERT_DIR}/server.csr"
SRV_CRT="${CERT_DIR}/server.crt"
EXT_FILE="${CERT_DIR}/server.ext"
INIT_MARKER="/var/lib/ldap/.enade_initialized"

mkdir -p "${CERT_DIR}" /var/lib/ldap /etc/ldap/slapd.d /var/run/slapd

# 1. Geracao idempotente de CA local e certificado TLS do servidor LDAP
if [ ! -f "${CA_CRT}" ] || [ ! -f "${SRV_CRT}" ] || [ ! -f "${SRV_KEY}" ]; then
    echo "[openldap] Gerando certificados TLS locais para ${LDAP_DOMAIN}..."
    openssl req -x509 -newkey rsa:2048 -nodes -days 365 \
        -keyout "${CA_KEY}" \
        -out "${CA_CRT}" \
        -subj "/CN=ENADE Local Dev CA/O=ENADE Big Data" \
        -addext "basicConstraints=critical,CA:TRUE" \
        -addext "keyUsage=critical,keyCertSign,cRLSign" \
        -addext "subjectKeyIdentifier=hash" >/dev/null 2>&1

    openssl req -newkey rsa:2048 -nodes \
        -keyout "${SRV_KEY}" \
        -out "${SRV_CSR}" \
        -subj "/CN=openldap/O=ENADE Big Data" >/dev/null 2>&1

    cat > "${EXT_FILE}" <<EOF
authorityKeyIdentifier=keyid,issuer
basicConstraints=CA:FALSE
keyUsage=digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectAltName=DNS:openldap,DNS:enade-openldap,DNS:localhost,IP:127.0.0.1
EOF

    openssl x509 -req -in "${SRV_CSR}" \
        -CA "${CA_CRT}" -CAkey "${CA_KEY}" -CAcreateserial \
        -out "${SRV_CRT}" -days 365 -sha256 -extfile "${EXT_FILE}" >/dev/null 2>&1

    rm -f "${SRV_CSR}" "${EXT_FILE}"
else
    # Verifica conformidade RFC 5280 da CA existente SEM sobrescrever chaves/certificados em uso
    if ! openssl x509 -in "${CA_CRT}" -noout -text 2>/dev/null | grep -q "Certificate Sign"; then
        echo "[openldap] AVISO RFC 5280: CA existente em ${CA_CRT} nao possui extensao keyUsage=keyCertSign." >&2
        echo "[openldap] AVISO: CA e chave privada preservadas sem sobrescrita automatica. Execute rotacao planejada conforme README.md." >&2
    fi
fi

chown -R openldap:openldap "${CERT_DIR}" /var/lib/ldap /etc/ldap/slapd.d /var/run/slapd
chmod 0644 "${CA_CRT}" "${SRV_CRT}"
chmod 0600 "${CA_KEY}" "${SRV_KEY}"

# Exporta apenas o certificado publico da CA (nunca chaves privadas) para validacao TLS dos clientes
if [ -d "/etc/ldap/public" ]; then
    cp "${CA_CRT}" /etc/ldap/public/ca.crt
    chmod 0644 /etc/ldap/public/ca.crt
fi

# 2. Inicializacao idempotente da configuracao cn=config e diretorio ENADE
if [ ! -f "${INIT_MARKER}" ]; then
    echo "[openldap] Inicializando base ${LDAP_BASE_DN}..."
    rm -rf /etc/ldap/slapd.d/* /var/lib/ldap/*

    ADMIN_HASH="$(slappasswd -h '{SSHA}' -s "${LDAP_ADMIN_PASSWORD}")"
    BIND_HASH="$(slappasswd -h '{SSHA}' -s "${LDAP_BIND_PASSWORD}")"
    SECURITY_LINE=""
    if [ "${LDAP_REQUIRE_TLS}" = "true" ]; then
        SECURITY_LINE="olcSecurity: tls=1"
    fi

    cat > /tmp/init-config.ldif <<EOF
dn: cn=config
objectClass: olcGlobal
cn: config
olcPidFile: /var/run/slapd/slapd.pid
olcArgsFile: /var/run/slapd/slapd.args
olcTLSCACertificateFile: ${CA_CRT}
olcTLSCertificateFile: ${SRV_CRT}
olcTLSCertificateKeyFile: ${SRV_KEY}
olcTLSCipherSuite: NORMAL:-VERS-SSL3.0:-VERS-TLS1.0:-VERS-TLS1.1

dn: cn=module{0},cn=config
objectClass: olcModuleList
cn: module{0}
olcModulePath: /usr/lib/ldap
olcModuleLoad: back_mdb.la

dn: cn=schema,cn=config
objectClass: olcSchemaConfig
cn: schema

include: file:///etc/ldap/schema/core.ldif
include: file:///etc/ldap/schema/cosine.ldif
include: file:///etc/ldap/schema/nis.ldif
include: file:///etc/ldap/schema/inetorgperson.ldif

dn: olcDatabase={0}config,cn=config
objectClass: olcDatabaseConfig
olcDatabase: {0}config
olcAccess: {0}to * by dn.exact=gidNumber=0+uidNumber=0,cn=peercred,cn=external,cn=auth manage by * break

dn: olcDatabase={1}mdb,cn=config
objectClass: olcDatabaseConfig
objectClass: olcMdbConfig
olcDatabase: {1}mdb
olcSuffix: ${LDAP_BASE_DN}
olcRootDN: ${LDAP_ADMIN_DN}
olcRootPW: ${ADMIN_HASH}
olcDbDirectory: /var/lib/ldap
olcDbIndex: objectClass eq
olcDbIndex: cn,uid eq
olcDbIndex: member eq
${SECURITY_LINE}
olcAccess: {0}to attrs=userPassword by self write by anonymous auth by dn.exact="${LDAP_ADMIN_DN}" write by * none
olcAccess: {1}to * by dn.exact="${LDAP_ADMIN_DN}" write by dn.exact="uid=${LDAP_BIND_USER},ou=services,${LDAP_BASE_DN}" read by self read by * none
EOF

    slapadd -n 0 -F /etc/ldap/slapd.d -l /tmp/init-config.ldif
    rm -f /tmp/init-config.ldif

    FIRST_DC="$(echo "${LDAP_BASE_DN}" | sed -E 's/^dc=([^,]+).*/\1/')"

    cat > /tmp/init-data.ldif <<EOF
dn: ${LDAP_BASE_DN}
objectClass: top
objectClass: dcObject
objectClass: organization
o: ${LDAP_ORG}
dc: ${FIRST_DC}

dn: ou=services,${LDAP_BASE_DN}
objectClass: top
objectClass: organizationalUnit
ou: services

dn: uid=${LDAP_BIND_USER},ou=services,${LDAP_BASE_DN}
objectClass: top
objectClass: inetOrgPerson
uid: ${LDAP_BIND_USER}
cn: Servico API ENADE
sn: Service
userPassword: ${BIND_HASH}

dn: ou=users,${LDAP_BASE_DN}
objectClass: top
objectClass: organizationalUnit
ou: users

dn: ou=groups,${LDAP_BASE_DN}
objectClass: top
objectClass: organizationalUnit
ou: groups
EOF

    if [ -n "${LDAP_TEST_ESTUDANTE_PASSWORD}" ]; then
        ESTUDANTE_HASH="$(slappasswd -h '{SSHA}' -s "${LDAP_TEST_ESTUDANTE_PASSWORD}")"
        cat >> /tmp/init-data.ldif <<EOF

dn: uid=${LDAP_TEST_ESTUDANTE_UID},ou=users,${LDAP_BASE_DN}
objectClass: top
objectClass: inetOrgPerson
uid: ${LDAP_TEST_ESTUDANTE_UID}
cn: Estudante Teste ENADE
sn: Estudante
mail: ${LDAP_TEST_ESTUDANTE_UID}@${LDAP_DOMAIN}
userPassword: ${ESTUDANTE_HASH}

dn: cn=estudantes,ou=groups,${LDAP_BASE_DN}
objectClass: top
objectClass: groupOfNames
cn: estudantes
description: Perfil Estudante - consultas e busca de questoes ENADE
member: uid=${LDAP_TEST_ESTUDANTE_UID},ou=users,${LDAP_BASE_DN}
EOF
    fi

    if [ -n "${LDAP_TEST_PROFESSOR_PASSWORD}" ]; then
        PROFESSOR_HASH="$(slappasswd -h '{SSHA}' -s "${LDAP_TEST_PROFESSOR_PASSWORD}")"
        cat >> /tmp/init-data.ldif <<EOF

dn: uid=${LDAP_TEST_PROFESSOR_UID},ou=users,${LDAP_BASE_DN}
objectClass: top
objectClass: inetOrgPerson
uid: ${LDAP_TEST_PROFESSOR_UID}
cn: Professor Teste ENADE
sn: Professor
mail: ${LDAP_TEST_PROFESSOR_UID}@${LDAP_DOMAIN}
userPassword: ${PROFESSOR_HASH}

dn: cn=professores,ou=groups,${LDAP_BASE_DN}
objectClass: top
objectClass: groupOfNames
cn: professores
description: Perfil Professor - consultas e estatisticas da plataforma ENADE
member: uid=${LDAP_TEST_PROFESSOR_UID},ou=users,${LDAP_BASE_DN}
EOF
    fi

    slapadd -n 1 -F /etc/ldap/slapd.d -l /tmp/init-data.ldif
    rm -f /tmp/init-data.ldif

    touch "${INIT_MARKER}"
    chown -R openldap:openldap /etc/ldap/slapd.d /var/lib/ldap
    echo "[openldap] Diretorio ${LDAP_BASE_DN} inicializado com sucesso."
fi

if [ -f /etc/ldap/slapd.d/cn=config.ldif ] && grep -q "HIGH:!aNULL:!MD5" /etc/ldap/slapd.d/cn=config.ldif; then
    sed -i 's/HIGH:!aNULL:!MD5/NORMAL:-VERS-SSL3.0:-VERS-TLS1.0:-VERS-TLS1.1/g' /etc/ldap/slapd.d/cn=config.ldif
    chown openldap:openldap /etc/ldap/slapd.d/cn=config.ldif
fi

exec slapd -d 256 -u openldap -g openldap -F /etc/ldap/slapd.d -h "ldap:/// ldaps:/// ldapi:///"
