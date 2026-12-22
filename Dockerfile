FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.17 /uv /bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY pyproject.toml uv.lock README.md LICENSE ./
COPY src ./src
RUN uv sync --locked --no-dev

RUN useradd --system --no-create-home app
USER app
ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 8000
# The server reads the port from the PORT variable that the host gives.
CMD ["mumbai-local-mcp", "--transport", "http", "--host", "0.0.0.0"]
