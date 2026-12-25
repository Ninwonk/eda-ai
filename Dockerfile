# EDA demo: simulator, diagnostics UI and shared MCP service in one container.
# Usage: docs/13-docker-demo.md
ARG BASE_IMAGE=python:3.14-slim
FROM ${BASE_IMAGE}

ARG PIP_INDEX_URL=https://pypi.org/simple

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy

WORKDIR /app

# Dependencies first, so a code change does not reinstall them.
COPY pyproject.toml uv.lock ./
RUN pip install --no-cache-dir --index-url "${PIP_INDEX_URL}" uv \
    && uv sync --frozen --no-dev --no-cache

COPY . .

RUN useradd --create-home --uid 10001 eda
USER eda

EXPOSE 51080 53100

# /health answers only after the simulator, session and default plan are up.
HEALTHCHECK --interval=15s --timeout=5s --start-period=40s --retries=3 \
    CMD ["/app/.venv/bin/python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:53100/health', timeout=3)"]

CMD ["/app/.venv/bin/python", "demo_server.py"]
