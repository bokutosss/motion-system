FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    SIGNWISE_MODEL_PATH=/app/fsl_alphabet_model.joblib \
    SIGNWISE_DATA_PATH=/tmp/fsl_alphabet_samples_v2.csv

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libgl1 \
        libglib2.0-0 \
        libgomp1 \
        libsm6 \
        libxext6 \
        libxrender1 \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md requirements-render.txt ./
COPY create_super_admin.py ./
COPY src ./src
COPY migrations ./migrations
COPY fsl_alphabet_model.joblib ./

RUN pip install --no-cache-dir -r requirements-render.txt

CMD ["sh", "-c", "flask --app sign_language_recognition.production db upgrade && flask --app sign_language_recognition.production seed-content && exec gunicorn --bind 0.0.0.0:${PORT:-10000} --workers 1 --threads 4 --timeout 120 sign_language_recognition.production:app"]
