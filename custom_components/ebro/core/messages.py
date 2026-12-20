"""messages.py — The car's messages in the cloud's message centre, and the three warnings read from them.

The official app keeps a message centre (`message-center/v1/…`, read in its code; seen working from EVbro on
15-12-2026, read only). The car's warnings land there as free text in the account's language: there are no codes
(every record says `senderType` SYSTEM and `level` NORMAL). EVbro reads it since 15-12-2026 and recognises three of
them by their Spanish text:

  * anti-theft alarm: «alarma antirrobo» in the title or the text. [DUDA] whether «Alarma antirrobo … activada» is
    the siren going off or only the alarm being armed (there are few of them, so it looks like the former).
  * people or animals left inside: «seres vivos» in the title or «personas o animales» in the text.
  * 12 V battery low: «nivel de bateria bajo» in the text, without «combustible».

None of the three has been checked by setting it off on purpose. [DUDA] whether an account in another language gets
them in that language (they would not be recognised then).

The records carry personal data (`mobile`, `receiverName`, the VIN half hidden in the text): never log them.
"""
from __future__ import annotations

from datetime import UTC, datetime
import html
import re
import unicodedata

from . import ebro_auth as A, wake
from .http import READ_TIMEOUT_S, bff_post

INBOX_PATH = "/message-center/v1/message/inbox/inboxs/C/pagingToC"
PAGE_SIZE = 20

ANTI_THEFT = "anti_theft"
OCCUPANT = "occupant"
LOW_12V = "low_12v"
EVENT_TYPES = (ANTI_THEFT, OCCUPANT, LOW_12V)

_TAG = re.compile(r"<[^>]*>")
_MASKED_VIN = re.compile(r"([A-Z0-9]+)\*+([A-Z0-9]+)")


def fetch(ctx) -> list[dict]:
    """The first page of the car's messages, newest first. Uses the access token as it is: it never signs in nor
    renews the session. `isSetRead` is always false: true would mark them as read in the official app too. BLOCKING."""
    headers = A.headers_post(INBOX_PATH, ctx=ctx, extra={
        "Authorization": f"Bearer {wake._access_token(ctx)}",
        "Content-Type": "application/json; charset=UTF-8",
        "Accept": "application/json, text/plain, */*"})
    body = {"messageTypeCode": "vehicleMessage", "isSetRead": False, "pageNo": 1, "pageSize": PAGE_SIZE}
    answer = bff_post(ctx, INBOX_PATH, body, headers=headers, timeout=READ_TIMEOUT_S)
    data = answer.get("data")
    records = data.get("records") if isinstance(data, dict) else None
    return [r for r in records if isinstance(r, dict)] if isinstance(records, list) else []


def _plain(text) -> str:
    """Lower case, without accents and without HTML."""
    text = html.unescape(_TAG.sub(" ", str(text or "")))
    return "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn").lower()


def classify(record: dict) -> str | None:
    """Which of the three warnings a message is, or None."""
    title, content = _plain(record.get("title")), _plain(record.get("content"))
    if "alarma antirrobo" in title or "alarma antirrobo" in content:
        return ANTI_THEFT
    if "seres vivos" in title or "personas o animales" in content:
        return OCCUPANT
    if "nivel de bateria bajo" in content and "combustible" not in content:
        return LOW_12V
    return None


def sent_at(record: dict) -> datetime | None:
    """`sendTime`: milliseconds since 1970, as text."""
    try:
        return datetime.fromtimestamp(int(str(record.get("sendTime")).strip()) / 1000, UTC)
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def is_for(record: dict, vin: str) -> bool:
    """Whether the message names this car. The text shows the VIN with asterisks in the middle: it is matched by the
    visible start and end. A message that names no car is taken as the account's only car's."""
    found = _MASKED_VIN.findall(f"{record.get('title') or ''} {record.get('content') or ''}")
    if not found:
        return True
    return any(vin.startswith(start) and vin.endswith(end) for start, end in found)
