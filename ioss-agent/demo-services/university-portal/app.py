"""
University Portal - Main student portal service.
Calls the payment-service for tuition payments.
When payment-service fails, this service logs errors.
"""
import os
import random
import logging
import requests
from flask import Flask, jsonify, request, render_template_string

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
from opentelemetry.sdk._logs.export import SimpleLogRecordProcessor
from opentelemetry.exporter.otlp.proto.grpc._log_exporter import OTLPLogExporter
from opentelemetry.instrumentation.flask import FlaskInstrumentor
from opentelemetry.instrumentation.requests import RequestsInstrumentor

app = Flask(__name__)

# --- OpenTelemetry Setup ---
SERVICE_NAME = "university-portal"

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

# Instrument Flask and Requests
FlaskInstrumentor().instrument_app(app)
RequestsInstrumentor().instrument()

# --- Configuration ---
PAYMENT_SERVICE_URL = os.getenv("PAYMENT_SERVICE_URL", "http://payment-service:8080")


@app.route("/health")
def health():
    """Health check endpoint."""
    return jsonify({"status": "healthy", "service": SERVICE_NAME})


@app.route("/")
def home():
    """Home page."""
    logger.info("Student accessed university portal home page")
    return render_template_string("""
    <html>
    <head><title>University Portal</title></head>
    <body>
        <h1>🎓 University Student Portal</h1>
        <ul>
            <li><a href="/pay-tuition?student_id=STU001&amount=5000">Pay Tuition ($5000)</a></li>
            <li><a href="/pay-tuition?student_id=STU002&amount=7500">Pay Tuition ($7500)</a></li>
            <li><a href="/check-balance?student_id=STU001">Check Balance</a></li>
        </ul>
    </body>
    </html>
    """)


@app.route("/pay-tuition")
def pay_tuition():
    """
    Handle tuition payment by calling the payment service.
    This is where errors from payment-service propagate.
    """
    with tracer.start_as_current_span("pay-tuition-flow") as span:
        student_id = request.args.get("student_id", f"STU{random.randint(1000, 9999)}")
        amount = float(request.args.get("amount", random.uniform(1000, 10000)))
        
        logger.info(f"Student {student_id} initiating tuition payment of ${amount:.2f}")
        span.set_attribute("student_id", student_id)
        span.set_attribute("amount", amount)
        
        try:
            # Call payment service
            logger.info(f"Calling payment-service for student {student_id}")
            
            response = requests.post(
                f"{PAYMENT_SERVICE_URL}/api/v1/process-payment",
                json={"student_id": student_id, "amount": amount},
                timeout=10
            )
            
            if response.status_code != 200:
                # Payment service returned an error
                error_data = response.json()
                error_type = error_data.get("error", "UnknownError")
                error_message = error_data.get("message", "Payment failed")
                
                # Log the error with context
                logger.error(f"Payment failed for student {student_id}: {error_type}")
                logger.error(f"Downstream error from payment-service: {error_message}")
                logger.error(f"Student {student_id} unable to complete tuition payment - amount: ${amount:.2f}")
                logger.warning(f"Retry recommended for student {student_id} payment")
                
                span.set_attribute("error", True)
                span.set_attribute("error.type", error_type)
                span.set_attribute("downstream.service", "payment-service")
                
                return jsonify({
                    "success": False,
                    "message": f"Payment processing failed: {error_message}",
                    "student_id": student_id,
                    "error_code": error_type
                }), 502  # Bad Gateway - downstream service error
            
            # Success
            result = response.json()
            logger.info(f"Payment successful for student {student_id}, transaction: {result.get('transaction_id')}")
            
            return jsonify({
                "success": True,
                "message": "Tuition payment processed successfully",
                "student_id": student_id,
                "amount": amount,
                "transaction_id": result.get("transaction_id")
            })
            
        except requests.exceptions.Timeout:
            logger.error(f"Payment service timeout for student {student_id}")
            logger.error(f"Failed to process tuition payment - service unavailable")
            return jsonify({
                "success": False,
                "message": "Payment service is not responding",
                "student_id": student_id
            }), 504
            
        except requests.exceptions.ConnectionError as e:
            logger.error(f"Cannot connect to payment-service: {e}")
            logger.error(f"Payment service connection failed for student {student_id}")
            return jsonify({
                "success": False,
                "message": "Payment service is unavailable",
                "student_id": student_id
            }), 503


@app.route("/check-balance")
def check_balance():
    """Check student account balance via payment service."""
    with tracer.start_as_current_span("check-balance-flow"):
        student_id = request.args.get("student_id", "unknown")
        logger.info(f"Checking balance for student {student_id}")
        
        try:
            response = requests.get(
                f"{PAYMENT_SERVICE_URL}/api/v1/check-balance",
                params={"student_id": student_id},
                timeout=5
            )
            
            if response.status_code != 200:
                logger.error(f"Failed to retrieve balance for student {student_id}")
                return jsonify({"error": "Could not retrieve balance"}), 502
            
            return response.json()
            
        except Exception as e:
            logger.error(f"Balance check failed for student {student_id}: {e}")
            return jsonify({"error": str(e)}), 500


@app.route("/simulate-traffic")
def simulate_traffic():
    """Generate simulated traffic to trigger errors."""
    with tracer.start_as_current_span("simulate-traffic"):
        count = int(request.args.get("count", 10))
        results = {"success": 0, "failed": 0}
        
        logger.info(f"Simulating {count} payment requests")
        
        for i in range(count):
            student_id = f"STU{random.randint(1000, 9999)}"
            amount = random.uniform(1000, 15000)
            
            try:
                response = requests.post(
                    f"{PAYMENT_SERVICE_URL}/api/v1/process-payment",
                    json={"student_id": student_id, "amount": amount},
                    timeout=10
                )
                
                if response.status_code == 200:
                    results["success"] += 1
                else:
                    results["failed"] += 1
                    error_data = response.json()
                    logger.error(f"Simulated payment {i+1}/{count} failed: {error_data.get('error')}")
                    
            except Exception as e:
                results["failed"] += 1
                logger.error(f"Simulated payment {i+1}/{count} exception: {e}")
        
        logger.info(f"Traffic simulation complete: {results['success']} success, {results['failed']} failed")
        return jsonify(results)


if __name__ == "__main__":
    logger.info(f"Starting {SERVICE_NAME} on port 8080")
    logger.info(f"Payment service URL: {PAYMENT_SERVICE_URL}")
    app.run(host="0.0.0.0", port=8080)

