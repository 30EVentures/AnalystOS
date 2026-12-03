"""Slice 139 - the OpenAPI 3.1 description of /api/v2 matches what the API serves.

Real responses (catalog, preflight, a hire in both modes, each kind of error) are checked
against the document's own schemas by a small validator for the subset of JSON Schema it uses,
so the description cannot drift from the API. Every model call is a ReplayClient."""

import base64
import json
import os
import re
import unittest
from pathlib import Path
from unittest.mock import patch

from analystos.api_v2 import blueprint as v2
from analystos.api_v2 import receipt as receipts
from analystos.api_v2.openapi import build_openapi
from analystos.packs.replay import ReplayClient
from api.analyze import app
from tests.isolation import reset_rate_limits
from tests.test_api_v2 import CLIENT, CODE, RESPONSE, body

ROOT = Path(__file__).resolve().parents[1]
SPEC = build_openapi(v2.MAX_BODY_BYTES)
BAD = dict(RESPONSE, answer="Churn went up to 7% so do retention.")
_TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}


def problems(schema, value, path="$"):
    """Where ``value`` breaks ``schema`` (the subset build_openapi uses); [] when it fits."""
    if "$ref" in schema:
        schema = SPEC["components"]["schemas"][schema["$ref"].rsplit("/", 1)[1]]
    out = []
    if "const" in schema and value != schema["const"]:
        return [f"{path}: {value!r} is not {schema['const']!r}"]
    if "enum" in schema and value not in schema["enum"]:
        return [f"{path}: {value!r} not in {schema['enum']}"]
    if "type" in schema:
        kinds = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        ok = any((k == "integer" and isinstance(value, int) and not isinstance(value, bool))
                 or (k in _TYPES and isinstance(value, _TYPES[k])) for k in kinds)
        if not ok:
            return [f"{path}: {type(value).__name__} is not {kinds}"]
    if value is None:
        return out
    if isinstance(value, int) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            out.append(f"{path}: below {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            out.append(f"{path}: above {schema['maximum']}")
    if isinstance(value, str) and "maxLength" in schema and len(value) > schema["maxLength"]:
        out.append(f"{path}: longer than {schema['maxLength']}")
    if isinstance(value, str) and "pattern" in schema and not re.search(schema["pattern"], value):
        out.append(f"{path}: {value!r} does not match {schema['pattern']}")
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                out.append(f"{path}: missing {key}")
        props = schema.get("properties", {})
        for key, item in value.items():
            if key in props:
                out += problems(props[key], item, f"{path}.{key}")
            elif schema.get("additionalProperties") is False:
                out.append(f"{path}: unexpected {key}")
            elif isinstance(schema.get("additionalProperties"), dict):
                out += problems(schema["additionalProperties"], item, f"{path}.{key}")
    if isinstance(value, list) and "items" in schema:
        for i, item in enumerate(value):
            out += problems(schema["items"], item, f"{path}[{i}]")
    return out


def response_schema(path, method, status, media="application/json"):
    return SPEC["paths"][path][method]["responses"][str(status)]["content"][media]["schema"]


class OpenApiDocumentTest(unittest.TestCase):
    def test_every_route_and_method_is_documented_and_nothing_else(self):
        documented = {(p, m.upper()) for p, item in SPEC["paths"].items() for m in item}
        served = set()
        for rule in app.url_map.iter_rules():
            if str(rule).startswith("/api/v2"):
                for m in rule.methods - {"HEAD", "OPTIONS"}:
                    served.add((re.sub(r"<(?:\w+:)?(\w+)>", r"{\1}", str(rule)), m))
        # Vercel lands GET /api/v2/engagements/drafts/{draft_id} on the engagements function as
        # GET /api/v2/engagements?draft= (Slice 151): an entry point, not an operation of its own.
        vercel = json.loads((ROOT / "vercel.json").read_text(encoding="utf-8"))
        self.assertIn("/api/v2/engagements?draft=:id", {r["destination"] for r in vercel["rewrites"]})
        served.discard(("/api/v2/engagements", "GET"))
        self.assertEqual(served - documented, set(), "routes with no OpenAPI entry")
        self.assertEqual(documented - served, set(), "OpenAPI entries with no route")

    def test_it_is_self_consistent(self):
        self.assertTrue(SPEC["openapi"].startswith("3.1"))
        text = json.dumps(SPEC)
        for ref in set(re.findall(r'"\$ref": "#/components/schemas/(\w+)"', text)):
            self.assertIn(ref, SPEC["components"]["schemas"])
        ids = [op["operationId"] for item in SPEC["paths"].values() for op in item.values()]
        self.assertEqual(len(ids), len(set(ids)))

    def test_its_limits_are_the_codes_limits(self):
        budget = SPEC["components"]["schemas"]["Budget"]["properties"]
        self.assertEqual(budget["max_model_calls"]["maximum"], receipts.LIMITS["max_model_calls"])
        self.assertEqual(budget["max_output_tokens_per_call"]["maximum"], receipts.LIMITS["max_output_tokens_per_call"])
        self.assertEqual(SPEC["x-limits"]["max_body_bytes"], v2.MAX_BODY_BYTES)
        self.assertIn(str(v2.MAX_BODY_BYTES), SPEC["paths"]["/api/v2/engagements"]["post"]["responses"]["413"]["description"])
        self.assertIn("to be determined", SPEC["info"]["description"])

    def test_each_operation_documents_exactly_its_statuses(self):
        expected = {("/api/v2", "get"): {"200", "429"}, ("/api/v2/catalog", "get"): {"200", "429"},
                    ("/api/v2/openapi.json", "get"): {"200", "429"},
                    ("/api/v2/engagements/preflight", "post"): {"200", "400", "413", "429"},
                    ("/api/v2/engagements", "post"): {"200", "202", "400", "401", "413", "422", "429", "500", "502", "503"},
                    ("/api/v2/engagements/drafts/{draft_id}", "get"): {"200", "401", "404", "429", "500", "503"},
                    ("/api/v2/engagements/drafts/{draft_id}/approve", "post"):
                        {"200", "400", "403", "404", "409", "410", "429", "500", "503"},
                    ("/api/v2/engagements/drafts/{draft_id}/run", "post"):
                        {"200", "401", "404", "409", "410", "429", "500", "502", "503"}}
        documented = {(p, m): set(op["responses"]) for p, item in SPEC["paths"].items() for m, op in item.items()}
        self.assertEqual(documented, expected)

    def test_the_validator_catches_drift(self):
        receipt = {"format": "analystos-receipt/1"}
        self.assertTrue(problems({"$ref": "#/components/schemas/Receipt"}, receipt))
        self.assertTrue(problems({"$ref": "#/components/schemas/Budget"}, {"max_model_calls": 3}))
        self.assertTrue(problems({"$ref": "#/components/schemas/Budget"}, {"max_dollars": 1}))
        self.assertTrue(problems({"type": "integer"}, True))
        self.assertTrue(problems({"type": "string", "maxLength": 2}, "abc"))


class OpenApiMatchesResponsesTest(unittest.TestCase):
    def setUp(self):
        patcher = patch.dict(os.environ, {"ANALYSTOS_ACCESS_CODE": CODE})
        patcher.start()
        self.addCleanup(patcher.stop)
        reset_rate_limits(self)
        self.responses = [RESPONSE]
        original = v2.client_factory
        v2.client_factory = lambda: ReplayClient(list(self.responses))
        self.addCleanup(lambda: setattr(v2, "client_factory", original))
        self.http = app.test_client()

    def fits(self, schema, value):
        self.assertEqual(problems(schema, value), [])

    def test_the_served_document_is_this_one(self):
        for path in ("/api/v2/openapi.json", "/api/v2/catalog?view=openapi"):  # the second is where Vercel lands
            with self.subTest(path=path):
                self.assertEqual(self.http.get(path).get_json(), json.loads(json.dumps(SPEC)))

    def test_the_index_fits_and_lists_exactly_the_documented_operations(self):
        index = self.http.get("/api/v2").get_json()
        self.assertEqual(self.http.get("/api/v2/catalog?view=index").get_json(), index)  # where Vercel lands
        self.fits(response_schema("/api/v2", "get", 200), index)
        listed = {(e["path"], e["method"].lower()) for e in index["endpoints"]}
        documented = {(p, m) for p, item in SPEC["paths"].items() for m in item}
        self.assertEqual(listed, documented)
        self.assertEqual(index["limits"]["budget"], receipts.LIMITS)

    def test_the_catalog_fits(self):
        self.fits(response_schema("/api/v2/catalog", "get", 200), self.http.get("/api/v2/catalog").get_json())

    def test_preflight_fits_ready_and_not(self):
        schema = response_schema("/api/v2/engagements/preflight", "post", 200)
        missing = {k: v for k, v in CLIENT["answers"].items() if k != "consulting.success"}
        for payload in (body(), body(answers=missing, budget={"max_model_calls": 3}), body(role="astrologer")):
            with self.subTest(payload=str(payload)[:60]):
                self.fits(schema, self.http.post("/api/v2/engagements/preflight", json=payload).get_json())

    def test_a_hire_fits_in_both_modes(self):
        headers = {"X-Access-Code": CODE}
        doc = self.http.post("/api/v2/engagements?format=json", json=body(), headers=headers).get_json()
        self.fits(response_schema("/api/v2/engagements", "post", 200), doc)
        self.assertIn("deck_base64", doc)  # a deck role still gets the pre-Slice-124 field
        response = self.http.post("/api/v2/engagements", json=body(), headers=headers)
        content = SPEC["paths"]["/api/v2/engagements"]["post"]["responses"]["200"]["content"]
        self.assertIn(response.mimetype, content)
        for name in SPEC["paths"]["/api/v2/engagements"]["post"]["responses"]["200"]["headers"]:
            self.assertIn(name, response.headers)
        raw = response.headers["X-AnalystOS-Receipt"]
        self.fits({"$ref": "#/components/schemas/Receipt"}, json.loads(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))))

    def test_the_request_schema_agrees_with_what_the_api_takes(self):
        schema = SPEC["paths"]["/api/v2/engagements/preflight"]["post"]["requestBody"]["content"]["application/json"]["schema"]
        no_answers = {k: v for k, v in body().items() if k != "answers"}
        for good in (body(), body(budget={"max_model_calls": 1}), no_answers):
            with self.subTest(good=str(good)[:50]):
                self.fits(schema, good)
        doc = self.http.post("/api/v2/engagements/preflight", json=no_answers).get_json()
        self.assertTrue(doc["open_questions"])  # accepted as a request; the open questions are named
        for bad in (body(requested_by={"kind": "agent", "ref": "x", "extra": 1}), body(problem="x" * 8001),
                    body(requested_by={"kind": "agent", "ref": "r" * 201}), body(budget={"max_model_calls": 3})):
            with self.subTest(bad=str(bad)[:50]):
                self.assertTrue(problems(schema, bad), "the schema should refuse it")
                self.assertFalse(self.http.post("/api/v2/engagements/preflight", json=bad).get_json()["ready"])

    def test_each_error_fits_its_status(self):
        headers = {"X-Access-Code": CODE}
        hire = "/api/v2/engagements"
        missing = {k: v for k, v in CLIENT["answers"].items() if k != "consulting.success"}
        cases = [(body(budget={"max_model_calls": 3}), headers, 422), (body(role="astrologer"), headers, 422),
                 (body(answers=missing), headers, 422), (body(answers=["x"]), headers, 400),
                 (body(problem="x" * 70000), headers, 413), (body(), {}, 401)]
        for payload, h, status in cases:
            with self.subTest(status=status, payload=str(payload)[:50]):
                response = self.http.post(hire, json=payload, headers=h)
                self.assertEqual(response.status_code, status)
                self.fits(response_schema(hire, "post", status), response.get_json())
        self.responses = [BAD, BAD]
        failed = self.http.post(hire, json=body(), headers=headers)
        self.assertEqual(failed.status_code, 502)
        self.fits(response_schema(hire, "post", 502), failed.get_json())
        from analystos.packs import consulting

        def unavailable(*a, **k):
            raise ValueError("analysis is temporarily unavailable - please try again shortly")
        with patch.object(consulting, "_create_message", unavailable):
            down = self.http.post(hire, json=body(), headers=headers)
        self.assertEqual(down.status_code, 503)
        self.fits(response_schema(hire, "post", 503), down.get_json())
        with patch.dict(os.environ, {"ANALYSTOS_ACCESS_CODE": ""}):
            unset = self.http.post(hire, json=body(), headers=headers)
        self.assertEqual(unset.status_code, 500)
        self.fits(response_schema(hire, "post", 500), unset.get_json())

    def test_preflight_errors_fit(self):
        pre = "/api/v2/engagements/preflight"
        for payload, status in ((["a"], 400), (body(answers=["x"]), 400), (body(problem="x" * 70000), 413)):
            with self.subTest(status=status):
                response = self.http.post(pre, json=payload)
                self.assertEqual(response.status_code, status)
                self.fits(response_schema(pre, "post", status), response.get_json())

    def test_rate_limited_responses_fit(self):
        import api.analyze as shared
        with patch.dict(os.environ, {shared._RATE_LIMIT_MAX_ENV_VAR: "0"}):
            for method, path in (("get", "/api/v2"), ("get", "/api/v2/catalog"), ("get", "/api/v2/openapi.json"),
                                 ("post", "/api/v2/engagements/preflight"), ("post", "/api/v2/engagements")):
                with self.subTest(path=path):
                    response = getattr(self.http, method)(path, json=body(), headers={"X-Access-Code": CODE})
                    self.assertEqual(response.status_code, 429)
                    self.fits(response_schema(path, method, 429), response.get_json())


