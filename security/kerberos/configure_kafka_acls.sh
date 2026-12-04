#!/usr/bin/env bash
set -euo pipefail

BOOTSTRAP="${1:-kafka-krb5:9094}"
CONFIG="/etc/kafka/jaas/client_gssapi.properties"
export KAFKA_OPTS="-Djava.security.auth.login.config=/etc/kafka/jaas/kafka_server_jaas.conf -Djava.security.krb5.conf=/etc/krb5.conf"

/opt/kafka/bin/kafka-topics.sh --bootstrap-server "${BOOTSTRAP}" --command-config "${CONFIG}" \
    --create --if-not-exists --topic enade-questoes --partitions 1 --replication-factor 1

/opt/kafka/bin/kafka-topics.sh --bootstrap-server "${BOOTSTRAP}" --command-config "${CONFIG}" \
    --create --if-not-exists --topic enade-questoes-dlq --partitions 1 --replication-factor 1

# Producer: apenas Write e Describe em enade-questoes
/opt/kafka/bin/kafka-acls.sh --bootstrap-server "${BOOTSTRAP}" --command-config "${CONFIG}" \
    --add --allow-principal User:producer --operation Write --operation Describe --topic enade-questoes

# Consumer: Read/Describe em enade-questoes, Write/Describe na DLQ e Read no grupo enade-validacao
/opt/kafka/bin/kafka-acls.sh --bootstrap-server "${BOOTSTRAP}" --command-config "${CONFIG}" \
    --add --allow-principal User:consumer --operation Read --operation Describe --topic enade-questoes

/opt/kafka/bin/kafka-acls.sh --bootstrap-server "${BOOTSTRAP}" --command-config "${CONFIG}" \
    --add --allow-principal User:consumer --operation Write --operation Describe --topic enade-questoes-dlq

/opt/kafka/bin/kafka-acls.sh --bootstrap-server "${BOOTSTRAP}" --command-config "${CONFIG}" \
    --add --allow-principal User:consumer --operation Read --group enade-validacao

echo "[kafka-krb5] Topicos e ACLs Kerberos configurados com sucesso."
