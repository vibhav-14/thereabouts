# The whole app in one container: the page, the server and the maps.
#   docker build -t thereabouts .
#   docker run --rm -p 8000:8000 --env-file .env thereabouts

FROM node:24-slim AS page
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.11.25 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never PYTHONUNBUFFERED=1 PATH=/app/.venv/bin:$PATH
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src/ src/
COPY data/ data/
RUN uv sync --frozen --no-dev
COPY --from=page /web/dist web/dist
USER nobody
# The host picks the port
CMD ["sh", "-c", "exec uvicorn thereabouts.server:app --host 0.0.0.0 --port ${PORT:-8000}"]
