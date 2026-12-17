"""Opt-in Vertex intake. Only canonical synthetic fixture text leaves the app."""
from _thread import LockType
from dataclasses import dataclass, field
import json
import os
import re
from threading import Lock
from time import monotonic

from .intake_fixtures import ALLOWED, INTENTS, LOCALES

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


def _prediction(reply):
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
    if not isinstance(obj, dict) or set(obj) != {"intent", "lang"}:
        raise VertexUnavailable("schema_error")
    if not isinstance(obj["intent"], str) or obj["intent"] not in INTENTS:
        raise VertexUnavailable("schema_error")
    if not isinstance(obj["lang"], str) or obj["lang"] not in LOCALES:
        raise VertexUnavailable("schema_error")
    return obj


class VertexIntent:
    source = "vertex_gemini"

    def __init__(self, *, generate=_generate):
        self.project = os.environ.get("VERTEX_PROJECT", "")
        self._generate = generate
        self._fixtures = {key: _Fixture() for key in ALLOWED}

    def predict(self, message):
        global _attempts
        fixture = self._fixtures.get(message)
        if fixture is None:
            return {}
        started = monotonic()
        if not fixture.lock.acquire(blocking=False):
            self._log("busy", started)
            return {}
        try:
            if fixture.prediction is not None:
                self._log("cache_hit", started)
                return fixture.prediction.copy()
            if not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", self.project):
                raise VertexUnavailable("project_not_configured")
            url = f"{HOST}/v1/projects/{self.project}/locations/eu/publishers/google/models/{MODEL}:generateContent"
            body = {
                "systemInstruction": {"parts": [{"text": (
                    "Classify this fictional storefront message. Identify its intent and language."
                )}]},
                "contents": [{"role": "user", "parts": [{"text": message}]}],
                "generationConfig": {
                    "candidateCount": 1,
                    "maxOutputTokens": 1024,
                    "responseMimeType": "application/json",
                    "responseJsonSchema": {
                        "type": "object",
                        "properties": {
                            "intent": {"type": "string", "enum": sorted(INTENTS)},
                            "lang": {"type": "string", "enum": sorted(LOCALES)},
                        },
                        "required": ["intent", "lang"],
                        "additionalProperties": False,
                    },
                },
            }
            with _admission_lock:
                if _attempts >= MAX_ATTEMPTS:
                    raise VertexUnavailable("attempt_budget_exhausted")
                _attempts += 1
            result = _prediction(self._generate(url, body))
            fixture.prediction = result
            self._log("accepted", started)
            return result.copy()
        except VertexUnavailable as exc:
            self._log(str(exc), started)
            return {}
        finally:
            fixture.lock.release()

    @staticmethod
    def _log(outcome, started):
        print(f"intake_provider=vertex_gemini outcome={outcome} elapsed_ms={1000*(monotonic()-started):.0f}",
              flush=True)
