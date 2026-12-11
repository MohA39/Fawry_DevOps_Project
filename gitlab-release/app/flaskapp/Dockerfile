FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PROMETHEUS_MULTIPROC_DIR=/tmp/prometheus
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && install -d -o 10001 -g 10001 "$PROMETHEUS_MULTIPROC_DIR"
COPY app.py gunicorn.conf.py ./
COPY templates/ ./templates/
USER 10001:10001
EXPOSE 8000
CMD ["gunicorn", "--config=gunicorn.conf.py", "--bind=0.0.0.0:8000", "--workers=2", "--access-logfile=-", "app:app"]
