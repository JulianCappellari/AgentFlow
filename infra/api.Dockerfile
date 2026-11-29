FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app/apps/api
WORKDIR /app
COPY apps/api/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir --require-hashes -r /tmp/requirements.txt
COPY apps/api/agentflow apps/api/agentflow
COPY apps/worker apps/worker
COPY scripts/migrate.py scripts/migrate.py
COPY migrations migrations
COPY prompts prompts
RUN useradd --system --uid 10001 agentflow
USER agentflow
