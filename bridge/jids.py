"""WhatsApp JID hygiene.

A channel JID is `<digits>@newsletter` — nothing else.  whatsmeow treats any
dot in the user part as an AD-JID device marker (`user.agent:device`), so a
value such as `1203630...@newsletter` (an abbreviated example copied out of a
tool description) makes GOWA answer `500 invalid JID: unexpected number of
dots`.  Validate here, at the boundary, instead of discovering it in the
outbox after five retries.
"""
from __future__ import annotations

import re

_ZW = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u200e\u200f\u061c\ufeff"))
_MAX_DIGITS = 25


class InvalidJid(ValueError):
    """A recipient that cannot be a WhatsApp address."""


def _clean(raw) -> str:
    text = str(raw or "")
    text = text.translate(_ZW)
    text = text.replace("\u00a0", " ").strip()
    # Models and chat clients love to wrap values in quotes/brackets.
    return text.strip("\"'`<>").strip()


def normalize_channel_jid(raw) -> str:
    """Return canonical `<digits>@newsletter` or raise InvalidJid.

    Deliberately does NOT repair dotted/scientific values: stripping dots from
    `1.2036340975014453e+17` would invent a different channel.  A wrong JID is
    worse than a clear refusal.
    """
    text = _clean(raw)
    if not text:
        raise InvalidJid("channel JID is empty")
    if "@" not in text:
        raise InvalidJid(
            f"invalid channel JID {text!r}: expected <digits>@newsletter"
        )
    user, _, server = text.rpartition("@")
    if server.lower() != "newsletter":
        raise InvalidJid(
            f"invalid channel JID {text!r}: server must be @newsletter"
        )
    if not user:
        raise InvalidJid(f"invalid channel JID {text!r}: missing channel number")
    if not user.isdigit():
        if "." in user or "…" in text:
            raise InvalidJid(
                f"invalid channel JID {text!r}: the channel number must be "
                "digits only — dots/ellipsis are not part of a channel JID"
            )
        raise InvalidJid(
            f"invalid channel JID {text!r}: the channel number must be digits only"
        )
    if len(user) > _MAX_DIGITS:
        raise InvalidJid(
            f"invalid channel JID {text!r}: channel number is too long"
        )
    return f"{user}@newsletter"


def normalize_recipient(raw) -> str:
    """Validate a `wa_send` recipient: a phone number or any WhatsApp JID."""
    text = _clean(raw)
    if not text:
        raise InvalidJid("recipient is empty")
    if "@" in text:
        if text.lower().endswith("@newsletter"):
            return normalize_channel_jid(text)
        user, _, server = text.rpartition("@")
        if not user or not server:
            raise InvalidJid(f"invalid JID {text!r}")
        if "..." in user or "…" in text:
            raise InvalidJid(
                f"invalid JID {text!r}: looks like an abbreviated example, "
                "not a real WhatsApp address"
            )
        return f"{user}@{server}"
    if "..." in text or "…" in text:
        raise InvalidJid(
            f"invalid phone {text!r}: looks like an abbreviated example, "
            "not a real WhatsApp number"
        )
    digits = re.sub(r"[\s\-()]", "", text)
    if digits.startswith("+"):
        digits = digits[1:]
    if not digits.isdigit() or len(digits) < 6:
        raise InvalidJid(
            f"invalid phone {text!r}: expected digits with an optional +, "
            "e.g. +9665XXXXXXXX"
        )
    return text


def is_channel_jid(raw) -> bool:
    try:
        normalize_channel_jid(raw)
        return True
    except InvalidJid:
        return False
