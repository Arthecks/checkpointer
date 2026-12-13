"""Read one existing Claude Code OTLP/JSON metrics export, without a collector."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, localcontext

from ..models import valid_number
from .common import Capture, InputError, mapping

TOKEN = "claude_code.token.usage"
COST = "claude_code.cost.usage"
TYPES = {"input": "input", "output": "output", "cacheRead": "cache_read",
         "cacheCreation": "cache_creation"}
SURFACES = {"claude-vscode": "vscode", "claude-desktop": "desktop",
            "claude-desktop-3p": "desktop"}
TEMPORALITY = {1: "delta", 2: "cumulative"}


def _items(obj, name):
    items = mapping(obj).get(name, [])
    if not isinstance(items, list):
        raise InputError("invalid_metrics")
    return items


def _labels(obj):
    labels = {}
    for attr in _items(obj, "attributes"):
        key = mapping(attr).get("key")
        if not isinstance(key, str) or key in labels:
            raise InputError("invalid_attribute")
        if key in ("service.name", "app.entrypoint", "session.id", "model", "type"):
            value = mapping(attr.get("value")).get("stringValue")
            if not isinstance(value, str) or not value.strip():
                raise InputError("invalid_attribute")
            labels[key] = value
    return labels


def _integer(value):
    if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) <= 20:
        value = int(value)
    if type(value) is not int or not 0 <= value < 2**64:
        raise InputError("invalid_metric_integer")
    return value


def _point(point, name):
    if point.get("flags", 0) != 0 or ("asInt" in point) == ("asDouble" in point):
        raise InputError("invalid_metric_point")
    value = _integer(point["asInt"]) if "asInt" in point else point["asDouble"]
    if not valid_number(value) or not 0 <= value < 2**63:
        raise InputError("invalid_metric_value")
    if name == TOKEN:
        if int(value) != value:
            raise InputError("invalid_token_count")
        return int(value)
    if Decimal(value).as_tuple().exponent < -30:
        raise InputError("invalid_cost")
    return Decimal(value)


def parse(data, *, simulation):
    """Accept one collection interval and one surface/session. Never sum exports."""
    resources = _items(data, "resourceMetrics")
    if len(resources) != 1 or set(data) != {"resourceMetrics"}:
        raise InputError("expected_one_metrics_resource")
    resource = resources[0]
    service = _labels(mapping(resource).get("resource")).get("service.name")
    if service not in ("claude-code", "claude-code-desktop"):
        raise InputError("unsupported_service")
    totals, seen = {}, set()
    identity = None
    for scope in _items(resource, "scopeMetrics"):
        for metric in _items(scope, "metrics"):
            name = mapping(metric).get("name")
            if name not in (TOKEN, COST):
                continue
            counter = mapping(metric.get("sum"))
            mode = TEMPORALITY.get(_integer(counter.get("aggregationTemporality")))
            if not mode or counter.get("isMonotonic") is not True:
                raise InputError("unsupported_counter")
            for point in _items(counter, "dataPoints"):
                labels = _labels(point)
                entry = labels.get("app.entrypoint")
                if entry is None and service == "claude-code-desktop":
                    entry = "claude-desktop"
                if entry not in SURFACES or not labels.get("session.id"):
                    raise InputError("missing_session_or_surface")
                if service == "claude-code-desktop" and SURFACES[entry] != "desktop":
                    raise InputError("conflicting_surface")
                start = _integer(point.get("startTimeUnixNano"))
                end = _integer(point.get("timeUnixNano"))
                if not 0 < start <= end:
                    raise InputError("invalid_metric_time")
                current = (entry, labels["session.id"], mode, start, end)
                if identity is not None and identity != current:
                    raise InputError("mixed_metric_scope")
                identity = current
                kind = TYPES.get(labels.get("type")) if name == TOKEN else "estimate"
                series = (kind, labels.get("model"))
                if not kind or series in seen:
                    raise InputError("ambiguous_metric_series")
                seen.add(series)
                value = _point(point, name)
                with localcontext() as context:
                    context.prec = 64
                    totals[kind] = totals.get(kind, 0) + value
    if not totals:
        raise InputError("no_usage_metrics")
    observed = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(microseconds=end // 1000)
    capture = Capture("claude", "simulation" if simulation else "imported", observed)
    for kind, value in totals.items():
        metric = "estimated_cost" if kind == "estimate" else "tokens"
        capture.add("otel-" + SURFACES[entry], metric, "collection", mode, kind, value)
    return capture
