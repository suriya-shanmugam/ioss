FROM python:3.11-slim

WORKDIR /app

# Copy shared requirements
COPY requirements.txt /app/
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY university-portal/app.py /app/

# Environment variables
ENV PYTHONUNBUFFERED=1
ENV OTEL_EXPORTER_OTLP_ENDPOINT=http://otel-collector-opentelemetry-collector.default.svc.cluster.local:4317
ENV OTEL_EXPORTER_OTLP_INSECURE=true
ENV PAYMENT_SERVICE_URL=http://payment-service:8080

EXPOSE 8080

CMD ["python", "app.py"]

