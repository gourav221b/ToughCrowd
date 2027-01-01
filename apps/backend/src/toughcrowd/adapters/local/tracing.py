"""Traces that follow one turn across processes.

`start(name, carrier)` continues the trace named in a message, and `carry()`
gives the values to put into the next one. With TRACING=off this does nothing.
"""
from __future__ import annotations

import json
import logging
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from opentelemetry import propagate, trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter, SpanExporter


def set_up(mode: str, endpoint: str, process: str) -> None:
    if mode == "off":
        return
    exporter: SpanExporter
    if mode == "otlp":
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        exporter = OTLPSpanExporter(endpoint=endpoint)
    else:
        exporter = ConsoleSpanExporter()
    provider = TracerProvider(resource=Resource.create({"service.name": f"toughcrowd-{process}"}))
    provider.add_span_processor(BatchSpanProcessor(exporter))
    trace.set_tracer_provider(provider)


@contextmanager
def start(name: str, carrier: dict[str, str] | None = None, **attributes: str | int) -> Iterator[None]:
    context = propagate.extract(carrier) if carrier else None
    with trace.get_tracer("toughcrowd").start_as_current_span(name, context=context, attributes=attributes):
        yield


def carry() -> dict[str, str]:
    carrier: dict[str, str] = {}
    propagate.inject(carrier)
    return carrier


class JsonLines(logging.Formatter):
    """One JSON object per line. Only the fields we name are written, so a
    request body or a key cannot slip into the logs through an object."""

    def format(self, record: logging.LogRecord) -> str:
        line: dict[str, Any] = {
            "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(record.created)),
            "level": record.levelname.lower(),
            "message": record.getMessage(),
        }
        for name in ("process_name", "run_id", "conversation_id", "count"):
            if name in record.__dict__:
                line[name] = record.__dict__[name]
        if record.exc_info and record.exc_info[0]:
            line["error"] = record.exc_info[0].__name__
            line["where"] = self.formatException(record.exc_info).splitlines()[-3:]
        return json.dumps(line, ensure_ascii=False)


def log_as_json() -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonLines())
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    logging.getLogger("httpx").setLevel(logging.WARNING)  # it logs full URLs
    logging.getLogger("aiokafka").setLevel(logging.WARNING)
