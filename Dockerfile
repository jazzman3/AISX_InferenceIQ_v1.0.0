FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml ./
COPY inferenceiq ./inferenceiq
RUN pip install --no-cache-dir ".[redis]" && useradd --uid 10001 --create-home appuser && mkdir /app/state && chown 10001:10001 /app/state
COPY config/demo.json ./config/demo.json
USER 10001:10001
EXPOSE 8000
CMD ["uvicorn","inferenceiq.api:create_app","--factory","--host","0.0.0.0","--port","8000","--workers","1"]
