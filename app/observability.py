import json
import os
import sys
import time
import traceback

from fastapi import FastAPI, Request
from loguru import logger
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter
from prometheus_fastapi_instrumentator import Instrumentator

SKIP = ("/healthz", "/ready", "/metrics")


def _json_sink(message):
    """Ecrit chaque log comme une ligne JSON plate sur stdout."""
    record = message.record
    entry = {
        "timestamp": record["time"].isoformat(),
        "level": record["level"].name,
        "message": record["message"],
        **record["extra"],
    }
    exc = record["exception"]
    if exc:
        entry["exception"] = f"{exc.type.__name__}: {exc.value}"
        entry["traceback"] = "".join(
            traceback.format_exception(exc.type, exc.value, exc.traceback)
        )
    sys.stdout.write(json.dumps(entry, default=str) + "\n")
    sys.stdout.flush()


def setup_logging():
    """Logs JSON structurés sur stdout (sans valeurs de variables dans les erreurs)."""
    logger.remove()
    logger.add(_json_sink, level="INFO", backtrace=False, diagnose=False)


def setup_tracing():
    """Traces OpenTelemetry.

    - Jaeger (OTLP HTTP) si OTEL_EXPORTER_OTLP_ENDPOINT est défini
      (l'exporter ajoute lui-même /v1/traces).
    - Console seulement si OTEL_CONSOLE_TRACES=1 (pour ne pas polluer les logs JSON).
    - Le nom du service vient de OTEL_SERVICE_NAME (défaut : url-slice).
    """
    resource = Resource.create(
        {"service.name": os.getenv("OTEL_SERVICE_NAME", "url-slice")}
    )
    provider = TracerProvider(resource=resource)

    if os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"):
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))

    if os.getenv("OTEL_CONSOLE_TRACES") == "1":
        provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))

    trace.set_tracer_provider(provider)


def _request_fields(request: Request, status: int, start: float) -> dict:
    ctx = trace.get_current_span().get_span_context()
    return {
        "method": request.method,
        "path": request.url.path,
        "status": status,
        "duration_ms": round((time.perf_counter() - start) * 1000, 2),
        "trace_id": format(ctx.trace_id, "032x"),
    }


def setup_observability(app: FastAPI):
    """À appeler une fois, juste après la création de l'app."""
    setup_logging()
    setup_tracing()

    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        start = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            # Les erreurs non gérées sont toujours loguées (statut 500)
            logger.bind(**_request_fields(request, 500, start)).exception(
                "unhandled error"
            )
            raise
        if request.url.path not in SKIP:
            status = response.status_code
            level = "ERROR" if status >= 500 else "WARNING" if status >= 400 else "INFO"
            logger.bind(**_request_fields(request, status, start)).log(level, "request")
        return response

    FastAPIInstrumentor.instrument_app(app, excluded_urls="healthz,ready,metrics")
    Instrumentator(excluded_handlers=list(SKIP)).instrument(app).expose(
        app, include_in_schema=False
    )