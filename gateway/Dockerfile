FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY pyproject.toml ./
COPY veypay ./veypay
RUN pip install . && useradd --system --uid 10001 veypay && mkdir /data && chown veypay /data
USER veypay
ENV VEYPAY_DB_PATH=/data/veypay.sqlite3
VOLUME /data
EXPOSE 8080
HEALTHCHECK CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8080/api/v1/health')"
CMD ["veypay", "serve", "--host", "0.0.0.0", "--port", "8080"]
