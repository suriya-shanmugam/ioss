"""
Payment Service - Simulates tuition payment processing.
This service intentionally throws errors to demonstrate the alert scenario.
"""
import os
import random
import logging
import time
from flask import Flask, jsonify, request

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
from opentelemetry.sdk._logs.export import SimpleLogRecordProcessor
from opentelemetry.exporter.otlp.proto.grpc._log_exporter import OTLPLogExporter
from opentelemetry.instrumentation.flask import FlaskInstrumentor

app = Flask(__name__)

# --- OpenTelemetry Setup ---
SERVICE_NAME = "payment-service"

resource = Resource(attributes={
    "service.name": SERVICE_NAME,
})

# Tracing
trace_provider = TracerProvider(resource=resource)
trace_exporter = OTLPSpanExporter(insecure=True)
trace_provider.add_span_processor(BatchSpanProcessor(trace_exporter))
trace.set_tracer_provider(trace_provider)
tracer = trace.get_tracer(__name__)

# Logging
logger_provider = LoggerProvider(resource=resource)
log_exporter = OTLPLogExporter(insecure=True)
logger_provider.add_log_record_processor(SimpleLogRecordProcessor(log_exporter))

handler = LoggingHandler(level=logging.INFO, logger_provider=logger_provider)
root_logger = logging.getLogger()
root_logger.addHandler(handler)
root_logger.setLevel(logging.INFO)

logger = logging.getLogger(__name__)

# Instrument Flask
FlaskInstrumentor().instrument_app(app)

# --- Simulated Error Conditions ---
# Set these via environment variables to control error behavior
ERROR_RATE = float(os.getenv("ERROR_RATE", "0.7"))  # 70% error rate by default
DB_CONNECTION_FAIL = os.getenv("DB_CONNECTION_FAIL", "true").lower() == "true"


@app.route("/health")
def health():
    """Health check endpoint."""
    return jsonify({"status": "healthy", "service": SERVICE_NAME})


@app.route("/api/v1/process-payment", methods=["POST"])
def process_payment():
    """
    Process a tuition payment.
    This endpoint intentionally fails to simulate database issues.
    """
    with tracer.start_as_current_span("process-payment") as span:
        data = request.get_json() or {}
        student_id = data.get("student_id", "unknown")
        amount = data.get("amount", 0)
        
        logger.info(f"Payment request received for student {student_id}, amount: ${amount}")
        span.set_attribute("student_id", student_id)
        span.set_attribute("amount", amount)
        
        # Simulate processing delay
        time.sleep(random.uniform(0.1, 0.3))
        
        # Simulate database connection failure
        if DB_CONNECTION_FAIL and random.random() < ERROR_RATE:
            error_type = random.choice([
                "DatabaseConnectionError",
                "ConnectionPoolExhausted", 
                "QueryTimeoutError",
                "TransactionDeadlock"
            ])
            
            error_messages = {
                "DatabaseConnectionError": f"Failed to connect to payment database: Connection refused (host=payment-db.prod, port=5432)",
                "ConnectionPoolExhausted": f"Connection pool exhausted: max_connections=100, active=100, waiting=47",
                "QueryTimeoutError": f"Query timeout after 30s: INSERT INTO transactions (student_id, amount) VALUES ('{student_id}', {amount})",
                "TransactionDeadlock": f"Deadlock detected while processing payment for student {student_id}"
            }
            
            error_msg = error_messages[error_type]
            
            logger.error(f"Payment processing failed: {error_type}")
            logger.error(f"Error details: {error_msg}")
            logger.error(f"Stack trace: {error_type} at PaymentProcessor.processTransaction(PaymentProcessor.java:142)")
            
            span.set_attribute("error", True)
            span.set_attribute("error.type", error_type)
            
            return jsonify({
                "success": False,
                "error": error_type,
                "message": error_msg,
                "student_id": student_id
            }), 500
        
        # Success case
        logger.info(f"Payment processed successfully for student {student_id}")
        return jsonify({
            "success": True,
            "transaction_id": f"TXN-{random.randint(100000, 999999)}",
            "student_id": student_id,
            "amount": amount
        })


@app.route("/api/v1/check-balance", methods=["GET"])
def check_balance():
    """Check student account balance."""
    with tracer.start_as_current_span("check-balance"):
        student_id = request.args.get("student_id", "unknown")
        logger.info(f"Balance check for student {student_id}")
        
        # Randomly fail
        if random.random() < ERROR_RATE * 0.5:
            logger.error(f"Failed to retrieve balance: Database read timeout for student {student_id}")
            return jsonify({"error": "Database timeout"}), 500
        
        return jsonify({
            "student_id": student_id,
            "balance": random.uniform(1000, 50000),
            "currency": "USD"
        })


if __name__ == "__main__":
    logger.info(f"Starting {SERVICE_NAME} on port 8080")
    logger.info(f"Error rate: {ERROR_RATE * 100}%, DB_CONNECTION_FAIL: {DB_CONNECTION_FAIL}")
    app.run(host="0.0.0.0", port=8080)

