FROM python:3.12-slim

RUN pip install --no-cache-dir "psycopg[binary]==3.3.6"
WORKDIR /ws
COPY gate.py egress_probe.py ./

RUN useradd --create-home --uid 10002 ws
USER ws

ENTRYPOINT ["python", "gate.py"]
