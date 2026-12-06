FROM debian:bookworm-slim

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        krb5-kdc \
        krb5-admin-server \
        krb5-user \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir -p /var/lib/krb5kdc /etc/krb5kdc /var/krb5/keytabs

COPY krb5.conf /etc/krb5.conf
COPY kdc.conf /etc/krb5kdc/kdc.conf
COPY entrypoint.sh /usr/local/bin/kdc-entrypoint.sh

RUN sed -i 's/\r$//' /etc/krb5.conf /etc/krb5kdc/kdc.conf /usr/local/bin/kdc-entrypoint.sh \
    && chmod +x /usr/local/bin/kdc-entrypoint.sh

EXPOSE 88/tcp 88/udp 749/tcp

HEALTHCHECK --interval=10s --timeout=5s --retries=6 --start-period=10s \
    CMD kinit -kt /var/krb5/keytabs/healthcheck.keytab healthcheck/kdc@ENADE.LOCAL -c /tmp/kdc-hc.ccache \
        && klist -s -c /tmp/kdc-hc.ccache \
        && kdestroy -c /tmp/kdc-hc.ccache

ENTRYPOINT ["/usr/local/bin/kdc-entrypoint.sh"]