class VercelLimitsTest(unittest.TestCase):
    """Slice 139's merge failed every deploy: it took the API from 11 to 13 functions, and the
    Vercel plan allows 12 per deployment. Production kept the last good build until the fix."""

    MAX_FUNCTIONS = 12

    def test_the_api_stays_within_the_plans_function_limit(self):
        functions = sorted(str(p.relative_to(ROOT)) for p in (ROOT / "api").rglob("*.py") if p.name != "__init__.py")
        self.assertLessEqual(len(functions), self.MAX_FUNCTIONS, functions)

    def test_every_api_rewrite_lands_on_a_function(self):
        for r in json.loads((ROOT / "vercel.json").read_text())["rewrites"]:
            dest = r["destination"].split("?", 1)[0]
            if dest.startswith("/api/"):
                door = ROOT / (dest.lstrip("/") + ".py")
                index = ROOT / dest.lstrip("/") / "index.py"
                with self.subTest(source=r["source"]):
                    self.assertTrue(door.is_file() or index.is_file(), f"{r['source']} -> {dest} has no function")


class OpenApiServedTest(unittest.TestCase):
    def test_it_is_routed_on_vercel_and_advertised(self):
        rewrites = {r["source"]: r["destination"] for r in json.loads((ROOT / "vercel.json").read_text())["rewrites"]}
        self.assertEqual(rewrites["/api/v2"], "/api/v2/catalog?view=index")
        self.assertEqual(rewrites["/api/v2/openapi.json"], "/api/v2/catalog?view=openapi")
        self.assertIn("from api.analyze import app", (ROOT / "api" / "v2" / "catalog.py").read_text())
        site = ROOT / "site"
        self.assertIn("Allow: /api/v2/openapi.json$", (site / "robots.txt").read_text())
        self.assertIn("Allow: /api/v2$", (site / "robots.txt").read_text())
        self.assertIn("https://analystos.dev/api/v2/openapi.json", (site / "llms.txt").read_text())
        linkset = json.loads((site / ".well-known" / "api-catalog").read_text())["linkset"]
        v2_entry = next(e for e in linkset if e["anchor"] == "https://analystos.dev/api/v2")
        self.assertEqual(v2_entry["service-desc"][0]["href"], "https://analystos.dev/api/v2/openapi.json")
        self.assertEqual(v2_entry["service-doc"][0]["href"], "https://analystos.dev/docs/hiring-api.md")
        self.assertEqual(linkset[0]["anchor"], "https://analystos.dev/api/v1")  # the v1 entry is unchanged and first


if __name__ == "__main__":
    unittest.main()
