FROM debian:bookworm-slim

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        slapd \
        ldap-utils \
        openssl \
        ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir -p /etc/ldap/certs /var/lib/ldap /etc/ldap/slapd.d /var/run/slapd \
    && chown -R openldap:openldap /etc/ldap/certs /var/lib/ldap /etc/ldap/slapd.d /var/run/slapd

COPY entrypoint.sh /usr/local/bin/openldap-entrypoint.sh
RUN sed -i 's/\r$//' /usr/local/bin/openldap-entrypoint.sh \
    && chmod +x /usr/local/bin/openldap-entrypoint.sh

EXPOSE 389 636

HEALTHCHECK --interval=10s --timeout=5s --retries=12 --start-period=15s \
    CMD ldapwhoami -x -H ldaps://127.0.0.1:636 -o tls_cacert=/etc/ldap/certs/ca.crt >/dev/null 2>&1 || exit 1

ENTRYPOINT ["/usr/local/bin/openldap-entrypoint.sh"]
