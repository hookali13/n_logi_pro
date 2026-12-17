FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    N_LOGI_PRO_DB_PATH=/app/data/n_logi_pro.db

COPY pyproject.toml ./
COPY src/ ./src/

RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -e . --no-deps \
    && pip install --no-cache-dir "pydantic>=2" "sqlalchemy>=2" "typer" "fastapi" "uvicorn[standard]"

EXPOSE 8000
CMD ["uvicorn", "n_logi_pro.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
