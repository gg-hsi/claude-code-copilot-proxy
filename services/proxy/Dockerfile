# LiteLLM proxy for Claude Code over GitHub Copilot, on the official Python slim (Debian) image.
# The image holds no project files and no secrets: copilot-config.yaml and the database/proxy
# values are supplied at run time by services/docker-compose/docker-compose.yml.

FROM docker.io/library/python:3.14-slim-trixie

# Same versions as pyproject.toml and the local venv. Not named PRISMA_VERSION: Prisma reads that
# variable as the npm CLI version, and build args are exported into RUN steps.
ARG LITELLM_PIN=1.111.1
ARG PRISMA_PY_PIN=0.11.0

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    NO_COLOR=1 \
    PRISMA_BINARY_CACHE_DIR=/opt/prisma \
    GITHUB_COPILOT_TOKEN_DIR=/data/github-copilot

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates openssl nodejs npm \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system app \
    && useradd --system --gid app --home-dir /home/app --create-home app \
    && mkdir -p /app /data/github-copilot /opt/prisma \
    && chown app:app /data/github-copilot /opt/prisma

RUN pip install "litellm[proxy]==${LITELLM_PIN}" "prisma==${PRISMA_PY_PIN}"

# Generate the Prisma client as src/helpers/db_tools.py does: the schema's generator is
# pointed at "python -m prisma" so it runs with this interpreter.
#
# The generated types.py holds about 43,000 TypedDicts. Python 3.14 evaluates each one's lazy
# annotations when the class is created, which makes "import prisma" take minutes, and the proxy
# start repeats that in several processes. String annotations avoid it. compileall is needed
# because PYTHONDONTWRITEBYTECODE stops the running container from caching the compiled files.
RUN SCHEMA="$(python -c 'import os, litellm; print(os.path.join(os.path.dirname(litellm.__file__), "proxy", "schema.prisma"))')" \
    && sed 's/provider[[:space:]]*=[[:space:]]*"prisma-client-py"/provider = "python -m prisma"/' "$SCHEMA" > /tmp/schema.prisma \
    && python -m prisma generate --schema /tmp/schema.prisma \
    && rm -f /tmp/schema.prisma \
    && PRISMA_DIR="$(python -c 'import importlib.util, os; print(os.path.dirname(importlib.util.find_spec("prisma").origin))')" \
    && sed -i '1i from __future__ import annotations' "$PRISMA_DIR/types.py" \
    && python -m compileall -q "$PRISMA_DIR"

COPY entrypoint.sh /usr/local/bin/proxy-entrypoint
RUN chmod 0755 /usr/local/bin/proxy-entrypoint

WORKDIR /app
USER app

# Port 443 as a non-root user needs the sysctl net.ipv4.ip_unprivileged_port_start=443 at run time.
# The proxy serves HTTPS when SSL_CERTFILE_PATH and SSL_KEYFILE_PATH name mounted files.
# services/docker-compose/docker-compose.yml sets all three.
EXPOSE 443

ENTRYPOINT ["proxy-entrypoint"]
CMD ["litellm", "--config", "/app/copilot-config.yaml", "--host", "0.0.0.0", "--port", "443"]
