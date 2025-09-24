# app/main.py
import os
import time
import random
import logging
from fastapi import FastAPI, Response, Request
from starlette.responses import PlainTextResponse
from prometheus_client import Histogram, Counter, generate_latest, CONTENT_TYPE_LATEST
from prometheus_client import CollectorRegistry, multiprocess

# OpenTelemetry
from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("payment-service")

app = FastAPI(title="payment-demo")

# Prometheus metrics
REQUEST_TIME = Histogram(
    "payment_request_duration_seconds",
    "Duración de las solicitudes de pago",
    ["route", "method"],
    buckets=(0.005, 0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 5)
)
REQUEST_COUNT = Counter("payment_requests_total", "Conteo de solicitudes de pago", ["route", "code", "method"])

# OpenTelemetry setup: env OTEL_EXPORTER_OTLP_ENDPOINT, example:
# OTEL_EXPORTER_OTLP_ENDPOINT=http://otel-collector.monitoring.svc.cluster.local:4317
otel_endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
resource = Resource.create({"service.name": "payment-service"})
tracer_provider = TracerProvider(resource=resource)
otlp_exporter = OTLPSpanExporter(endpoint=otel_endpoint, insecure=True)
tracer_provider.add_span_processor(BatchSpanProcessor(otlp_exporter))
trace.set_tracer_provider(tracer_provider)

# Instrument FastAPI
FastAPIInstrumentor().instrument_app(app, tracer_provider=tracer_provider)

@app.get("/health")
def health():
    return {"status": "ok"}

@app.get("/pay")
def pay(delay: int = 50, fail: int = 2, response: Response = None, request: Request = None):
    """
    delay: ms
    fail: probabilidad de fallo en porcentaje (1-100)
    """
    start = time.time()
    status_code = 200
    try:
        # Simula latencia
        time.sleep(delay / 1000.0)
        if random.randint(1, 100) <= fail:
            status_code = 500
            response.status_code = 500
            logger.error(f"pay txn={int((time.time()-start)*1000)}ms code=500 err=payment_error")
            return {"status": "payment_error"}
        logger.info(f"pay txn={int((time.time()-start)*1000)}ms code=200")
        return {"status": "payment_ok"}
    finally:
        duration = time.time() - start
        REQUEST_TIME.labels("/pay", "GET").observe(duration)
        REQUEST_COUNT.labels("/pay", str(status_code), "GET").inc()

@app.get("/metrics")
def metrics():
    return PlainTextResponse(generate_latest(), media_type=CONTENT_TYPE_LATEST)