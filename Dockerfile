# OnkoKKDS yayın imajı. Çalıştırma ve yayın adımları: docs/YAYIN.md
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    OKKDS_ENVIRONMENT=prod \
    OKKDS_DATABASE_URL=sqlite:////data/onkokkds.db

WORKDIR /app

COPY requirements.txt requirements-analiz.txt ./
# BT yükleme ve analiz (pydicom, highdicom, numpy, scipy) yayın imajında da gerekir.
RUN pip install -r requirements.txt -r requirements-analiz.txt

COPY pyproject.toml ./
COPY src ./src
RUN pip install . && mkdir -p /data

EXPOSE 8000

# Proxy arkasında gerçek istemci IP'sini okumak için --proxy-headers gerekir.
# Hız sınırı IP'ye göre çalıştığı için bu ayar olmadan herkes tek IP gibi görünür.
CMD ["sh", "-c", "exec uvicorn onkokkds.asgi:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
