import json
import unittest
from datetime import datetime, timedelta, timezone

from checkpointer_guard.ai.adapters.claude import parse
from checkpointer_guard.ai.adapters.common import InputError
from checkpointer_guard.ai.models import Thresholds
from checkpointer_guard.ai.report import report


def attributes(**values):
    return [{"key": k, "value": {"stringValue": v}} for k, v in values.items()]


def export(entry="claude-vscode", service="claude-code"):
    def metric(name, number, **extra):
        labels = {"session.id": "sensitive-session", "app.entrypoint": entry, **extra}
        point = {"attributes": attributes(**labels), "timeUnixNano": "1767225600000000000",
                 "startTimeUnixNano": "1767225540000000000", **number}
        return {"name": "claude_code." + name + ".usage",
                "sum": {"aggregationTemporality": 1, "isMonotonic": True, "dataPoints": [point]}}
    return {"resourceMetrics": [{
        "resource": {"attributes": attributes(**{"service.name": service})},
        "scopeMetrics": [{"metrics": [metric("token", {"asInt": "42"}, type="input"),
                                      metric("cost", {"asDouble": 0.001})]}]}]}


class ClaudeMetrics(unittest.TestCase):
    def test_surfaces_redaction_and_age(self):
        for entry, service, source in (("claude-desktop", "claude-code-desktop", "desktop"),
                                       ("claude-vscode", "claude-code", "vscode")):
            capture = parse(json.dumps(export(entry, service)).encode(), simulation=True)
            result = report(capture, now=datetime(2026, 1, 1, 1, tzinfo=timezone.utc),
                            max_age=timedelta(minutes=5), thresholds=Thresholds())
            first, cost = result["observations"]
            self.assertEqual(first["source"], "simulation/otel-" + source)
            self.assertEqual(first["state"], "stale")
            self.assertEqual(first["value"], 42)
            self.assertEqual(cost["value"], "0.001")
            self.assertEqual(result["quota_state"], "unknown")
            self.assertNotIn("sensitive-session", repr(capture) + repr(result))

    def test_invalid_or_mixed_metrics_are_rejected(self):
        for case in ("duplicate", "mixed_session", "mixed_time", "bad_number", "no_surface",
                     "other_service", "no_session", "fractional", "mixed_telemetry"):
            with self.subTest(case=case), self.assertRaises(InputError):
                data = export()
                resource = data["resourceMetrics"][0]
                points = resource["scopeMetrics"][0]["metrics"][0]["sum"]["dataPoints"]
                point = points[0]
                if case == "duplicate":
                    points.append(point)
                elif case == "mixed_session":
                    point["attributes"][0]["value"]["stringValue"] = "different"
                elif case == "mixed_time":
                    point["timeUnixNano"] = "1767225600000000001"
                elif case == "bad_number":
                    point["asInt"] = True
                elif case == "no_surface":
                    point["attributes"].pop(1)
                elif case == "other_service":
                    resource["resource"] = {}
                elif case == "no_session":
                    point["attributes"].pop(0)
                elif case == "fractional":
                    point.pop("asInt")
                    point["asDouble"] = 3.5
                else:
                    data["resourceLogs"] = []
                parse(json.dumps(data).encode(), simulation=True)
