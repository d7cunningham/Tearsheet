FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.12 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never

WORKDIR /app

# Dependencies first, so source changes don't reinstall them.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

RUN useradd --create-home --uid 1000 app && mkdir /storage && chown app /storage
USER app

ENV PATH="/app/.venv/bin:$PATH" TEARSHEET_STORAGE_DIR=/storage TEARSHEET_STRATEGIES_DIR=/strategies
# Writable whichever user the container runs as.
ENV HOME=/tmp NUMBA_CACHE_DIR=/tmp/numba
EXPOSE 8000
CMD ["uvicorn", "--factory", "tearsheet.api.app:create_app", "--host", "0.0.0.0", "--port", "8000"]
