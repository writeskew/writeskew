FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1

WORKDIR /ws

# OpenSSL is already included in python:3.12-slim; install if missing as fallback
RUN which openssl >/dev/null 2>&1 || (apt-get update && apt-get install -y --no-install-recommends openssl && rm -rf /var/lib/apt/lists/*)

RUN useradd --create-home --uid 10003 ws && \
    mkdir -p /ca && \
    chown -R ws:ws /ca /ws

COPY server.py entrypoint.py ./

USER ws

CMD ["python", "-u", "entrypoint.py"]
