# Backend image: Python 3.12 + uv, non-root user, no build tools in the final layer.
FROM python:3.15-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
# Dependencies first (cached layer), then the code.
COPY pyproject.toml uv.lock ./
ARG EXTRAS=""
RUN uv sync --frozen --no-dev --no-install-project ${EXTRAS}
COPY alembic.ini ./
COPY src ./src
RUN uv sync --frozen --no-dev ${EXTRAS}

FROM python:3.15-slim
RUN useradd --create-home --uid 10001 app
WORKDIR /app
COPY --from=build --chown=app:app /app /app
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 HUNTER_ENV=production
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:' + __import__('os').environ.get('PORT', '8000') + '/api/healthz').status == 200 else 1)"
CMD ["sh", "-c", "hunter-ai migrate && hunter-ai serve --host 0.0.0.0"]
