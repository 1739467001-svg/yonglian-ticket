FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 DATA_DIR=/app/data DEMO=0
WORKDIR /app
COPY requirements.txt ./
COPY wheels/ /wheels/
RUN if [ -f /wheels/SHA256SUMS ]; then (cd /wheels && sha256sum -c SHA256SUMS) && pip install --no-cache-dir --no-index --find-links=/wheels -r requirements.txt; else pip install --no-cache-dir -r requirements.txt; fi \
    && mkdir -p /app/data && chown 10001:10001 /app/data
COPY app.py reports.py imports.py workflow.py catalog.example.json ./
COPY web/ web/
USER 10001:10001
EXPOSE 8317
HEALTHCHECK --interval=25s --timeout=5s --start-period=10s --retries=3 CMD ["python","-c","import urllib.request; urllib.request.urlopen('http://127.0.0.1:8317/api/session',timeout=3).read()"]
CMD ["gunicorn","--bind","0.0.0.0:8317","--workers","2","--threads","3","--timeout","90","app:app"]
