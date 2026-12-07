"""Optional OpenAI intent selection; all shipping facts are handled locally."""

import json
import sqlite3
from contextlib import closing
from urllib.request import HTTPRedirectHandler, Request, build_opener

from src.education.assistant import INTENTS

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


def reserve(path, cap):
    """Atomically reserve one conservative cent per attempt, including failures."""
    with closing(sqlite3.connect(path, timeout=2)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("CREATE TABLE IF NOT EXISTS education_budget (id INTEGER PRIMARY KEY, cents INTEGER)")
        connection.execute("INSERT OR IGNORE INTO education_budget VALUES (1, 0)")
        return connection.execute(
            "UPDATE education_budget SET cents = cents + 1 WHERE id = 1 AND cents < ?", (cap,),
        ).rowcount == 1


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
