FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    AGENT_PROVIDER=anthropic AGENT_MODE=llm PORT=8080

WORKDIR /app
COPY pyproject.toml README.md ./
COPY billing_dispute_agent ./billing_dispute_agent
COPY web ./web
COPY evals ./evals
RUN pip install --no-cache-dir ".[web,llm]"

# ANTHROPIC_API_KEY is supplied at runtime (e.g. Render environment) - never baked into the image
EXPOSE 8080
CMD ["sh", "-c", "uvicorn web.server:app --host 0.0.0.0 --port ${PORT}"]
