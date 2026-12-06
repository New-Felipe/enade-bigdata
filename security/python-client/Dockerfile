FROM python:3.12-slim-bookworm

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        gcc \
        pkg-config \
        libkrb5-dev \
        krb5-user \
        ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd -g 1000 enade \
    && useradd -m -u 1000 -g 1000 enade

WORKDIR /app

COPY requirements.txt /tmp/requirements.txt
COPY security/python-client/requirements-gssapi.txt /tmp/requirements-gssapi.txt

RUN pip install --no-cache-dir -r /tmp/requirements.txt -r /tmp/requirements-gssapi.txt \
    && rm -f /tmp/requirements.txt /tmp/requirements-gssapi.txt

USER 1000:1000
