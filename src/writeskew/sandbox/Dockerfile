FROM python:3.12-slim

WORKDIR /ws

COPY pyproject.toml README.md LICENSE NOTICE ./
COPY src/ ./src/

RUN pip install --no-cache-dir --default-timeout=1000 --retries 10 .

RUN useradd --create-home --uid 10002 ws
USER ws

CMD ["sleep", "infinity"]
