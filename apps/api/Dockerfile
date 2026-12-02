FROM python:3.12-slim
WORKDIR /app
COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /usr/local/bin/uv
COPY apps/api/pyproject.toml apps/api/uv.lock ./
RUN uv sync --frozen --no-dev
ENV PATH="/app/.venv/bin:$PATH"
COPY apps/api/ ./
RUN useradd --create-home app && mkdir -p .data && chown -R app:app /app
USER app
EXPOSE 8000
CMD ["uvicorn", "interviewops.main:app", "--host", "0.0.0.0", "--port", "8000"]
