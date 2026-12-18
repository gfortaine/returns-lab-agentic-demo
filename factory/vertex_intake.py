"""Opt-in Vertex intake for fixed fixtures and bounded, synthetic domain signals."""
from _thread import LockType
from dataclasses import dataclass, field
import json
import os
import re
from threading import Lock
from time import monotonic

from .intake_fixtures import ALLOWED, INTENTS, LOCALES
from .conversation_signals import MEANINGS, valid_signals

MODEL = "gemini-3.8-flash"
HOST = "https://aiplatform.eu.rep.googleapis.com"
SCOPE = "https://www.googleapis.com/auth/cloud-platform"
DEADLINE = 12
MAX_ATTEMPTS = 6

_admission_lock = Lock()
_attempts = 0


class VertexUnavailable(Exception):
    """A fixed, safe-to-log outcome, never an exception from the transport."""


@dataclass
class _Fixture:
    lock: LockType = field(default_factory=Lock)
    prediction: dict[str, str] | None = None


def _generate(url, body):
    try:
        import google.auth
        from google.auth.exceptions import GoogleAuthError
        from google.auth.transport.requests import AuthorizedSession, Request
        from requests import Session
    except ImportError:
        raise VertexUnavailable("dependency_missing") from None

    deadline = monotonic() + DEADLINE

    def remaining(timeout=DEADLINE):
        budget = deadline - monotonic()
        if budget <= 0:
            raise TimeoutError
        return min(budget, timeout) if timeout is not None else budget

    with Session() as transport:
        request = Request(session=transport)

        def auth_request(url, method="GET", body=None, headers=None, timeout=None, **kwargs):
            kwargs["allow_redirects"] = False
            return request(url, method=method, body=body, headers=headers,
                           timeout=remaining(timeout), **kwargs)

        try:
            credentials, _ = google.auth.default(scopes=[SCOPE], request=auth_request)
            # Do not retry inference on auth failure or follow redirects.
            with AuthorizedSession(credentials, auth_request=auth_request, max_refresh_attempts=0) as session:
                budget = remaining()
                with session.post(url, json=body, timeout=budget, max_allowed_time=budget,
                                  allow_redirects=False) as response:
                    if response.status_code != 200:
                        raise VertexUnavailable("http_error")
                    return response.json()
        except GoogleAuthError:
            raise VertexUnavailable("auth_error") from None
        except (ValueError, RecursionError):
            raise VertexUnavailable("invalid_response") from None
        except OSError:
            raise VertexUnavailable("transport_error") from None


def _unique_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return obj


def _prediction(reply, fields):
    if not isinstance(reply, dict):
        raise VertexUnavailable("invalid_response")
    feedback = reply.get("promptFeedback")
    if isinstance(feedback, dict) and feedback.get("blockReason"):
        raise VertexUnavailable("refused")
    candidates = reply.get("candidates")
    if not isinstance(candidates, list) or len(candidates) != 1 or not isinstance(candidates[0], dict):
        raise VertexUnavailable("invalid_response")
    candidate = candidates[0]
    if candidate.get("finishReason") != "STOP":
        raise VertexUnavailable("incomplete_or_refused")
    content = candidate.get("content")
    parts = content.get("parts") if isinstance(content, dict) else None
    if not isinstance(parts, list) or len(parts) != 1 or not isinstance(parts[0], dict):
        raise VertexUnavailable("invalid_response")
    part = parts[0]
    if set(part) - {"text", "thoughtSignature"} or not isinstance(part.get("text"), str):
        raise VertexUnavailable("invalid_response")
    try:
        obj = json.loads(part["text"], object_pairs_hook=_unique_object)
    except (ValueError, RecursionError):
        raise VertexUnavailable("schema_error") from None
    if not isinstance(obj, dict) or set(obj) != set(fields):
        raise VertexUnavailable("schema_error")
    if any(not isinstance(obj[k], str) or obj[k] not in allowed for k, allowed in fields.items()):
        raise VertexUnavailable("schema_error")
    return obj


class VertexIntent:
    source = "vertex_gemini"

    def __init__(self, *, generate=_generate):
        self.project = os.environ.get("VERTEX_PROJECT", "")
        self._generate = generate
        self._fixtures = {key: _Fixture() for key in ALLOWED}
        self._interpret_lock = Lock()
        self._signals = {}

    def predict(self, message):
        fixture = self._fixtures.get(message)
        if fixture is None:
            return {}
        return self._request(fixture.lock, self._fixtures, message,
                             "Classify this fictional storefront message. Identify its intent and language.",
                             {"intent": INTENTS, "lang": LOCALES}, 1024)

    def interpret(self, words, *, product, topic, locale):
        if not valid_signals(words, product, topic, locale):
            return {}
        packet = json.dumps({"product": product, "topic": topic, "locale": locale, "cues": words},
                            separators=(",", ":"))
        return self._request(self._interpret_lock, self._signals, packet, (
            "Interpret ordered semantic cues from a fictional clothing returns conversation. "
            "Infer the shopper's likely concern, not an action. Use window for time remaining, "
            "conditions for required state or parts, eligibility for whether returns are allowed, "
            "too_small, too_big or color for a likely complaint. Consider metaphor and negation. "
            "If evidence is weak or conflicting use unknown."
        ), {"meaning": MEANINGS}, 384)

    def _request(self, lock, cache, message, instruction, fields, tokens):
        global _attempts
        started = monotonic()
        if not lock.acquire(blocking=False):
            self._log("busy", started)
            return {}
        try:
            fixture = cache.get(message)
            if fixture and fixture.prediction is not None:
                self._log("cache_hit", started)
                return fixture.prediction.copy()
            if not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", self.project):
                raise VertexUnavailable("project_not_configured")
            url = f"{HOST}/v1/projects/{self.project}/locations/eu/publishers/google/models/{MODEL}:generateContent"
            body = {
                "systemInstruction": {"parts": [{"text": instruction}]},
                "contents": [{"role": "user", "parts": [{"text": message}]}],
                "generationConfig": {
                    "candidateCount": 1,
                    "maxOutputTokens": tokens,
                    "responseMimeType": "application/json",
                    "responseJsonSchema": {
                        "type": "object",
                        "properties": {
                            key: {"type": "string", "enum": sorted(values)} for key, values in fields.items()
                        },
                        "required": list(fields),
                        "additionalProperties": False,
                    },
                },
            }
            if "meaning" in fields:
                body["generationConfig"]["thinkingConfig"] = {"thinkingLevel": "LOW"}
            with _admission_lock:
                if _attempts >= MAX_ATTEMPTS:
                    raise VertexUnavailable("attempt_budget_exhausted")
                _attempts += 1
            result = _prediction(self._generate(url, body), fields)
            if fixture is None:
                fixture = cache[message] = _Fixture()
            fixture.prediction = result
            self._log("accepted", started)
            return result.copy()
        except VertexUnavailable as exc:
            code = str(exc)
            if code not in {"attempt_budget_exhausted", "project_not_configured", "dependency_missing",
                            "http_error", "invalid_response", "refused", "incomplete_or_refused",
                            "schema_error", "transport_error", "auth_error"}:
                code = "provider_error"
            self._log(code, started)
            return {}
        except OSError:
            self._log("transport_error", started)
            return {}
        finally:
            lock.release()

    @staticmethod
    def _log(outcome, started):
        print(f"intake_provider=vertex_gemini outcome={outcome} elapsed_ms={1000*(monotonic()-started):.0f}",
              flush=True)
