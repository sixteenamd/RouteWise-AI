"""Bounded OpenAI Responses requests for the read-only shipping assistant."""

import json
import sqlite3
import re
import time
from dataclasses import dataclass, field
from contextlib import closing
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from src.education.assistant import HISTORY_INTENTS, INTENTS

MODEL = "gpt-4.1-mini"
ENDPOINT = "https://api.openai.com/v1/responses"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def post(key, payload):
    request = Request(ENDPOINT, data=json.dumps(payload).encode(), method="POST", headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json",
    })
    with build_opener(NoRedirect()).open(request, timeout=5) as response:
        body = response.read(65_537)
    if len(body) > 65_536:
        raise ValueError("Unexpected AI response size.")
    return json.loads(body)


def reserve(path, cap, *, session=None, request_id=None, now=None):
    """Atomically reserve one conservative cent per attempt, including failures."""
    with closing(sqlite3.connect(path, timeout=2)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("CREATE TABLE IF NOT EXISTS education_budget (id INTEGER PRIMARY KEY, cents INTEGER)")
        connection.execute("INSERT OR IGNORE INTO education_budget VALUES (1, 0)")
        if session and request_id:
            current = int(time.time() if now is None else now)
            connection.execute(
                "CREATE TABLE IF NOT EXISTS education_ai_attempt (request TEXT PRIMARY KEY, session TEXT, at INTEGER)"
            )
            if connection.execute("SELECT 1 FROM education_ai_attempt WHERE request=?", (request_id,)).fetchone():
                return False
            counts = connection.execute(
                "SELECT count(*), coalesce(sum(session=?), 0) FROM education_ai_attempt WHERE at>?",
                (session, current - 60),
            ).fetchone()
            if counts[0] >= 60 or counts[1] >= 10:
                return False
        reserved = connection.execute(
            "UPDATE education_budget SET cents = cents + 1 WHERE id = 1 AND cents < ?", (cap,),
        ).rowcount == 1
        if reserved and session and request_id:
            connection.execute("INSERT INTO education_ai_attempt VALUES (?, ?, ?)", (request_id, session, current))
        return reserved


def classify(question, *, key, ledger, cap, approved, transport=post):
    if not approved or not key or not ledger or type(cap) is not int or not 1 <= cap <= 1000:
        return None
    try:
        if not reserve(ledger, cap):
            return None
        query = question[:240]
        payload = {
            "model": MODEL, "store": False, "max_output_tokens": 64,
            "instructions": (
                "Choose one permitted intent for this shipping question. "
                "Use snow for a snow scenario comparison and prediction for modeled deadlines. "
                "Use general when none matches. Never provide shipping facts or an answer."
            ),
            "input": query,
            "text": {"format": {
                "type": "json_schema", "name": "routewise_intent", "strict": True,
                "schema": {
                    "type": "object", "properties": {"intent": {"type": "string", "enum": list(INTENTS)}},
                    "required": ["intent"], "additionalProperties": False,
                },
            }},
        }
        response = transport(key, payload)
        for output in response["output"]:
            for part in output.get("content", []):
                if part.get("type") == "output_text":
                    intent = json.loads(part["text"])["intent"]
                    return intent if intent in INTENTS else None
    except (OSError, ValueError, TypeError, KeyError, AttributeError, sqlite3.Error):
        return None
    return None

MODELS = (MODEL, "gpt-4.1-mini-2025-04-14")
DEFAULT_LEDGER = "/tmp/routewise-assistant-budget.sqlite3"
ONLINE = "Online — OpenAI connection verified"
UNVERIFIED = "Configured — Connection not yet tested"
OFFLINE = "Offline — Local assistant available"
LIMIT = "Usage limit reached — Offline fallback active"
UNAVAILABLE = "API unavailable — Offline fallback active"

# Send a narrow domain vocabulary, never the raw question, IDs, addresses, exports or conversation.
ROUTING_WORDS = set("""
why how much save money pricing price estimate estimates actual compare comparison difference
best better fastest faster cheapest affordable recommend recommended recommendation carrier carriers
recorded payment payments ship shipping shipment shipments package packages delivery deliver delivered duration time
tracking status transit past previous last month months year where which when what would could
similar comparable ground expedited deadline deadlines requested miss missed meet met risk
accuracy accurate errors error model prediction predictions modeled delays delay late weather
snow snowstorm heavy rain winds storm advisories disruption happened happen happens check
spend spent spending cost costs paid pay most often using used frequently performance history
before after days day by move back later guarantee unavailable official current my same
without losing sacrificing slower reliable speed long quickly support evidence suggest tips
usps ups fedex postal today yesterday monday tuesday wednesday thursday friday saturday sunday
""".split())


@dataclass(frozen=True)
class Settings:
    enabled: bool
    key: str = field(repr=False)
    model: str
    cap: int
    ledger: str

    @property
    def ready(self):
        return self.enabled and bool(self.key and self.ledger) and self.model in MODELS and 1 <= self.cap <= 10_000


def load_settings(setting):
    enabled = str(setting("ROUTEWISE_AI_ENABLED")).casefold() == "true"
    if not enabled:
        return Settings(False, "", MODEL, 0, "")
    try:
        cap = int(setting("ROUTEWISE_AI_CAP_CENTS") or 1000)
    except (ValueError, TypeError):
        cap = 0
    return Settings(True, str(setting("OPENAI_API_KEY") or ""), str(setting("ROUTEWISE_AI_MODEL") or MODEL),
                    cap, str(setting("ROUTEWISE_AI_BUDGET_DB") or DEFAULT_LEDGER))


class Unavailable(ValueError):
    def __init__(self, state, detail=""):
        super().__init__(detail or state)
        self.state = state


def vocabulary(question):
    return " ".join(word for word in re.findall(r"[a-z]+", question[:500].lower()) if word in ROUTING_WORDS)


def request_json(settings, session, request_id, name, instructions, inputs, field, allowed, *, transport=None):
    """Call only the approved Responses endpoint, with a small typed response and a reserved attempt."""
    if not settings.ready:
        raise Unavailable(OFFLINE)
    payload = {
        "model": settings.model, "store": False, "max_output_tokens": 64, "instructions": instructions,
        "input": inputs,
        "text": {"format": {
            "type": "json_schema", "name": name, "strict": True,
            "schema": {"type": "object", "properties": {field: {"type": "string", "enum": list(allowed)}},
                       "required": [field], "additionalProperties": False},
        }},
    }
    if len(json.dumps(payload).encode()) > 5500:
        raise Unavailable(UNAVAILABLE, "The assistant request exceeded its configured size limit.")
    try:
        if not reserve(settings.ledger, settings.cap, session=session, request_id=request_id):
            raise Unavailable(LIMIT)
        response = (transport or post)(settings.key, payload)
        if response.get("status") not in (None, "completed"):
            raise Unavailable(UNAVAILABLE, "OpenAI did not complete the bounded response.")
        for item in response["output"]:
            for part in item.get("content", []):
                if part.get("type") == "output_text":
                    result = json.loads(part["text"])
                    if isinstance(result, dict) and set(result) == {field} and result[field] in allowed:
                        return result[field]
        raise Unavailable(UNAVAILABLE, "OpenAI returned an unsupported response.")
    except Unavailable:
        raise
    except HTTPError as error:
        if error.code in (401, 403):
            detail = "OpenAI rejected this key or project. Check project access and credentials."
        elif error.code in (400, 404):
            detail = "Check whether the configured model is available to your OpenAI project."
        elif error.code == 429:
            detail = "OpenAI limited this request. Check project quota, available credits and limits."
        else:
            detail = "OpenAI could not respond. Local guidance is available."
        raise Unavailable(UNAVAILABLE, detail) from None
    except (OSError, ValueError, KeyError, TypeError, AttributeError, sqlite3.Error):
        raise Unavailable(UNAVAILABLE, "The request timed out, failed, or returned an unsupported response.") from None


def test_connection(settings, session, request_id, *, transport=None):
    return request_json(settings, session, request_id, "routewise_connection",
                        "Respond only with the configured connection-check value.", "Connection check.",
                        "result", ("ok",), transport=transport)


def choose_tool(settings, session, request_id, question, prior=None, *, transport=None):
    signal = vocabulary(question)
    if not signal:
        return "general"
    inputs = json.dumps({"question_keywords": signal, "previous_tool": prior if prior in INTENTS else None})
    return request_json(settings, session, request_id, "routewise_tool",
                        "Choose one read-only RouteWise tool. The application computes every result. "
                        "Customer deadline questions use customer_deadline, historical accuracy uses performance, "
                        "and reducing shipping costs from history uses savings.",
                        inputs, "intent", INTENTS, transport=transport)


HEADINGS = {
    "direct": "", "evidence": "From the available shipment evidence",
    "decision": "Shipping decision", "history": "Your shipment records",
    "outlook": "Weather and delivery outlook",
}


def describe_result(settings, session, request_id, topic, response, *, transport=None):
    """Highlight a verified evidence line without accepting generated facts or raw history."""
    lines = [line.strip() for line in response.splitlines() if line.strip()][:12]
    facts = {f"evidence_{i}": vocabulary(line)[:100] for i, line in enumerate(lines) if vocabulary(line)}
    inputs = json.dumps({"tool": topic if topic in INTENTS else "general", "evidence_keywords": facts})
    code = request_json(settings, session, request_id, "routewise_explanation",
                        "Choose the evidence line most relevant to the selected analysis. "
                        "Leave the result unchanged if no line stands out. Never invent facts.",
                        inputs, "focus", ("unchanged", *facts), transport=transport)
    if code in facts:
        index = int(code.removeprefix("evidence_"))
        if index > 0 and len(lines[index]) <= 260 and not lines[index].startswith("http"):
            return f"From the available evidence\n{lines[index]}\n\n{response}"
    key = ("history" if topic in HISTORY_INTENTS else "decision" if topic in ("recommendation", "customer_deadline")
           else "outlook" if topic in ("weather", "snow", "weather_scenario") else "direct")
    return f"{HEADINGS[key]}\n\n{response}" if HEADINGS[key] else response
