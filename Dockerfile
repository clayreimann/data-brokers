FROM python:3.15-alpine@sha256:13776e2caf0d34b5e76aedb7cec8682d4912b694e2cfda15ec7391124c1d211b AS base

FROM base AS upstream-test
WORKDIR /test
COPY requirements.txt /tmp/requirements.txt
RUN set -eu; \
    version="$(sed -n 's/^fuck-data-brokers==\([^ ]*\).*/\1/p' /tmp/requirements.txt)"; \
    wget -qO /tmp/sdist.tar.gz "https://files.pythonhosted.org/packages/source/f/fuck-data-brokers/fuck_data_brokers-$version.tar.gz"; \
    sum="$(sha256sum /tmp/sdist.tar.gz | cut -d' ' -f1)"; \
    grep -qF -- "--hash=sha256:$sum" /tmp/requirements.txt; \
    tar -xzf /tmp/sdist.tar.gz --strip-components=1; \
    chown -R 1001:1001 /test
# Upstream's permission tests need a non-root user.
USER 1001:1001
RUN set -eu; \
    export HOME=/tmp PYTHONDONTWRITEBYTECODE=1; \
    python -m unittest -v; \
    python fuck_data_brokers.py --help

FROM base AS runtime
RUN apk add --no-cache tzdata
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir --require-hashes --no-deps --only-binary=:all: -r /tmp/requirements.txt \
    && rm /tmp/requirements.txt \
    && mkdir /data /config \
    && chown 1001:1001 /data \
    && printf '#!/bin/sh\nexec python -m databrokers "$@"\n' > /usr/local/bin/databrokers \
    && chmod 0755 /usr/local/bin/databrokers
COPY databrokers /app/databrokers
RUN python -m compileall -q /app
ENV PYTHONPATH=/app \
    HOME=/tmp \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
WORKDIR /data
USER 1001:1001
ENTRYPOINT ["databrokers"]
CMD ["serve"]

FROM runtime AS test
COPY tests /app/tests
RUN cd /app && SIMULATION_REPORT=1 python -m unittest -v

FROM runtime
