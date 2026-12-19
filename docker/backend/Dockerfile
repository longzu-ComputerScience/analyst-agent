FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 LANGSMITH_TRACING=false PROJECT_ROOT=/app
COPY db-tools/ db-tools/
COPY backend/ backend/
RUN pip install --no-cache-dir ./db-tools ./backend
COPY policies/ policies/
COPY skills/ skills/
RUN useradd --create-home app && mkdir -p /app/_local/protected/uc07 && chown -R app:app /app/_local
USER app
EXPOSE 8000
CMD ["uvicorn", "analytics_backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
