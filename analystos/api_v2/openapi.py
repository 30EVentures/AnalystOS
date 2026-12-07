"""The OpenAPI 3.1 description of ``/api/v2`` (Slice 139).

Written by hand, but every limit in it is read from the code that enforces it (the budget
limits, the body cap, the receipt and preflight formats), and tests check real responses
against these schemas, so the description cannot drift from the API without a test failing.
"""

from analystos.api_v2 import receipt as receipts
from analystos.ledger import usage as ledger_usage
from analystos.l3 import engagement as eng
from analystos.l4 import formats
from analystos.packs import consulting

_JSON = "application/json"


def _ref(name):
    return {"$ref": f"#/components/schemas/{name}"}


def _err(description, schema="Error"):
    return {"description": description, "content": {_JSON: {"schema": _ref(schema)}}}


def _media_types():
    return sorted({f["media_type"] for f in formats.FORMATS.values()})


def build_openapi(max_body_bytes):
    limits = receipts.LIMITS
    budget = {
        "type": "object", "additionalProperties": False,
        "description": "Optional. Can only narrow this server's limits; a wider or malformed budget is refused "
                       "with 422 bad_budget before any model call, never clamped.",
        "properties": {
            "max_model_calls": {"type": "integer", "minimum": 1, "maximum": limits["max_model_calls"],
                                "description": "1 means no repair attempt."},
            "max_output_tokens_per_call": {"type": "integer", "minimum": 1,
                                           "maximum": limits["max_output_tokens_per_call"],
                                           "description": "The max_tokens each model call asks for."}}}
    hire_request = {
        "type": "object", "required": ["role", "problem"],
        "properties": {
            "role": {"type": "string", "description": "A role id from GET /api/v2/catalog."},
            "problem": {"type": "string", "maxLength": eng.MAX_PROBLEM_CHARS,
                        "description": "The problem, in the client's words."},
            "answers": {"type": "object", "additionalProperties": {"type": "string", "maxLength": eng.MAX_ANSWER_CHARS},
                        "description": "Question id (from the role's catalog entry) to answer. Optional; a required "
                                       "question left out is refused with 422 not_accepted."},
            "requested_by": {"type": "object", "required": ["kind", "ref"], "additionalProperties": False,
                             "description": "The caller's own declaration, not verified. Default {kind: person, ref: web}.",
                             "properties": {"kind": {"enum": list(eng.REQUESTER_KINDS)},
                                            "ref": {"type": "string", "maxLength": eng.MAX_REF_CHARS}}},
            "budget": _ref("Budget"),
            "approval": {"enum": ["required"],
                         "description": "required: store a draft a named person must approve before anything runs "
                                        "(202). Always applied to a role whose boundary is approval-gated."}}}
    receipt_schema = {
        "type": "object", "additionalProperties": False,
        "description": "analystos-receipt/1. Not signed yet: a record of what this server says it did, not proof. "
                       "receipt_sha256 is the sha256 of its canonical JSON (keys sorted, separators ',' and ':', "
                       "UTF-8, non-ASCII not escaped).",
        "required": ["format", "engagement_id", "roles", "requested_by", "started", "finished", "outcome", "budget",
                     "usage", "spec_sha256", "output", "invoice_id", "pricing", "charged_cents", "signed"],
        "properties": {
            "format": {"const": receipts.FORMAT},
            "engagement_id": {"type": "string", "pattern": "^[0-9a-f]{32}$"},
            "roles": {"type": "array", "items": {"type": "string"}},
            "requested_by": {"type": "object"},
            "started": {"type": "string"}, "finished": {"type": "string"},
            "outcome": {"enum": list(receipts.OUTCOMES)},
            "budget": {"type": "object", "additionalProperties": False, "required": sorted(limits),
                       "description": "The effective budget: the limits, narrowed by the caller's.",
                       "properties": budget["properties"]},
            "usage": {"type": "object", "required": ["model", "model_calls", "input_tokens", "output_tokens", "calls"],
                      "description": "As the model reported it; a total is null when any call went unreported.",
                      "properties": {
                          "model": {"type": "string"}, "model_calls": {"type": "integer", "minimum": 0},
                          "input_tokens": {"type": ["integer", "null"]}, "output_tokens": {"type": ["integer", "null"]},
                          "calls": {"type": "array", "items": {"type": "object"}}}},
            "spec_sha256": {"type": ["string", "null"]},
            "ledger": {"enum": list(ledger_usage.OUTCOMES),
                       "description": "Whether this engagement's calls and tokens were put on the usage ledger "
                                      "(Slice 154): recorded; nothing_used (no meter had a count, nothing written); "
                                      "not_recorded (the store failed; the work stands); no_store (none configured)."},
            "approval": {"type": "object", "additionalProperties": False,
                         "description": "Present when the work ran from an approved draft (Slice 151).",
                         "required": ["draft_id", "draft_sha256", "approver", "approved_at"],
                         "properties": {"draft_id": {"type": "string", "pattern": "^[0-9a-f]{32}$"},
                                        "draft_sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
                                        "approver": {"type": "string", "pattern": "^person/[a-z0-9][a-z0-9-]*$"},
                                        "approved_at": {"type": "string"}}},
            "output": {"type": ["object", "null"], "required": ["format", "media_type", "bytes", "sha256"],
                       "properties": {"format": {"type": "string"}, "media_type": {"type": "string"},
                                      "bytes": {"type": "integer"}, "sha256": {"type": "string"}}},
            "invoice_id": {"type": ["string", "null"], "pattern": "^engagement:[0-9a-f]{32}:[a-z0-9]+(-[a-z0-9]+)*$",
                           "description": "The delivered unit of work; null when nothing was delivered."},
            "pricing": {"const": "tbd"}, "charged_cents": {"const": 0}, "signed": {"const": False}}}
    hire_error = {
        "type": "object", "required": ["error"],
        "properties": {"error": {
            "type": "object", "required": ["code", "message"],
            "properties": {
                "code": {"type": "string"}, "message": {"type": "string"},
                "problems": {"type": "array", "items": {"type": "string"}},
                "open_questions": {"type": "array", "items": {"type": "string"}},
                "limits": {"type": "object"},
                "receipt": _ref("Receipt"), "receipt_sha256": {"type": "string"}}}}}
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "AnalystOS hiring API",
            "version": "2",
            "description": "Hire one of AnalystOS's roles for one problem and get the finished file, every figure "
                           "traced. Price: to be determined; nothing is charged through this API. Guide: "
                           "https://analystos.dev/docs/hiring-api.md",
        },
        "servers": [{"url": "https://analystos.dev"}],
        "paths": {
            "/api/v2": {"get": {
                "operationId": "index", "summary": "Where everything is, and the limits", "security": [],
                "responses": {"200": {"description": "The index", "content": {_JSON: {"schema": _ref("Index")}}},
                              "429": _err("rate limited", "PlainError")}}},
            "/api/v2/catalog": {"get": {
                "operationId": "catalog", "summary": "Every role, its questions, boundary, format and testing",
                "security": [],
                "responses": {"200": {"description": "The catalog", "content": {_JSON: {"schema": _ref("Catalog")}}},
                              "429": _err("rate limited", "PlainError")}}},
            "/api/v2/openapi.json": {"get": {
                "operationId": "openapi", "summary": "This document", "security": [],
                "responses": {"200": {"description": "OpenAPI 3.1", "content": {_JSON: {"schema": {"type": "object"}}}},
                              "429": _err("rate limited", "PlainError")}}},
            "/api/v2/engagements/preflight": {"post": {
                "operationId": "preflightEngagement",
                "summary": "The hire's own checks, with no model call, no reservation and no access code",
                "security": [],
                "requestBody": {"required": True, "content": {_JSON: {"schema": _ref("HireRequest")}}},
                "responses": {
                    "200": {"description": "Whether the hire would be taken on", "content": {_JSON: {"schema": _ref("Preflight")}}},
                    "400": _err("not a JSON object, or answers is not an object"),
                    "413": _err(f"body over {max_body_bytes} bytes"),
                    "429": _err("rate limited", "PlainError")}}},
            "/api/v2/engagements": {"post": {
                "operationId": "hire",
                "summary": "Hire one role for one problem; answers in one request with the finished file",
                "description": "Each request that passes the checks makes a paid model call on the operator's account. "
                               "Every engagement taken on gets a receipt, failures included.",
                "security": [{"accessCode": []}],
                "parameters": [{"name": "format", "in": "query", "required": False,
                                "description": "json returns the spec, the file as base64 and the receipt in one object.",
                                "schema": {"enum": ["json"]}}],
                "requestBody": {"required": True, "content": {_JSON: {"schema": _ref("HireRequest")}}},
                "responses": {
                    "202": {"description": "approval required (asked for, or the role is approval-gated): a draft was "
                                           "stored and nothing was run; a named person must approve it",
                            "content": {_JSON: {"schema": _ref("DraftCreated")}}},
                    "200": {
                        "description": "The role's file (its catalog delivers_today), or with ?format=json the "
                                       "HireResult object. The file response carries the receipt in headers.",
                        "headers": {
                            "X-AnalystOS-Format": {"schema": {"enum": sorted(f["name"] for f in formats.FORMATS.values())}},
                            "X-AnalystOS-Engagement": {"schema": {"type": "string"}},
                            "X-AnalystOS-Spec-Sha256": {"schema": {"type": "string"}},
                            "X-AnalystOS-Receipt": {"description": "base64url (no padding) of the receipt's canonical JSON",
                                                    "schema": {"type": "string"}},
                            "X-AnalystOS-Receipt-Sha256": {"schema": {"type": "string"}},
                            "Content-Disposition": {"description": "attachment; filename=\"analystos-<role>-<engagement>.<ext>\"",
                                                    "schema": {"type": "string"}}},
                        "content": dict({mt: {"schema": {"contentMediaType": mt}} for mt in _media_types()},
                                        **{_JSON: {"schema": _ref("HireResult")}})},
                    "400": _err("not a JSON object, or answers is not an object", "HireError"),
                    "401": _err("missing or wrong access code", "PlainError"),
                    "413": _err(f"body over {max_body_bytes} bytes", "HireError"),
                    "422": _err("bad_budget, refused or not_accepted; nothing was sent to the model", "HireError"),
                    "429": _err("rate limited", "PlainError"),
                    "500": _err("the server has no access code configured", "PlainError"),
                    "502": _err("not_verified: the work failed the checks on every attempt the budget allowed", "HireError"),
                    "503": _err("unavailable: a model call failed, this server's call limit is spent, or approval was "
                                "required and no database is configured (store_not_configured)", "HireError")}}},
            "/api/v2/engagements/drafts/{draft_id}": {"get": {
                "operationId": "reviewDraft",
                "summary": "The draft a person is asked to approve, with its draft_sha256",
                "security": [{"approverKey": []}, {"accessCode": []}],
                "parameters": [{"name": "draft_id", "in": "path", "required": True, "schema": {"type": "string", "pattern": "^[0-9a-f]{32}$"}}],
                "responses": {
                    "200": {"description": "The draft", "content": {_JSON: {"schema": _ref("DraftView")}}},
                    "401": _err("no approver key and no access code", "PlainError"),
                    "404": _err("no such draft"),
                    "429": _err("rate limited", "PlainError"),
                    "500": _err("the approver keys or the access code are not configured"),
                    "503": _err("store_not_configured")}}},
            "/api/v2/engagements/drafts/{draft_id}/approve": {"post": {
                "operationId": "approveDraft",
                "summary": "A named person approves exactly the draft they reviewed; makes no model call",
                "security": [{"approverKey": []}],
                "parameters": [{"name": "draft_id", "in": "path", "required": True, "schema": {"type": "string", "pattern": "^[0-9a-f]{32}$"}}],
                "requestBody": {"required": True, "content": {_JSON: {"schema": {
                    "type": "object", "required": ["draft_sha256"],
                    "properties": {"draft_sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"}}}}}},
                "responses": {
                    "200": {"description": "Approved, once", "content": {_JSON: {"schema": _ref("DraftView")}}},
                    "400": _err("no draft_sha256"),
                    "403": _err("not an approver key (the access code never is)"),
                    "404": _err("no such draft"),
                    "409": _err("digest_mismatch, or not_approvable (already approved, running or done)"),
                    "410": _err("the draft has expired"),
                    "429": _err("rate limited", "PlainError"),
                    "500": _err("the approver keys are misconfigured"),
                    "503": _err("store_not_configured")}}},
            "/api/v2/engagements/drafts/{draft_id}/run": {"post": {
                "operationId": "runDraft",
                "summary": "Run an approved draft, once: the stored engagement under the stored budget",
                "description": "A paid model call, exactly as a hire, except that the engagement and budget are the "
                               "approved ones and the receipt carries approval.",
                "security": [{"accessCode": []}],
                "parameters": [{"name": "draft_id", "in": "path", "required": True, "schema": {"type": "string", "pattern": "^[0-9a-f]{32}$"}}] + [{"name": "format", "in": "query", "required": False,
                                                    "schema": {"enum": ["json"]}}],
                "responses": {
                    "200": {"description": "As a hire; the receipt carries approval",
                            "content": {_JSON: {"schema": _ref("HireResult")}}},
                    "401": _err("missing or wrong access code", "PlainError"),
                    "404": _err("no such draft"),
                    "409": _err("not_approved, or already_used: an approval is single-use"),
                    "410": _err("the approval has expired"),
                    "429": _err("rate limited", "PlainError"),
                    "500": _err("the server has no access code configured", "PlainError"),
                    "502": _err("not_verified", "HireError"),
                    "503": _err("unavailable, or store_not_configured", "HireError")}}},
        },
        "components": {
            "securitySchemes": {"accessCode": {"type": "apiKey", "in": "header", "name": "X-Access-Code",
                                               "description": "A shared access code; it limits who can make paid calls."},
                                "approverKey": {"type": "apiKey", "in": "header", "name": "X-Approver-Key",
                                                "description": "A key that belongs to one named person; it approves "
                                                               "drafts and nothing else. The server holds only its sha256."}},
            "schemas": {
                "Budget": budget,
                "Index": {"type": "object", "required": ["api", "version", "openapi", "guide", "endpoints", "limits", "pricing"],
                          "properties": {"api": {"const": "analystos"}, "version": {"const": "2"},
                                         "openapi": {"type": "string"}, "guide": {"type": "string"},
                                         "endpoints": {"type": "array", "items": {"type": "object", "required": ["method", "path", "auth"]}},
                                         "limits": {"type": "object"}, "pricing": {"type": "string"}}},
                "HireRequest": hire_request,
                "Draft": {"type": "object", "additionalProperties": False,
                          "required": ["id", "draft_sha256", "role", "engagement", "budget", "created_at", "expires_at",
                                       "status", "approver", "approved_at", "outcome"],
                          "properties": {"id": {"type": "string", "pattern": "^[0-9a-f]{32}$"},
                                         "draft_sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$",
                                                          "description": "sha256 of exactly what will run; approving it approves these bytes"},
                                         "role": {"type": "string"}, "engagement": {"type": "object"},
                                         "budget": {"type": "object"}, "created_at": {"type": "string"},
                                         "expires_at": {"type": "string"},
                                         "status": {"enum": ["drafted", "approved", "running", "done"]},
                                         "approver": {"type": ["string", "null"]}, "approved_at": {"type": ["string", "null"]},
                                         "outcome": {"type": ["string", "null"]}}},
                "DraftView": {"type": "object", "required": ["format", "draft"],
                              "properties": {"format": {"const": "analystos-draft/1"}, "draft": _ref("Draft"),
                                             "model_calls_made": {"const": 0}}},
                "DraftCreated": {"type": "object", "required": ["format", "draft", "worst_case", "next", "model_calls_made"],
                                 "properties": {"format": {"const": "analystos-draft/1"}, "draft": _ref("Draft"),
                                                "worst_case": {"type": "object"}, "next": {"type": "object"},
                                                "model_calls_made": {"const": 0}, "note": {"type": "string"}}},
                "Receipt": receipt_schema,
                "HireError": hire_error,
                "Error": {"type": "object", "required": ["error"], "properties": {"error": {
                    "type": "object", "required": ["code", "message"],
                    "properties": {"code": {"type": "string"}, "message": {"type": "string"}}}}},
                "PlainError": {"type": "object", "required": ["error"], "description": "The shared access and rate checks",
                               "properties": {"error": {"type": "string"}}},
                "HireResult": {
                    "type": "object", "additionalProperties": False, "required": ["engagement", "spec", "spec_sha256", "output", "receipt", "receipt_sha256"],
                    "properties": {
                        "engagement": {"type": "object"}, "spec": {"type": "object"}, "spec_sha256": {"type": "string"},
                        "output": {"type": "object", "required": ["format", "media_type", "filename", "base64"],
                                   "properties": {"format": {"type": "string"}, "media_type": {"type": "string"},
                                                  "filename": {"type": "string"}, "base64": {"type": "string"}}},
                        "deck_base64": {"type": "string", "description": "decks only; kept for clients written before Slice 124"},
                        "receipt": _ref("Receipt"), "receipt_sha256": {"type": "string"}}},
                "Preflight": {
                    "type": "object", "additionalProperties": False,
                    "required": ["format", "ready", "role", "problems", "open_questions", "budget", "limits", "worst_case",
                                 "deliverable", "first_call", "pricing", "model_calls_made", "note"],
                    "properties": {
                        "format": {"const": "analystos-preflight/1"}, "ready": {"type": "boolean"},
                        "role": {"type": ["string", "null"]},
                        "problems": {"type": "array", "items": {"type": "string"}},
                        "open_questions": {"type": "array", "items": {"type": "string"}},
                        "budget": {"type": ["object", "null"], "additionalProperties": False, "required": sorted(limits),
                                   "properties": budget["properties"]},
                        "limits": {"type": "object"},
                        "worst_case": {"type": ["object", "null"], "required": ["model_calls", "output_tokens"],
                                       "properties": {"model_calls": {"type": "integer"}, "output_tokens": {"type": "integer"}}},
                        "deliverable": {"type": ["object", "null"]},
                        "first_call": {"type": ["object", "null"],
                                       "description": "Characters, never tokens: system prompt and message exact, the "
                                                      "tool definition as compact JSON.",
                                       "required": ["system_characters", "message_characters", "tool_definition_characters"],
                                       "properties": {"system_characters": {"type": "integer"},
                                                      "message_characters": {"type": "integer"},
                                                      "tool_definition_characters": {"type": "integer"}}},
                        "pricing": {"const": "tbd"}, "model_calls_made": {"const": 0}, "note": {"type": "string"}}},
                "Catalog": {
                    "type": "object", "required": ["format", "pricing", "unit_of_work", "testing", "families", "roles"],
                    "properties": {
                        "format": {"const": "analystos-v2-catalog/1"}, "pricing": {"type": "string"},
                        "unit_of_work": {"type": "string"}, "testing": {"type": "string"},
                        "families": {"type": "array", "items": {"type": "object", "required": ["id", "title", "skill"]}},
                        "roles": {"type": "array", "items": {
                            "type": "object",
                            "required": ["id", "title", "family", "wave", "boundary", "status", "tested", "pricing",
                                         "delivers_today", "questions"],
                            "properties": {
                                "id": {"type": "string"}, "title": {"type": "string"}, "family": {"type": "string"},
                                "boundary": {"enum": ["deliverable-only", "approval-gated", "human-decides"]},
                                "delivers_today": {"enum": sorted(formats.FORMATS)},
                                "questions": {"type": "array", "items": {
                                    "type": "object", "required": ["id", "text", "required"],
                                    "properties": {"id": {"type": "string"}, "text": {"type": "string"},
                                                   "required": {"type": "boolean"}}}}}}}}},
            },
        },
        "x-limits": {"max_body_bytes": max_body_bytes, "budget": limits,
                     "repair_attempts": consulting.MAX_MODEL_CALLS - 1},
    }
