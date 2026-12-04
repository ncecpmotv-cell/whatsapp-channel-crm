"""CRM storage on one SQLite file — content pipeline, contacts, deals, metrics.

One file, one connection (shared with the bridge's outbox), stdlib only.
The public surface mirrors the old EspoClient so the rest of the bridge and
the MCP face barely change:

    find_contact_by_phone / create_contact / add_stream_note
    create_channel_post / update_channel_post / get_channel_post
    find_channel_post_by_message / list_ready_to_publish / ping

Content pipeline statuses: idea -> draft -> review -> scheduled -> publishing
-> published | failed. An agent may create drafts and propose a time; moving a
post into `scheduled` is a human approval (or an explicitly privileged token).
"""
from __future__ import annotations

import datetime as dt
import json
import math
import os
import re
import shutil
import struct
import time
import uuid
from typing import Any

from jids import normalize_channel_jid

SCHEMA = """
CREATE TABLE IF NOT EXISTS crm_contacts (
    id           TEXT PRIMARY KEY,
    phone        TEXT UNIQUE,
    jid          TEXT,
    name         TEXT,
    org          TEXT,
    stage        TEXT NOT NULL DEFAULT 'lead',
    tags         TEXT NOT NULL DEFAULT '',
    notes        TEXT,
    intent       TEXT NOT NULL DEFAULT '',
    priority     INTEGER NOT NULL DEFAULT 0,
    summary      TEXT,
    next_action  TEXT,
    next_action_at INTEGER,
    last_inbound INTEGER,
    last_outbound INTEGER,
    source_post_id TEXT,
    classified_at INTEGER,
    created_at   INTEGER NOT NULL,
    updated_at   INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS crm_posts (
    id           TEXT PRIMARY KEY,
    channel_jid  TEXT NOT NULL,
    title        TEXT,
    body         TEXT NOT NULL DEFAULT '',
    status       TEXT NOT NULL DEFAULT 'draft'
                 CHECK (status IN ('draft','scheduled','publishing','published','failed')),
    scheduled_at INTEGER,
    published_at INTEGER,
    message_id   TEXT,
    server_id    INTEGER,
    media_type   TEXT NOT NULL DEFAULT 'none',
    media_path   TEXT,
    meta         TEXT,
    views        INTEGER NOT NULL DEFAULT 0,
    forwards     INTEGER NOT NULL DEFAULT 0,
    reactions    INTEGER NOT NULL DEFAULT 0,
    last_error   TEXT,
    created_by   TEXT NOT NULL DEFAULT 'human',
    created_at   INTEGER NOT NULL,
    updated_at   INTEGER NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS crm_posts_message_id ON crm_posts(message_id)
    WHERE message_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS crm_posts_board ON crm_posts(status, updated_at);
CREATE INDEX IF NOT EXISTS crm_posts_status_order
    ON crm_posts(status, COALESCE(scheduled_at, published_at, updated_at) DESC);
CREATE TABLE IF NOT EXISTS crm_messages (
    id          TEXT PRIMARY KEY,
    contact_id  TEXT,
    direction   TEXT NOT NULL,
    message_id  TEXT UNIQUE,
    body        TEXT,
    media_type  TEXT,
    context_post_id TEXT,
    at          INTEGER NOT NULL,
    read        INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS crm_messages_contact ON crm_messages(contact_id, at DESC);
CREATE INDEX IF NOT EXISTS crm_contacts_last ON crm_contacts(last_inbound DESC);
CREATE INDEX IF NOT EXISTS crm_contacts_sort
    ON crm_contacts(COALESCE(last_inbound, updated_at) DESC);
CREATE TABLE IF NOT EXISTS crm_deals (
    id             TEXT PRIMARY KEY,
    contact_id     TEXT,
    title          TEXT NOT NULL,
    value          REAL,
    currency       TEXT NOT NULL DEFAULT 'SAR',
    stage          TEXT NOT NULL DEFAULT 'new',
    next_action_at INTEGER,
    notes          TEXT,
    created_at     INTEGER NOT NULL,
    updated_at     INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS crm_activities (
    id         TEXT PRIMARY KEY,
    contact_id TEXT,
    deal_id    TEXT,
    type       TEXT NOT NULL DEFAULT 'note',
    at         INTEGER NOT NULL,
    due_at     INTEGER,
    body       TEXT,
    done       INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS crm_activities_due ON crm_activities(due_at) WHERE done = 0;
CREATE TABLE IF NOT EXISTS crm_stats (
    post_id    TEXT NOT NULL,
    day        TEXT NOT NULL,
    views      INTEGER NOT NULL DEFAULT 0,
    forwards   INTEGER NOT NULL DEFAULT 0,
    reactions  INTEGER NOT NULL DEFAULT 0,
    captured_at INTEGER NOT NULL,
    PRIMARY KEY (post_id, day)
);
CREATE TABLE IF NOT EXISTS crm_notifications (
    id         TEXT PRIMARY KEY,
    kind       TEXT NOT NULL,
    title      TEXT NOT NULL,
    body       TEXT,
    link       TEXT,
    at         INTEGER NOT NULL,
    read       INTEGER NOT NULL DEFAULT 0,
    dedupe_key TEXT UNIQUE
);
CREATE INDEX IF NOT EXISTS crm_notifications_unread ON crm_notifications(read, at DESC);
CREATE INDEX IF NOT EXISTS crm_notifications_recent ON crm_notifications(at DESC);
CREATE TABLE IF NOT EXISTS crm_chat (
    id      TEXT PRIMARY KEY,
    role    TEXT NOT NULL,
    content TEXT NOT NULL,
    at      INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS crm_runs (
    id TEXT PRIMARY KEY,
    at INTEGER NOT NULL,
    mode TEXT NOT NULL DEFAULT '',
    idea TEXT NOT NULL DEFAULT '',
    steps INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'proposed'
);
CREATE INDEX IF NOT EXISTS crm_runs_at ON crm_runs(at DESC);
CREATE TABLE IF NOT EXISTS crm_angles (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    url TEXT NOT NULL UNIQUE,
    source TEXT NOT NULL DEFAULT '',
    angle TEXT NOT NULL DEFAULT '',
    score REAL NOT NULL DEFAULT 0,
    novelty REAL NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'new',
    post_id TEXT,
    created_at INTEGER NOT NULL,
    decided_at INTEGER
);
CREATE INDEX IF NOT EXISTS crm_angles_status ON crm_angles(status, created_at DESC);
CREATE TABLE IF NOT EXISTS crm_plans (
    id          TEXT PRIMARY KEY,
    week_start  TEXT NOT NULL,
    title       TEXT NOT NULL DEFAULT '',
    notes       TEXT,
    status      TEXT NOT NULL DEFAULT 'proposed',
    created_at  INTEGER NOT NULL,
    updated_at  INTEGER NOT NULL,
    approved_at INTEGER
);
CREATE UNIQUE INDEX IF NOT EXISTS crm_plans_week ON crm_plans(week_start);
CREATE TABLE IF NOT EXISTS crm_plan_items (
    id       TEXT PRIMARY KEY,
    plan_id  TEXT NOT NULL,
    position INTEGER NOT NULL,
    title    TEXT NOT NULL,
    body     TEXT NOT NULL DEFAULT '',
    kind     TEXT NOT NULL DEFAULT 'text',
    goal     TEXT,
    slot_at  INTEGER,
    post_id  TEXT
);
CREATE INDEX IF NOT EXISTS crm_plan_items_plan ON crm_plan_items(plan_id, position);
CREATE TABLE IF NOT EXISTS crm_channel_daily (
    day         TEXT PRIMARY KEY,
    subscribers INTEGER,
    posts       INTEGER NOT NULL DEFAULT 0,
    views       INTEGER NOT NULL DEFAULT 0,
    captured_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS crm_channel_info (
    jid         TEXT PRIMARY KEY,
    name        TEXT,
    subscribers INTEGER,
    invite      TEXT,
    picture     TEXT,
    fetched_at  INTEGER
);
"""

STAGES = ("draft", "scheduled", "publishing", "published", "failed")
LEGACY_STATUSES = {"idea": "draft", "review": "draft"}
DEAL_STAGES = ("new", "contacted", "proposal", "negotiation", "won", "lost")
CONTACT_STAGES = ("lead", "qualified", "customer", "partner", "cold")
CONTACT_INTENTS = ("استفسار", "تعاون", "دعم", "فرصة", "شكوى", "أخرى")
EMOJI_RE = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF]")


def _now() -> int:
    return int(time.time())


def _tz_offset() -> int:
    try:
        return int(os.environ.get("TZ_OFFSET", "0"))
    except ValueError:
        return 0


def _row(row) -> dict | None:
    return dict(row) if row is not None else None


_AR_STOP = {
    "في", "من", "على", "الى", "عن", "مع", "هذا", "هذه", "ذلك", "التي", "الذي",
    "ثم", "قد", "لا", "ما", "ان", "كان", "كانت", "هو", "هي", "هم", "كل", "بعض",
    "حتى", "بعد", "قبل", "بين", "عند", "لدى", "كما", "لكن", "ولا", "وهو", "وهي",
    "عبر", "خلال", "حول", "نحو", "دون", "سوى", "الا", "ايضا", "جدا", "كذلك",
    "حيث", "الان", "اليوم", "الله", "باذن", "انشالله", "سبحانه", "صلى", "عليه",
    "وسلم", "يارب", "الحمد", "شكرا", "ممكن", "يوجد", "هناك", "اخر", "اول",
    "the", "and", "for", "with", "that", "this", "from", "your", "you", "are",
}
_DIACRITICS = re.compile(r"[\u064B-\u0652\u0670\u0640]")


def _norm_ar(text: str) -> str:
    """Lowercase Arabic normalisation for matching: hamza, alef maqsura, taa marbuta."""
    text = _DIACRITICS.sub("", text or "")
    for src, dst in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ى", "ي"), ("ة", "ه")):
        text = text.replace(src, dst)
    return text.lower()


def _stem_ar(word: str) -> str:
    """Very light Arabic stemming: the definite article and common plurals.

    Enough to make «المنتجات» find «منتجات» and «منتج»; not a morphological analyser.
    """
    if word.startswith("ال") and len(word) > 4:
        word = word[2:]
    for suffix in ("ات", "ون", "ين", "ان", "ها", "هم", "نا", "ية"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[: -len(suffix)]
    return word


def _tokens(text: str) -> list[str]:
    """Letters only: the Arabic block contains punctuation (، ؟) that \\w would keep."""
    words = re.findall(r"[^\W\d_]+", _norm_ar(text))
    return [_stem_ar(w) for w in words if len(w) >= 3 and w not in _AR_STOP]


def _bigrams(tokens: list[str]) -> list[str]:
    return [f"{a} {b}" for a, b in zip(tokens, tokens[1:], strict=False)]


class CrmClient:
    """SQLite-backed CRM. Shares the bridge Store's connection and lock."""

    MEDIA_EXTS = {
        "image": {".png", ".jpg", ".jpeg", ".webp", ".gif"},
        "video": {".mp4", ".mov", ".webm"},
        "audio": {".mp3", ".ogg", ".m4a", ".wav"},
        "file": {".pdf", ".zip", ".docx", ".xlsx", ".csv", ".txt"},
    }
    MEDIA_MAX = 20 * 1024 * 1024

    def __init__(self, store, tz_offset: int = 3, media_dir: str = ""):
        self.store = store
        self.tz_offset = int(tz_offset)
        self.media_dir = os.path.expanduser(media_dir or "~/crm/var/media")
        self.pusher: Any = None  # set by Bridge; PushNotifier or None
        self._conn = store.conn
        self._lock = store.lock
        with self._lock:
            self._conn.executescript(SCHEMA)
            # one-way migration: legacy stages collapse into draft
            for old, new in LEGACY_STATUSES.items():
                self._conn.execute(
                    "UPDATE crm_posts SET status = ? WHERE status = ?", (new, old))
            columns = {row[1] for row in self._conn.execute("PRAGMA table_info(crm_posts)")}
            if "meta" not in columns:
                self._conn.execute("ALTER TABLE crm_posts ADD COLUMN meta TEXT")
            if "variant_of" not in columns:
                self._conn.execute("ALTER TABLE crm_posts ADD COLUMN variant_of TEXT")
            contact_columns = {row[1] for row in self._conn.execute(
                "PRAGMA table_info(crm_contacts)")}
            for column, ddl in (
                    ("intent", "TEXT NOT NULL DEFAULT ''"),
                    ("priority", "INTEGER NOT NULL DEFAULT 0"),
                    ("summary", "TEXT"),
                    ("next_action", "TEXT"),
                    ("next_action_at", "INTEGER"),
                    ("last_outbound", "INTEGER"),
                    ("source_post_id", "TEXT"),
                    ("classified_at", "INTEGER")):
                if column not in contact_columns:
                    self._conn.execute(f"ALTER TABLE crm_contacts ADD COLUMN {column} {ddl}")
            message_columns = {row[1] for row in self._conn.execute(
                "PRAGMA table_info(crm_messages)")}
            if "context_post_id" not in message_columns:
                self._conn.execute("ALTER TABLE crm_messages ADD COLUMN context_post_id TEXT")
            self._conn.executescript("""
                CREATE INDEX IF NOT EXISTS crm_contacts_intent ON crm_contacts(intent);
                CREATE INDEX IF NOT EXISTS crm_contacts_next ON crm_contacts(next_action_at)
                    WHERE next_action_at IS NOT NULL;
                CREATE INDEX IF NOT EXISTS crm_messages_unread ON crm_messages(read, at)
                    WHERE direction = 'in';
                CREATE INDEX IF NOT EXISTS crm_messages_context ON crm_messages(context_post_id)
                    WHERE context_post_id IS NOT NULL;
                CREATE INDEX IF NOT EXISTS crm_deals_contact ON crm_deals(contact_id);
            """)
            self._conn.commit()

    # ------------------------------------------------------------------
    # plumbing
    # ------------------------------------------------------------------
    def _exec(self, sql: str, params: tuple = ()):
        with self._lock:
            cur = self._conn.execute(sql, params)
            self._conn.commit()
            return cur

    def _all(self, sql: str, params: tuple = ()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, params).fetchall()]

    def _one(self, sql: str, params: tuple = ()) -> dict | None:
        with self._lock:
            return _row(self._conn.execute(sql, params).fetchone())

    def ping(self) -> bool:
        try:
            self._one("SELECT 1 AS ok")
            return True
        except Exception:  # noqa: BLE001
            return False

    # ------------------------------------------------------------------
    # contacts
    # ------------------------------------------------------------------
    def find_contact_by_phone(self, phone: str) -> dict | None:
        return self._one("SELECT * FROM crm_contacts WHERE phone = ?", (phone,))

    def get_contact(self, contact_id: str) -> dict | None:
        return self._one("SELECT * FROM crm_contacts WHERE id = ?", (contact_id,))

    def create_contact(self, phone: str, first_name: str = "", last_name: str = "",
                       org: str = "", jid: str = "") -> dict:
        name = " ".join(p for p in (first_name, last_name) if p).strip() or phone
        contact_id = uuid.uuid4().hex[:12]
        ts = _now()
        self._exec(
            "INSERT INTO crm_contacts (id, phone, jid, name, org, created_at, updated_at, last_inbound) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (contact_id, phone, jid or None, name, org, ts, ts, ts),
        )
        return self.get_contact(contact_id) or {}

    def upsert_contact(self, phone: str, name: str | None = None, org: str | None = None,
                       stage: str | None = None, tags: list[str] | None = None,
                       notes: str | None = None) -> dict:
        existing = self.find_contact_by_phone(phone)
        if not existing:
            rec = self.create_contact(phone, first_name=name or "")
            existing = rec
        fields, params = [], []
        if name:
            fields.append("name = ?")
            params.append(name)
        if org:
            fields.append("org = ?")
            params.append(org)
        if stage and stage in CONTACT_STAGES:
            fields.append("stage = ?")
            params.append(stage)
        if tags is not None:
            fields.append("tags = ?")
            params.append(",".join(tags))
        if notes:
            fields.append("notes = ?")
            params.append(notes)
        if fields:
            fields.append("updated_at = ?")
            params.append(_now())
            params.append(existing["id"])
            self._exec(f"UPDATE crm_contacts SET {', '.join(fields)} WHERE id = ?", tuple(params))
        return self.get_contact(existing["id"]) or existing

    def touch_inbound(self, contact_id: str) -> None:
        self._exec("UPDATE crm_contacts SET last_inbound = ?, updated_at = ? WHERE id = ?",
                   (_now(), _now(), contact_id))

    def list_contacts(self, q: str | None = None, limit: int = 200,
                      intent: str | None = None, stage: str | None = None,
                      unread: bool = False) -> list[dict]:
        clauses, params = [], []
        if q:
            like = f"%{q}%"
            clauses.append("(name LIKE ? OR phone LIKE ? OR org LIKE ? OR tags LIKE ?)")
            params.extend([like, like, like, like])
        if intent:
            clauses.append("intent = ?")
            params.append(intent)
        if stage:
            clauses.append("stage = ?")
            params.append(stage)
        if unread:
            clauses.append(
                "EXISTS (SELECT 1 FROM crm_messages m WHERE m.contact_id = crm_contacts.id "
                "AND m.direction = 'in' AND m.read = 0)")
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        params.append(limit)
        return self._all(
            f"""SELECT c.*,
                   (SELECT COUNT(*) FROM crm_messages m WHERE m.contact_id = c.id
                    AND m.direction = 'in' AND m.read = 0) AS unread,
                   (SELECT body FROM crm_messages m WHERE m.contact_id = c.id
                    ORDER BY m.at DESC LIMIT 1) AS last_message,
                   (SELECT at FROM crm_messages m WHERE m.contact_id = c.id
                    ORDER BY m.at DESC LIMIT 1) AS last_message_at
                FROM crm_contacts c {where}
                ORDER BY COALESCE(c.last_inbound, c.updated_at) DESC LIMIT ?""",
            tuple(params))

    def update_contact_profile(self, contact_id: str, **fields) -> dict:
        """Classification/identity fields. Empty strings clear; invalid stages are refused."""
        existing = self.get_contact(contact_id)
        if not existing:
            raise ValueError("العميل غير موجود")
        columns, params = [], []
        for key, column in (("name", "name"), ("org", "org"), ("notes", "notes"),
                            ("summary", "summary"), ("next_action", "next_action"),
                            ("intent", "intent"), ("source_post_id", "source_post_id")):
            if key in fields:
                value = (fields.get(key) or "").strip() or None
                columns.append(f"{column} = ?")
                params.append(value)
        if "stage" in fields and fields["stage"]:
            if fields["stage"] not in CONTACT_STAGES:
                raise ValueError("مرحلة غير معروفة")
            columns.append("stage = ?")
            params.append(fields["stage"])
        if "priority" in fields and fields["priority"] is not None:
            priority = max(0, min(3, int(fields["priority"])))
            columns.append("priority = ?")
            params.append(priority)
        if "tags" in fields:
            tags = fields["tags"]
            if isinstance(tags, (list, tuple)):
                tags = ",".join(str(t).strip() for t in tags if str(t).strip())
            columns.append("tags = ?")
            params.append((tags or "").strip())
        if "next_action_at" in fields:
            columns.append("next_action_at = ?")
            params.append(int(fields["next_action_at"]) if fields["next_action_at"] else None)
        if not columns:
            return existing
        columns.append("updated_at = ?")
        params.append(_now())
        if any(k in fields for k in ("intent", "priority", "summary", "stage")):
            columns.append("classified_at = ?")
            params.append(_now())
        params.append(contact_id)
        self._exec(f"UPDATE crm_contacts SET {', '.join(columns)} WHERE id = ?", tuple(params))
        return self.get_contact(contact_id) or existing

    def contact_digest(self, limit: int = 25, unclassified_only: bool = True,
                       unread_only: bool = False) -> list[dict]:
        """Compact customer rows for the agent: identity + last message + counters."""
        clauses = []
        if unclassified_only:
            clauses.append("COALESCE(c.intent, '') = ''")
        if unread_only:
            clauses.append(
                "EXISTS (SELECT 1 FROM crm_messages m WHERE m.contact_id = c.id "
                "AND m.direction = 'in' AND m.read = 0)")
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = self._all(f"""
            SELECT c.id, c.name, c.phone, c.org, c.stage, c.intent, c.priority,
                   c.tags, c.summary, c.next_action, c.next_action_at,
                   c.last_inbound, c.last_outbound, c.source_post_id,
                   (SELECT COUNT(*) FROM crm_messages m WHERE m.contact_id = c.id
                    AND m.direction = 'in' AND m.read = 0) AS unread,
                   (SELECT body FROM crm_messages m WHERE m.contact_id = c.id
                    ORDER BY m.at DESC LIMIT 1) AS last_message,
                   (SELECT at FROM crm_messages m WHERE m.contact_id = c.id
                    ORDER BY m.at DESC LIMIT 1) AS last_message_at,
                   (SELECT COUNT(*) FROM crm_deals d WHERE d.contact_id = c.id) AS deals
            FROM crm_contacts c {where}
            ORDER BY c.priority DESC, COALESCE(c.last_inbound, c.updated_at) DESC
            LIMIT ?""", (max(1, min(100, limit)),))
        for row in rows:
            row["last_message"] = (row.get("last_message") or "")[:180]
        return rows

    def contact_detail(self, contact_id: str) -> dict | None:
        contact = self.get_contact(contact_id)
        if not contact:
            return None
        messages = self.list_messages(contact_id, 200, ascending=True)
        for message in messages:
            if message.get("context_post_id"):
                post = self.get_channel_post(message["context_post_id"])
                message["context_title"] = (post or {}).get("title") or ""
        return {
            "contact": contact,
            "messages": messages,
            "deals": self.deals_for_contact(contact_id),
            "activities": self._all(
                "SELECT * FROM crm_activities WHERE contact_id = ? ORDER BY at DESC LIMIT 30",
                (contact_id,)),
        }

    def deals_for_contact(self, contact_id: str) -> list[dict]:
        return self._all(
            "SELECT * FROM crm_deals WHERE contact_id = ? ORDER BY updated_at DESC",
            (contact_id,))

    def customer_stats(self, days: int = 30) -> dict:
        since = _now() - max(1, days) * 86400
        total = self._one("SELECT COUNT(*) AS n FROM crm_contacts") or {"n": 0}
        new = self._one("SELECT COUNT(*) AS n FROM crm_contacts WHERE created_at >= ?",
                        (since,)) or {"n": 0}
        unread = self._one(
            "SELECT COUNT(*) AS n FROM crm_messages WHERE direction='in' AND read=0") or {"n": 0}
        unread_contacts = self._one(
            "SELECT COUNT(DISTINCT contact_id) AS n FROM crm_messages "
            "WHERE direction='in' AND read=0") or {"n": 0}
        oldest = self._one(
            "SELECT MIN(at) AS at FROM crm_messages WHERE direction='in' AND read=0") or {}
        classified = self._one(
            "SELECT COUNT(*) AS n FROM crm_contacts WHERE COALESCE(intent,'') <> ''") or {"n": 0}
        deals_open = self._one(
            "SELECT COUNT(*) AS n FROM crm_deals WHERE stage NOT IN ('won','lost')") or {"n": 0}
        deals_won = self._one(
            "SELECT COUNT(*) AS n FROM crm_deals WHERE stage='won'") or {"n": 0}
        pairs = self._all("""
            SELECT c.id,
                   (SELECT MIN(at) FROM crm_messages WHERE contact_id=c.id AND direction='in') AS first_in,
                   (SELECT MIN(at) FROM crm_messages WHERE contact_id=c.id AND direction='out') AS first_out
            FROM crm_contacts c""")
        gaps = [p["first_out"] - p["first_in"] for p in pairs
                if p["first_in"] and p["first_out"] is not None
                and p["first_out"] >= p["first_in"]]
        with_inbound = sum(1 for p in pairs if p["first_in"])
        return {
            "days": days,
            "total_contacts": int(total["n"]),
            "new_contacts": int(new["n"]),
            "classified": int(classified["n"]),
            "unread_messages": int(unread["n"]),
            "unread_contacts": int(unread_contacts["n"]),
            "oldest_unread_at": oldest.get("at"),
            "deals_open": int(deals_open["n"]),
            "deals_won": int(deals_won["n"]),
            "avg_response_seconds": int(sum(gaps) / len(gaps)) if gaps else None,
            "response_rate_pct": round(len(gaps) * 100 / with_inbound, 1) if with_inbound else 0,
        }

    def mark_contact_read(self, contact_id: str) -> int:
        cur = self._exec(
            "UPDATE crm_messages SET read=1 WHERE contact_id=? AND direction='in' AND read=0",
            (contact_id,))
        return cur.rowcount

    def mark_message_read(self, message_id: str) -> int:
        cur = self._exec("UPDATE crm_messages SET read=1 WHERE id=?", (message_id,))
        return cur.rowcount

    def mark_all_read(self) -> int:
        cur = self._exec(
            "UPDATE crm_messages SET read=1 WHERE direction='in' AND read=0")
        return cur.rowcount

    def add_outbound(self, contact_id: str, body: str, media_type: str = "none") -> dict:
        result = self.add_message(contact_id, "out", body, media_type=media_type, read=True)
        self._exec("UPDATE crm_contacts SET last_outbound=?, updated_at=? WHERE id=?",
                   (_now(), _now(), contact_id))
        return result

    # ------------------------------------------------------------------
    # timeline
    # ------------------------------------------------------------------
    def add_message(self, contact_id: str | None, direction: str, body: str,
                    message_id: str | None = None, media_type: str | None = None,
                    at: int | None = None, read: bool = False,
                    context_post_id: str | None = None) -> dict:
        mid = uuid.uuid4().hex[:12]
        self._exec(
            "INSERT OR IGNORE INTO crm_messages (id, contact_id, direction, message_id, body, "
            "media_type, context_post_id, at, read) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (mid, contact_id, direction, message_id, body, media_type, context_post_id,
             at or _now(), 1 if read else 0),
        )
        if direction == "in" and contact_id:
            self.touch_inbound(contact_id)
        return {"id": mid}

    def list_messages(self, contact_id: str, limit: int = 50,
                      ascending: bool = False) -> list[dict]:
        order = "ASC" if ascending else "DESC"
        return self._all(
            f"SELECT * FROM crm_messages WHERE contact_id = ? "
            f"ORDER BY at {order}, rowid {order} LIMIT ?",
            (contact_id, limit),
        )

    def unread_count(self) -> int:
        row = self._one("SELECT COUNT(*) AS n FROM crm_messages WHERE direction='in' AND read=0")
        return int(row["n"]) if row else 0

    def add_stream_note(self, entity_type: str, entity_id: str, text: str) -> dict:
        note_id = uuid.uuid4().hex[:12]
        self._exec(
            "INSERT INTO crm_activities (id, contact_id, type, at, body) VALUES (?, ?, 'note', ?, ?)",
            (note_id, entity_id if entity_type in ("Contact", "crm_contacts") else None, _now(), text),
        )
        return {"id": note_id, "type": "note"}

    def add_activity(self, contact_id: str | None, type_: str, body: str,
                     due_at: int | None = None, deal_id: str | None = None) -> dict:
        aid = uuid.uuid4().hex[:12]
        self._exec(
            "INSERT INTO crm_activities (id, contact_id, deal_id, type, at, due_at, body) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (aid, contact_id, deal_id, type_, _now(), due_at, body),
        )
        return {"id": aid}

    def followups(self, days: int = 0, limit: int = 50) -> list[dict]:
        horizon = _now() + max(0, days) * 86400
        return self._all(
            "SELECT a.*, c.name AS contact_name, c.phone AS contact_phone, d.title AS deal_title "
            "FROM crm_activities a LEFT JOIN crm_contacts c ON c.id = a.contact_id "
            "LEFT JOIN crm_deals d ON d.id = a.deal_id "
            "WHERE a.done = 0 AND a.due_at IS NOT NULL AND a.due_at <= ? "
            "ORDER BY a.due_at ASC LIMIT ?",
            (horizon, limit),
        )

    def complete_activity(self, activity_id: str) -> bool:
        cur = self._exec("UPDATE crm_activities SET done = 1 WHERE id = ?", (activity_id,))
        return cur.rowcount > 0

    # ------------------------------------------------------------------
    # deals
    # ------------------------------------------------------------------
    def upsert_deal(self, title: str, contact_id: str | None = None, value: float | None = None,
                    stage: str | None = None, next_action_at: int | None = None,
                    notes: str | None = None, deal_id: str | None = None) -> dict:
        ts = _now()
        if deal_id:
            fields, params = [], []
            for col, val in (("title", title), ("value", value), ("stage", stage),
                             ("next_action_at", next_action_at), ("notes", notes)):
                if val is not None:
                    fields.append(f"{col} = ?")
                    params.append(val)
            fields.append("updated_at = ?")
            params.append(ts)
            params.append(deal_id)
            self._exec(f"UPDATE crm_deals SET {', '.join(fields)} WHERE id = ?", tuple(params))
            return self._one("SELECT * FROM crm_deals WHERE id = ?", (deal_id,)) or {}
        new_id = uuid.uuid4().hex[:12]
        self._exec(
            "INSERT INTO crm_deals (id, contact_id, title, value, stage, next_action_at, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (new_id, contact_id, title, value, stage if stage in DEAL_STAGES else "new",
             next_action_at, notes, ts, ts),
        )
        return self._one("SELECT * FROM crm_deals WHERE id = ?", (new_id,)) or {}

    def list_deals(self, stage: str | None = None, limit: int = 200) -> list[dict]:
        if stage:
            return self._all(
                "SELECT d.*, c.name AS contact_name FROM crm_deals d "
                "LEFT JOIN crm_contacts c ON c.id = d.contact_id "
                "WHERE d.stage = ? ORDER BY d.updated_at DESC LIMIT ?", (stage, limit))
        return self._all(
            "SELECT d.*, c.name AS contact_name FROM crm_deals d "
            "LEFT JOIN crm_contacts c ON c.id = d.contact_id "
            "ORDER BY d.updated_at DESC LIMIT ?", (limit,))

    # ------------------------------------------------------------------
    # content pipeline
    # ------------------------------------------------------------------
    def create_channel_post(self, fields: dict) -> dict:
        """Create a post. Status is clamped unless the caller is privileged.

        Accepts both the legacy Espo field names (name/channelJid/status) and
        the new ones (title/channel_jid/status).
        """
        channel = fields.get("channel_jid") or fields.get("channelJid") or ""
        if not channel:
            raise ValueError("channel_jid is required")
        channel = normalize_channel_jid(channel)
        title = fields.get("title") or fields.get("name") or ""
        body = fields.get("body") or ""
        status = fields.get("status") or "draft"
        if status in ("New", ""):
            status = "draft"
        if status not in STAGES:
            status = "draft"
        post_id = uuid.uuid4().hex[:12]
        ts = _now()
        self._exec(
            "INSERT INTO crm_posts (id, channel_jid, title, body, status, scheduled_at, media_type, "
            "media_path, meta, created_by, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (post_id, channel, title, body, status, fields.get("scheduled_at"),
             fields.get("media_type") or "none", fields.get("media_path"), fields.get("meta"),
             fields.get("created_by") or "human", ts, ts),
        )
        return self.get_channel_post(post_id) or {}

    def update_channel_post(self, post_id: str, fields: dict, allowed_statuses: tuple | None = None) -> dict:
        mapping = {
            "status": "status", "title": "title", "name": "title", "body": "body",
            "scheduled_at": "scheduled_at", "published_at": "published_at",
            "message_id": "message_id", "messageId": "message_id",
            "server_id": "server_id", "serverId": "server_id",
            "views": "views", "viewsCount": "views",
            "forwards": "forwards", "forwardsCount": "forwards",
            "reactions": "reactions", "reactionsCount": "reactions",
            "last_error": "last_error", "lastError": "last_error",
            "media_type": "media_type", "media_path": "media_path", "meta": "meta",
        }
        sets, params = [], []
        for key, value in fields.items():
            column = mapping.get(key)
            if not column:
                continue
            if column == "status":
                if value not in STAGES:
                    continue
                if allowed_statuses is not None and value not in allowed_statuses:
                    raise PermissionError(
                        f"status '{value}' needs human approval (allowed: {', '.join(allowed_statuses)})"
                    )
            sets.append(f"{column} = ?")
            params.append(value)
        if not sets:
            return self.get_channel_post(post_id) or {}
        sets.append("updated_at = ?")
        params.append(_now())
        params.append(post_id)
        self._exec(f"UPDATE crm_posts SET {', '.join(sets)} WHERE id = ?", tuple(params))
        return self.get_channel_post(post_id) or {}

    # Drafts were never sent; cancelled items are already out of the way.
    # Published posts belong to the channel, and scheduled/publishing ones are
    # in flight — cancel first, then delete.
    DELETABLE = ("draft", "failed")

    def _label(self, post: dict) -> str:
        """A short human name for a post, used in notifications."""
        title = (post.get("title") or "").strip()
        if title:
            return title[:60]
        body = " ".join((post.get("body") or "").split())
        return (body[:60] or post.get("id", ""))

    def cancel_post(self, post_id: str) -> dict:
        """Mark as cancelled (ملغى): keeps the record, stops any queued send."""
        post = self.get_channel_post(post_id)
        if not post:
            raise ValueError("المنشور غير موجود")
        if post["status"] == "published":
            raise PermissionError("لا يمكن إلغاء منشور منشور على القناة")
        self._exec("DELETE FROM outbox WHERE ref = ? AND status = 'pending'", (post_id,))
        result = self.update_channel_post(
            post_id, {"status": "failed", "last_error": "أُلغي يدويًا"},
            allowed_statuses=("draft", "scheduled", "publishing", "failed"),
        )
        self.notify("content", "أُلغي عنصر", f"«{self._label(post)}» لن يُنشر.",
                    f"/ui/post/{post_id}")
        return result

    def restore_post(self, post_id: str) -> dict:
        """Bring a cancelled post back to draft."""
        result = self.update_channel_post(
            post_id, {"status": "draft", "last_error": "", "scheduled_at": None},
            allowed_statuses=("draft",),
        )
        post = self.get_channel_post(post_id) or {}
        self.notify("content", "أُعيد كمسودة", f"«{self._label(post)}» عاد إلى المسودات.",
                    f"/ui/post/{post_id}")
        return result

    def delete_post(self, post_id: str) -> dict:
        """Permanently remove a cancelled post."""
        post = self.get_channel_post(post_id)
        if not post:
            raise ValueError("المنشور غير موجود")
        if post["status"] == "published":
            raise PermissionError("لا يمكن حذف منشور منشور على القناة")
        if post["status"] not in self.DELETABLE:
            raise PermissionError("ألغِ العنصر أولًا ثم احذفه نهائيًا")
        self._exec("DELETE FROM outbox WHERE ref = ? AND status IN ('pending','failed')", (post_id,))
        self._exec("DELETE FROM crm_stats WHERE post_id = ?", (post_id,))
        self._exec("DELETE FROM crm_posts WHERE id = ?", (post_id,))
        self.notify("content", "حُذف عنصر",
                    f"«{self._label(post)}» حُذف نهائيًا.", "/ui/content")
        return {"id": post_id, "deleted": True}

    def get_channel_post(self, post_id: str) -> dict | None:
        return self._one("SELECT * FROM crm_posts WHERE id = ?", (post_id,))

    def find_channel_post_by_message(self, message_id: str) -> dict | None:
        return self._one("SELECT * FROM crm_posts WHERE message_id = ?", (message_id,))

    def find_post_by_server_id(self, server_id: int) -> dict | None:
        return self._one("SELECT * FROM crm_posts WHERE server_id = ?", (server_id,))

    def list_posts(self, status: str | None = None, limit: int = 100,
                   offset: int = 0) -> list[dict]:
        if status:
            return self._all(
                "SELECT * FROM crm_posts WHERE status = ? ORDER BY "
                "COALESCE(scheduled_at, published_at, updated_at) DESC LIMIT ? OFFSET ?",
                (status, limit, max(0, offset)))
        return self._all(
            "SELECT * FROM crm_posts ORDER BY COALESCE(scheduled_at, published_at, updated_at) DESC "
            "LIMIT ? OFFSET ?", (limit, max(0, offset)))

    def due_posts(self, limit: int = 10) -> list[dict]:
        return self._all(
            "SELECT * FROM crm_posts WHERE status = 'scheduled' AND scheduled_at IS NOT NULL "
            "AND scheduled_at <= ? ORDER BY scheduled_at ASC LIMIT ?", (_now(), limit))

    def list_ready_to_publish(self, limit: int = 10) -> list[dict]:
        """Legacy name used by the outbox poller."""
        return self.due_posts(limit)

    def claim_post(self, post_id: str) -> bool:
        """Atomically move one scheduled post into publishing.

        `publishing` must NOT be claimable again: two drains racing on the same
        outbox row used to both pass this check and send the post twice.
        """
        cur = self._exec(
            "UPDATE crm_posts SET status='publishing', updated_at=? "
            "WHERE id=? AND status='scheduled'",
            (_now(), post_id))
        return cur.rowcount > 0

    def release_post(self, post_id: str) -> None:
        """Return a claimed post to the queue so the outbox can retry it."""
        self._exec(
            "UPDATE crm_posts SET status='scheduled', updated_at=? "
            "WHERE id=? AND status='publishing'", (_now(), post_id))

    def mark_published(self, post_id: str, message_id: str | None = None) -> None:
        fields = {"status": "published", "published_at": _now(), "last_error": None}
        if message_id:
            fields["message_id"] = message_id
        self.update_channel_post(post_id, fields)
        post = self.get_channel_post(post_id) or {}
        self.notify("publish", "تم النشر",
                    f"«{self._label(post)}» نُشر على القناة.",
                    f"/ui/post/{post_id}", dedupe_key=f"published:{post_id}")

    def mark_failed(self, post_id: str, error: str) -> None:
        self.update_channel_post(post_id, {"status": "failed", "last_error": error[:1000]})
        post = self.get_channel_post(post_id) or {}
        self.notify("publish", "فشل النشر",
                    f"«{self._label(post)}»: {error.strip()[:140]}",
                    f"/ui/post/{post_id}", dedupe_key=f"failed:{post_id}:{error[:40]}")

    def schedule_post(self, post_id: str, at: int, approved: bool) -> dict:
        status = "scheduled" if approved else "draft"
        result = self.update_channel_post(
            post_id, {"status": status, "scheduled_at": at},
            allowed_statuses=("draft", "scheduled", "failed"),
        )
        if approved:
            post = self.get_channel_post(post_id) or {}
            when = time.strftime("%Y-%m-%d %H:%M", time.localtime(at + self.tz_offset * 3600))
            self.notify("content", "تمت الجدولة",
                        f"«{self._label(post)}» سيُنشر في {when}.",
                        f"/ui/post/{post_id}", dedupe_key=f"scheduled:{post_id}:{at}")
        return result

    def count_posts(self, status: str | None = None) -> int:
        if status:
            row = self._one("SELECT COUNT(*) AS n FROM crm_posts WHERE status = ?", (status,))
        else:
            row = self._one("SELECT COUNT(*) AS n FROM crm_posts")
        return int((row or {}).get("n") or 0)

    # ------------------------------------------------------------------
    # metrics
    # ------------------------------------------------------------------
    def update_counters(self, post_id: str, views: int | None, forwards: int | None,
                        reactions: int | None, server_id: int | None = None) -> None:
        fields = {}
        if views is not None:
            fields["views"] = views
        if forwards is not None:
            fields["forwards"] = forwards
        if reactions is not None:
            fields["reactions"] = reactions
        if server_id is not None:
            fields["server_id"] = server_id
        if fields:
            self.update_channel_post(post_id, fields)

    def channel_metrics(self, days: int = 7) -> dict:
        since = _now() - max(1, days) * 86400
        rows = self._all(
            "SELECT id, title, substr(body, 1, 80) AS body, published_at, views, reactions "
            "FROM crm_posts WHERE status='published' AND COALESCE(published_at, updated_at) >= ? "
            "ORDER BY COALESCE(published_at, updated_at) DESC LIMIT 100", (since,))
        total = {
            "views": sum(r["views"] or 0 for r in rows),
            "reactions": sum(r["reactions"] or 0 for r in rows),
            "posts": len(rows),
        }
        return {"days": days, "total": total, "posts": rows}

    def content_insights(self, days: int = 30) -> dict:
        """Aggregate what worked: per type, cadence, best and worst posts."""
        since = _now() - max(1, days) * 86400
        rows = self._all(
            "SELECT id, title, substr(body, 1, 90) AS body, media_type, published_at, "
            "views, reactions FROM crm_posts "
            "WHERE status='published' AND COALESCE(published_at, updated_at) >= ? "
            "ORDER BY COALESCE(views, 0) DESC", (since,))
        if not rows:
            return {"days": days, "posts": 0, "note": "لا منشورات منشورة في هذه الفترة"}

        def rate(views: float, reactions: float) -> float:
            return round(reactions * 100 / views, 2) if views else 0.0

        total: dict[str, float] = {"posts": len(rows),
                 "views": sum(r["views"] or 0 for r in rows),
                      "reactions": sum(r["reactions"] or 0 for r in rows)}
        total["avg_views"] = round(total["views"] / total["posts"], 1)
        total["engagement_pct"] = rate(total["views"], total["reactions"])

        by_type: dict[str, dict] = {}
        for row in rows:
            key = row.get("media_type") or "text"
            bucket = by_type.setdefault(
                key, {"posts": 0, "views": 0, "reactions": 0})
            bucket["posts"] += 1
            bucket["views"] += row["views"] or 0
            bucket["reactions"] += row["reactions"] or 0
        for bucket in by_type.values():
            bucket["avg_views"] = round(bucket["views"] / bucket["posts"], 1)
            bucket["engagement_pct"] = rate(bucket["views"], bucket["reactions"])

        def brief(row: dict) -> dict:
            return {"id": row["id"], "title": row.get("title") or (row.get("body") or "")[:60],
                    "type": row.get("media_type") or "text", "views": row["views"] or 0,
                    "reactions": row["reactions"] or 0,
                    "engagement_pct": rate(row["views"] or 0, row["reactions"] or 0)}

        return {
            "days": days,
            "posts": len(rows),
            "total": total,
            "by_type": by_type,
            "top": [brief(r) for r in rows[:5]],
            "bottom": [brief(r) for r in reversed(rows[-3:])],
            "cadence_per_week": round(len(rows) / max(1, days / 7), 1),
        }

    def posting_times(self, days: int = 90, tz_offset: int | None = None) -> dict:
        """Which weekday/hour pairs actually collected views (local time)."""
        offset = _tz_offset() if tz_offset is None else int(tz_offset)
        since = _now() - max(1, days) * 86400
        rows = self._all(
            "SELECT published_at, views, forwards, reactions FROM crm_posts "
            "WHERE status='published' AND published_at IS NOT NULL AND published_at >= ?",
            (since,))
        days_ar = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]
        buckets: dict[tuple[int, int], dict] = {}
        for row in rows:
            local = dt.datetime.utcfromtimestamp(int(row["published_at"])) + dt.timedelta(hours=offset)
            key = (local.weekday(), local.hour)
            bucket = buckets.setdefault(key, {"posts": 0, "views": 0})
            bucket["posts"] += 1
            bucket["views"] += row["views"] or 0
        ranked = [
            {"weekday": days_ar[wd], "hour": hour, "posts": b["posts"],
             "avg_views": round(b["views"] / b["posts"], 1)}
            for (wd, hour), b in buckets.items()
        ]
        ranked.sort(key=lambda x: (-x["avg_views"], -x["posts"]))
        return {"days": days, "tz_offset": offset, "buckets": len(ranked),
                "best": ranked[:8], "worst": ranked[-3:] if len(ranked) > 3 else []}

    # -- brand kit ----------------------------------------------------------
    BRAND_DEFAULT = {
        "name": "",
        "tagline": "",
        "palette": {"deep": "#2A3A31", "sage": "#3E4D42", "gold": "#C5A059", "beige": "#F5F1E9"},
        "fonts": {"display": "Tajawal", "body": "IBM Plex Sans Arabic"},
        "tone": "فصحى حديثة، محادثة مع قيادي مشغول، جمل قصيرة، بلا مبالغة. ابدأ بموقف أو سؤال.",
        "dos": ["فائدة واحدة في كل منشور", "سطر أول موقف أو سؤال يوقف التمرير",
                "مثال ملموس وخطوة واحدة", "إيموجي ٠–٢ فقط إذا أضاف معنى"],
        "donts": ["بلا شعارات أو أسماء شخصية", "بلا مبالغات أو وعود مطلقة",
                  "بلا نسخ حرفي من منشور سابق", "بلا استبيانات (غير مدعومة في القنوات)",
                  "بلا Markdown: ** أو # أو [نص](رابط) أو جداول",
                  "بلا افتتاح أكاديمي: «في عالم…» أو «يشهد…»"],
        "limits": {"max_chars": 1024, "media_mb": 20, "per_day": 30, "polls": False},
        # Visual rules are machine-readable so no agent can invent a look "close enough".
        "visual": {
            "logo": {"mode": "official_icon", "fallback": "text_name",
                     "never": ["شعار شخصي", "مونوغرام", "توقيع", "أحرف مفردة", "ختم"]},
            "text_on_image": {"max_words": 7, "position": "top", "contrast_min": 4.5},
            "formats": {"image": "1080x1080", "video": "1080x1920", "story": "1080x1920"},
            "palette_roles": {"background": "deep", "text": "beige", "accent": "gold"},
        },
        "version": 1,
        "updated_at": 0,
    }

    def get_brand(self) -> dict:
        raw = self.store.get_meta("brand")
        brand = json.loads(raw) if raw else {}
        merged = dict(self.BRAND_DEFAULT)
        for key, value in brand.items():
            if isinstance(value, dict) and isinstance(merged.get(key), dict):
                merged[key] = {**merged[key], **value}
            else:
                merged[key] = value
        return merged

    def set_brand(self, patch: dict) -> dict:
        current = self.get_brand()
        for key, value in (patch or {}).items():
            if key in ("version", "updated_at"):
                continue
            if isinstance(value, dict) and isinstance(current.get(key), dict):
                current[key] = {**current[key], **value}
            else:
                current[key] = value
        current["version"] = int(self.get_brand().get("version") or 0) + 1
        current["updated_at"] = int(time.time())
        self.store.set_meta("brand", json.dumps(current, ensure_ascii=False))
        return current

    def visual_spec(self, kind: str = "image", topic: str = "") -> dict:
        """Everything a visual asset must obey, resolved to concrete values.

        Deterministic on purpose: the agent gets hex codes, a format and a refusal list instead of
        adjectives, so "the brand" cannot drift into whatever the model finds attractive today.
        """
        brand = self.get_brand()
        visual = brand.get("visual") or {}
        palette = brand.get("palette") or {}
        roles = visual.get("palette_roles") or {}
        fonts = brand.get("fonts") or {}
        formats = visual.get("formats") or {}
        logo = visual.get("logo") or {}
        text_rules = visual.get("text_on_image") or {}
        resolved = {}
        for role in ("background", "text", "accent"):
            name = roles.get(role)
            resolved[role] = palette.get(name) or palette.get(role) or ""
        never = list(dict.fromkeys((logo.get("never") or []) + (brand.get("donts") or [])))
        return {
            "version": brand.get("version"),
            "topic": topic,
            "kind": kind,
            "format": formats.get(kind) or formats.get("image") or "1080x1080",
            "colors": resolved,
            "palette": palette,
            "fonts": fonts,
            "logo": {"mode": logo.get("mode"), "fallback": logo.get("fallback")},
            "text_on_image": text_rules,
            "never": never,
            "rules": [
                "لا شعار ولا حرف ولا توقيع من صنع الوكيل؛ أيقونة الجهة الرسمية فقط.",
                "إن غابت الأيقونة الرسمية: اسم الجهة الرسمي نصًّا — بلا اختراع شعار.",
                f"خلفية {resolved.get('background')} · نص {resolved.get('text')} · لمسة {resolved.get('accent')}.",
                f"حدود النص على الصورة: {text_rules.get('max_words', 7)} كلمات بحد أقصى.",
                f"المقاس {formats.get(kind) or formats.get('image') or '1080x1080'}.",
            ],
        }

    # -- growth, variants, daily snapshot ----------------------------------
    def snapshot_channel_day(self, day: str | None = None) -> dict:
        """One row per local day: subscribers + that day's posts/views. Idempotent."""
        offset = self.tz_offset
        if day:
            local_day = str(day)[:10]
        else:
            local_day = (dt.datetime.utcfromtimestamp(_now()) + dt.timedelta(hours=offset)).strftime("%Y-%m-%d")
        info = self._one("SELECT subscribers FROM crm_channel_info ORDER BY fetched_at DESC LIMIT 1")
        subscribers = (info or {}).get("subscribers")
        day_start = int(dt.datetime.strptime(local_day, "%Y-%m-%d")
                        .replace(tzinfo=dt.UTC).timestamp()) - offset * 3600
        row = self._one(
            "SELECT COUNT(*) AS posts, COALESCE(SUM(views),0) AS views FROM crm_posts "
            "WHERE status='published' AND published_at >= ? AND published_at < ?",
            (day_start, day_start + 86400))
        self._exec(
            "INSERT INTO crm_channel_daily (day, subscribers, posts, views, captured_at) "
            "VALUES (?,?,?,?,?) ON CONFLICT(day) DO UPDATE SET "
            "subscribers=COALESCE(excluded.subscribers, crm_channel_daily.subscribers), "
            "posts=excluded.posts, views=excluded.views, captured_at=excluded.captured_at",
            (local_day, subscribers, int((row or {}).get("posts") or 0),
             int((row or {}).get("views") or 0), _now()))
        return {"day": local_day, "subscribers": subscribers,
                "posts": int((row or {}).get("posts") or 0), "views": int((row or {}).get("views") or 0)}

    def channel_growth(self, days: int = 90) -> dict:
        rows = self._all("SELECT * FROM crm_channel_daily ORDER BY day DESC LIMIT ?",
                         (max(2, min(365, days)),))
        rows = list(reversed(rows))
        subs = [(r["day"], r["subscribers"]) for r in rows if r["subscribers"] is not None]
        delta = (subs[-1][1] - subs[0][1]) if len(subs) >= 2 else 0
        return {"days": days, "points": len(rows), "series": rows,
                "subscribers_now": subs[-1][1] if subs else None,
                "subscribers_delta": delta,
                "views_total": sum(int(r["views"] or 0) for r in rows),
                "note": "نقطة واحدة يوميًا؛ المنحنى يتحسن بعد أسبوع" if len(rows) < 7 else ""}

    def create_variant(self, post_id: str, title: str | None = None,
                       body: str | None = None, label: str | None = None) -> dict:
        """A sibling draft for A/B testing; both are normal posts with their own metrics."""
        parent = self.get_channel_post(post_id)
        if not parent:
            raise ValueError("المنشور غير موجود")
        existing = self._all("SELECT id, variant_of FROM crm_posts WHERE variant_of = ? OR id = ?",
                             (post_id, post_id))
        if len(existing) >= 4:
            raise ValueError("لا يزيد الاختبار عن 3 نسخ")
        letter = label or chr(ord("B") + max(0, len(existing) - 1))
        variant = self.create_channel_post({
            "channel_jid": parent["channel_jid"],
            "title": (title or f"{parent['title'] or ''} — نسخة {letter}").strip(),
            "body": body if body is not None else (parent["body"] or ""),
            "media_type": parent["media_type"] if parent.get("media_path") else "none",
            "media_path": parent.get("media_path"),
            "created_by": parent.get("created_by") or "human",
        })
        self._exec("UPDATE crm_posts SET variant_of = ? WHERE id = ?", (post_id, variant["id"]))
        return self.get_channel_post(variant["id"]) or {}

    def variant_results(self, post_id: str) -> dict:
        rows = self._all(
            "SELECT id, title, status, views, reactions, variant_of FROM crm_posts "
            "WHERE id = ? OR variant_of = ? ORDER BY views DESC", (post_id, post_id))
        published = [r for r in rows if r["status"] == "published"]
        winner = published[0]["id"] if published else None
        return {"post_id": post_id, "variants": rows, "winner": winner,
                "note": "الاختبار يحتاج 48 ساعة قبل الحكم" if len(published) < 2 else ""}

    # -- media, lint, best slot --------------------------------------------
    def _image_size(self, data: bytes) -> tuple[int, int] | None:
        if len(data) < 24:
            return None
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            return struct.unpack(">II", data[16:24])
        if data[:6] in (b"GIF87a", b"GIF89a"):
            return struct.unpack("<HH", data[6:10])
        if data[:2] == b"\xff\xd8":
            i = 2
            while i + 9 < len(data):
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                if marker in (0xC0, 0xC1, 0xC2):
                    height, width = struct.unpack(">HH", data[i + 5:i + 9])
                    return width, height
                if marker in (0xD8, 0xD9):
                    i += 2
                    continue
                length = struct.unpack(">H", data[i + 2:i + 4])[0]
                i += 2 + length
        return None

    def attach_media(self, post_id: str, path: str, kind: str | None = None,
                     at=None) -> dict:
        """Attach a local file (e.g. what PicoClaw downloaded from Telegram) to a post."""
        post = self.get_channel_post(post_id)
        if not post:
            raise ValueError("المنشور غير موجود")
        if post["status"] == "published":
            raise PermissionError("لا يمكن تعديل منشور منشور على القناة")
        source = os.path.abspath(os.path.expanduser(path or ""))
        roots = [os.path.expanduser(r.strip()) for r in
                 (os.environ.get("ATTACH_ROOTS") or "~").split(",") if r.strip()]
        if not any(source == root or source.startswith(root + os.sep) for root in roots):
            raise ValueError("المسار خارج المجلدات المسموحة")
        if not os.path.isfile(source):
            raise ValueError("الملف غير موجود")
        size = os.path.getsize(source)
        if size > self.MEDIA_MAX:
            raise ValueError("الملف أكبر من 20MB")
        ext = os.path.splitext(source)[1].lower()
        chosen = (kind or post.get("media_type") or "").lower()
        if chosen not in self.MEDIA_EXTS:
            chosen = next((k for k, exts in self.MEDIA_EXTS.items() if ext in exts), "")
        if not chosen:
            raise ValueError(f"امتداد غير مدعوم: {ext}")
        if ext not in self.MEDIA_EXTS[chosen]:
            raise ValueError(f"{ext} ليس من نوع {chosen}")
        os.makedirs(self.media_dir, exist_ok=True)
        name = uuid.uuid4().hex[:12] + ext
        destination = os.path.join(self.media_dir, name)
        shutil.copyfile(source, destination)
        meta = {}
        try:
            meta = json.loads(post.get("meta") or "{}")
        except ValueError:
            meta = {}
        if chosen == "image":
            with open(destination, "rb") as fh:
                dims = self._image_size(fh.read(64 * 1024))
            if dims:
                meta["width"], meta["height"] = dims
        self.update_channel_post(post_id, {
            "media_type": chosen, "media_path": destination,
            "meta": json.dumps(meta, ensure_ascii=False), "last_error": "",
        })
        scheduled_at = None
        slot = at
        if slot in (None, ""):
            item = self._one("SELECT slot_at FROM crm_plan_items WHERE post_id = ?", (post_id,))
            slot = (item or {}).get("slot_at")
        if slot not in (None, ""):
            epoch = self._slot_epoch(slot)
            if epoch is not None:
                self.schedule_post(post_id, int(epoch), approved=True)
                scheduled_at = int(epoch)
        self.notify("content", "أُرفقت الوسائط",
                    f"«{self._label(post)}» جاهز" + (" ومجدول" if scheduled_at else ""),
                    f"/ui/post/{post_id}")
        return {"post_id": post_id, "media_path": destination, "kind": chosen,
                "bytes": size, "scheduled_at": scheduled_at}

    def lint_post(self, post_id: str) -> dict:
        """Pre-publish checks the agent can run before scheduling or approving."""
        post = self.get_channel_post(post_id)
        if not post:
            raise ValueError("المنشور غير موجود")
        issues = []
        title = (post.get("title") or "").strip()
        body = (post.get("body") or "").strip()
        kind = (post.get("media_type") or "none").lower()
        if not title and not body:
            issues.append({"code": "empty", "severity": "error", "message": "لا عنوان ولا نص"})
        if len(body) > 1024:
            issues.append({"code": "too_long", "severity": "warning",
                           "message": f"النص {len(body)} حرفًا — قد يُختصر في القناة"})
        if body:
            # WhatsApp has its own markers: *bold*, _italic_, ~strike~, ```mono```.
            # Markdown (**, #, [text](url)) reaches the channel as literal punctuation.
            if re.search(r"\*\*[^*\n]+\*\*", body) or re.search(r"__[^_\n]+__", body):
                issues.append({"code": "markdown_bold", "severity": "error",
                               "message": "استخدم *نص* للعريض في واتساب — لا **نص**"})
            if re.search(r"(?m)^\s{0,3}#{1,6}\s", body):
                issues.append({"code": "markdown_heading", "severity": "error",
                               "message": "واتساب لا يدعم عناوين # — اكتب سطرًا عاديًا أو *عريضًا*"})
            if re.search(r"\[[^\]\n]+\]\([^)\n]+\)", body):
                issues.append({"code": "markdown_link", "severity": "error",
                               "message": "واتساب لا يدعم [نص](رابط) — ضع الرابط كاملًا في سطر"})
            if re.search(r"(?m)^\s*\|.*\|\s*$", body):
                issues.append({"code": "markdown_table", "severity": "warning",
                               "message": "الجدول لا يُقرأ في واتساب — حوّله إلى أسطر قصيرة"})
            emojis = re.findall(EMOJI_RE, body)
            if len(emojis) > 2:
                issues.append({"code": "emoji_overload", "severity": "warning",
                               "message": f"{len(emojis)} إيموجي — استخدم ١–٢ فقط لزيادة التفاعل"})
            if re.match(r"^(في عالم|في ظل|يشهد|لا شك|من الجدير|تجدر الإشارة|تعد|تُعد|يعتبر|تعتبر)", body):
                issues.append({"code": "academic_opening", "severity": "warning",
                               "message": "افتتاحية أكاديمية — ابدأ بموقف أو سؤال مباشر"})
        # A percentage without a link is the shape of a fabricated statistic: the owner's rule is
        # "no measurement, no claim", and the first real run produced «٧٠٪» credited to
        # «تقارير التحول الرقمي ٢٠٢٦» — a source that does not exist.
        if body:
            percent = re.search(r"[٠-٩0-9]+\s*[%٪]", body)
            has_link = re.search(r"https?://", body) or "تقدير" in body
            if percent and not has_link:
                issues.append({"code": "unsourced_stat", "severity": "error",
                               "message": "نسبة مئوية بلا رابط مصدر — أضف الرابط أو احذف الرقم"})
        if kind in self.MEDIA_EXTS and not post.get("media_path"):
            issues.append({"code": "media_missing", "severity": "error",
                           "message": f"منشور {kind} بلا ملف — أرفق الوسائط أولًا"})
        if kind in self.MEDIA_EXTS:
            try:
                meta = json.loads(post.get("meta") or "{}")
            except ValueError:
                meta = {}
            brief = meta.get("visual_brief")
            if not brief:
                issues.append({"code": "visual_brief_missing", "severity": "warning",
                               "message": "منشور وسائط بلا مواصفات بصرية — استخدم crm_visual_brief"})
            else:
                spec = self.visual_spec(kind)
                # Scan only the descriptive fields: `never` and `rules` legitimately name the
                # forbidden things, and reading them as violations made every correct brief fail.
                scan = brief if isinstance(brief, dict) else {}
                scan = {key: value for key, value in scan.items()
                        if key not in ("never", "rules", "palette")}
                blob = json.dumps(scan, ensure_ascii=False)
                hits = [term for term in spec.get("never") or [] if term and term in blob]
                if hits:
                    issues.append({"code": "brand_violation", "severity": "warning",
                                   "message": "المواصفات تخالف الهوية: " + "، ".join(hits[:3])})
                allowed = {str(v).upper() for v in (spec.get("palette") or {}).values() if v}
                used = {color.upper() for color in re.findall(r"#[0-9A-Fa-f]{6}", blob)}
                off = sorted(used - allowed)
                if off:
                    issues.append({"code": "off_palette", "severity": "warning",
                                   "message": "ألوان خارج اللوحة: " + "، ".join(off[:3])})
        if post.get("status") in ("scheduled", "publishing") and post.get("scheduled_at"):
            window = 1800
            clash = self._one(
                "SELECT id, title, scheduled_at FROM crm_posts WHERE id != ? AND status IN "
                "('scheduled','publishing') AND ABS(scheduled_at - ?) < ? LIMIT 1",
                (post_id, int(post["scheduled_at"]), window))
            if clash:
                issues.append({"code": "slot_collision", "severity": "warning",
                               "message": f"موعد قريب من «{clash['title'] or clash['id']}»"})
        tokens = set(_tokens(f"{title} {title} {body}"))
        if tokens:
            rows = self._all("SELECT id, title, body FROM crm_posts WHERE id != ?", (post_id,))
            for row in rows:
                other = set(_tokens(f"{row['title'] or ''} {row['title'] or ''} {row['body'] or ''}"))
                if not other:
                    continue
                similarity = len(tokens & other) / len(tokens | other)
                if similarity >= 0.75:
                    issues.append({"code": "duplicate", "severity": "warning",
                                   "message": f"يشبه «{(row['title'] or row['id'])[:40]}» "
                                              f"({round(similarity * 100)}%)"})
                    break
        blocking = [i for i in issues if i["severity"] == "error"]
        return {"post_id": post_id, "ok": not blocking, "issues": issues}

    def best_slot(self, kind: str | None = None, days: int = 90) -> dict:
        """Best weekday/hour for a content type, avoiding clashes with what is queued."""
        offset = self.tz_offset
        since = _now() - max(7, days) * 86400
        sql = ("SELECT published_at, views, media_type FROM crm_posts WHERE status='published' "
               "AND published_at IS NOT NULL AND published_at >= ?")
        rows = self._all(sql, (since,))
        if kind:
            filtered = [r for r in rows if (r["media_type"] or "none") in (kind, "none")]
            rows = filtered or rows
        if not rows:
            raise ValueError("لا بيانات كافية لاقتراح وقت")
        buckets: dict[tuple[int, int], list[int]] = {}
        for row in rows:
            local = dt.datetime.utcfromtimestamp(int(row["published_at"])) + dt.timedelta(hours=offset)
            buckets.setdefault((local.weekday(), local.hour), []).append(row["views"] or 0)
        ranked = sorted(buckets.items(), key=lambda kv: (-(sum(kv[1]) / len(kv[1])), -len(kv[1])))
        now_local = dt.datetime.utcfromtimestamp(_now()) + dt.timedelta(hours=offset)
        for (weekday, hour), views in ranked:
            for week in range(0, 4):
                days_ahead = (weekday - now_local.weekday()) % 7 + week * 7
                candidate = (now_local + dt.timedelta(days=days_ahead)).replace(
                    hour=hour, minute=0, second=0, microsecond=0)
                if candidate <= now_local + dt.timedelta(hours=2):
                    continue
                epoch = int(candidate.replace(tzinfo=dt.UTC).timestamp()) - offset * 3600
                clash = self._one(
                    "SELECT id FROM crm_posts WHERE status IN ('scheduled','publishing') "
                    "AND ABS(scheduled_at - ?) < 3600 LIMIT 1", (epoch,))
                if clash:
                    continue
                return {"kind": kind or "all", "weekday": candidate.weekday(), "hour": hour,
                        "samples": len(views), "avg_views": round(sum(views) / len(views), 1),
                        "local": candidate.strftime("%Y-%m-%d %H:%M"), "slot_at": epoch}
        raise ValueError("كل الشرائح الجيدة متعارضة — أبعد المواعيد أو ألغِ واحدًا")

    # -- weekly plans -------------------------------------------------------
    PLAN_KINDS = ("text", "image", "video", "audio", "file", "link")
    PLAN_GOALS = ("awareness", "engagement", "conversion")

    def _slot_epoch(self, value) -> int | None:
        """Accept epoch seconds or a local 'YYYY-MM-DD HH:MM' string (owner's clock)."""
        if value in (None, ""):
            return None
        if isinstance(value, (int, float)):
            return int(value)
        text = str(value).strip().replace("T", " ")
        for fmt, size in (("%Y-%m-%d %H:%M:%S", 19), ("%Y-%m-%d %H:%M", 16), ("%Y-%m-%d", 10)):
            try:
                local = dt.datetime.strptime(text[:size], fmt)
            except ValueError:
                continue
            # the owner types wall-clock time; convert it to UTC epoch
            return int(local.replace(tzinfo=dt.UTC).timestamp()) - self.tz_offset * 3600
        raise ValueError(f"unrecognised slot: {value!r} (use 'YYYY-MM-DD HH:MM')")

    def save_plan(self, week_start: str, items: list[dict], title: str = "",
                  notes: str = "") -> dict:
        """Create or replace the proposed plan for a week. Approved plans are immutable."""
        try:
            week = dt.date.fromisoformat(str(week_start)[:10]).isoformat()
        except ValueError as exc:
            raise ValueError("week_start must be YYYY-MM-DD") from exc
        if not items:
            raise ValueError("الخطة تحتاج عنصرًا واحدًا على الأقل")
        existing = self._one("SELECT * FROM crm_plans WHERE week_start = ?", (week,))
        if existing and existing["status"] == "approved":
            raise PermissionError("الخطة معتمدة — أنشئ خطة أسبوع آخر بدل تعديلها")
        now = _now()
        plan_id = existing["id"] if existing else uuid.uuid4().hex[:12]
        with self._lock:
            if existing:
                self._conn.execute("DELETE FROM crm_plan_items WHERE plan_id = ?", (plan_id,))
                self._conn.execute(
                    "UPDATE crm_plans SET title=?, notes=?, status='proposed', updated_at=? WHERE id=?",
                    (title, notes, now, plan_id))
            else:
                self._conn.execute(
                    "INSERT INTO crm_plans (id, week_start, title, notes, status, created_at, updated_at) "
                    "VALUES (?,?,?,?,'proposed',?,?)",
                    (plan_id, week, title, notes, now, now))
            for index, item in enumerate(items):
                kind = (item.get("kind") or item.get("type") or "text").strip().lower()
                if kind not in self.PLAN_KINDS:
                    kind = "text"
                if not (item.get("title") or item.get("body")):
                    raise ValueError(f"العنصر {index + 1} بلا عنوان أو نص")
                self._conn.execute(
                    "INSERT INTO crm_plan_items (id, plan_id, position, title, body, kind, goal, slot_at) "
                    "VALUES (?,?,?,?,?,?,?,?)",
                    (uuid.uuid4().hex[:12], plan_id, index, (item.get("title") or "").strip(),
                     (item.get("body") or "").strip(), kind, item.get("goal"),
                     self._slot_epoch(item.get("slot_at") or item.get("at"))))
            self._conn.commit()
        plan = self.get_plan(plan_id=plan_id) or {}
        self.notify("content", "خطة جديدة", f"{len(items)} عناصر للأسبوع {week}", "/ui/plan")
        return plan

    def get_plan(self, plan_id: str | None = None, week_start: str | None = None) -> dict | None:
        if plan_id:
            plan = self._one("SELECT * FROM crm_plans WHERE id = ?", (plan_id,))
        elif week_start:
            plan = self._one("SELECT * FROM crm_plans WHERE week_start = ?", (str(week_start)[:10],))
        else:
            plan = self._one("SELECT * FROM crm_plans ORDER BY week_start DESC LIMIT 1")
        if not plan:
            return None
        plan = dict(plan)
        plan["items"] = self._all(
            "SELECT * FROM crm_plan_items WHERE plan_id = ? ORDER BY position", (plan["id"],))
        return plan

    def default_channel(self) -> str:
        """The channel a plan should target: the configured profile, else the last post's."""
        row = self._one("SELECT jid FROM crm_channel_info WHERE jid LIKE '%@newsletter' LIMIT 1")
        if row:
            return row["jid"]
        row = self._one("SELECT channel_jid FROM crm_posts ORDER BY created_at DESC LIMIT 1")
        return str((row or {}).get("channel_jid") or "")

    def list_plans(self, limit: int = 8) -> list[dict]:
        return self._all("SELECT * FROM crm_plans ORDER BY week_start DESC LIMIT ?", (limit,))

    def approve_plan(self, plan_id: str, channel_jid: str) -> dict:
        """Turn every item without a post into a scheduled draft. Human-triggered only."""
        plan = self.get_plan(plan_id=plan_id)
        if not plan:
            raise ValueError("الخطة غير موجودة")
        if plan["status"] == "approved":
            return {"plan_id": plan_id, "created": 0, "already": True}
        created, skipped, needs_media = [], 0, []
        for item in plan["items"]:
            if item.get("post_id"):
                skipped += 1
                continue
            kind = item["kind"] if item["kind"] in self.PLAN_KINDS else "text"
            post = self.create_channel_post({
                "channel_jid": channel_jid,
                "title": item["title"],
                "body": item["body"] or item["title"],
                "media_type": "none" if kind == "text" else kind,
                "created_by": "agent",
            })
            # A media post with no file would fail at publish time; keep it a draft
            # until the owner attaches the media, and say so instead of scheduling a dud.
            if kind in ("image", "video", "audio", "file"):
                needs_media.append(post["id"])
            elif item.get("slot_at"):
                self.schedule_post(post["id"], int(item["slot_at"]), approved=True)
            self._exec("UPDATE crm_plan_items SET post_id = ? WHERE id = ?", (post["id"], item["id"]))
            created.append(post["id"])
        self._exec("UPDATE crm_plans SET status='approved', approved_at=?, updated_at=? WHERE id=?",
                   (_now(), _now(), plan_id))
        note = f"{plan['title'] or plan['week_start']} — {len(created)} مسودة"
        if needs_media:
            note += f" · {len(needs_media)} بانتظار وسائط"
        self.notify("content", "اعتُمدت الخطة", note, "/ui/plan")
        return {"plan_id": plan_id, "created": len(created), "posts": created,
                "skipped": skipped, "needs_media": needs_media}

    # -- topic intelligence (local, no model) -------------------------------
    # -- orchestration runs -------------------------------------------------
    def record_run(self, mode: str, idea: str, steps: int, status: str = "proposed") -> dict:
        run_id = uuid.uuid4().hex[:12]
        self._exec("INSERT INTO crm_runs (id, at, mode, idea, steps, status) VALUES (?, ?, ?, ?, ?, ?)",
                   (run_id, int(time.time()), mode[:20], idea[:200], int(steps), status))
        row = self._one("SELECT * FROM crm_runs WHERE id = ?", (run_id,))
        return row or {"id": run_id, "mode": mode, "idea": idea, "steps": steps, "status": status}

    def list_runs(self, limit: int = 10) -> list[dict]:
        return self._all("SELECT * FROM crm_runs ORDER BY at DESC LIMIT ?", (max(1, min(50, limit)),))

    def latest_run(self) -> dict | None:
        return self._one("SELECT * FROM crm_runs ORDER BY at DESC LIMIT 1")

    # -- inbox & post pack (fast context for the agent) ---------------------
    def inbox(self, limit: int = 12, unread_only: bool = True) -> list[dict]:
        """Inbound DMs with just enough contact context to answer, in one query."""
        where = "WHERE m.direction = 'in'" + (" AND m.read = 0" if unread_only else "")
        rows = self._all(
            "SELECT m.id, m.body, m.media_type, m.at, m.read, m.contact_id, "
            "       c.name AS contact_name, c.phone, c.org, c.stage "
            "FROM crm_messages m LEFT JOIN crm_contacts c ON c.id = m.contact_id "
            f"{where} ORDER BY m.at DESC LIMIT ?", (max(1, min(50, limit)),))
        for row in rows:
            row["body"] = (row.get("body") or "")[:400]
        return rows

    def post_pack(self, post_id: str) -> dict:
        """Everything needed to rewrite or measure one post, without five round trips."""
        post = self.get_channel_post(post_id)
        if not post:
            raise ValueError("المنشور غير موجود")
        similar = []
        tokens = (post.get("title") or "") + " " + (post.get("body") or "")[:120]
        if tokens.strip():
            similar = [{"id": row["id"], "title": (row.get("title") or "")[:80],
                        "views": row.get("views"), "score": row.get("score")}
                       for row in self.semantic_search(tokens, 4).get("results", [])
                       if row["id"] != post_id]
        brief = None
        try:
            import json as _json
            brief = (_json.loads(post.get("meta") or "{}") or {}).get("visual_brief")
        except ValueError:
            brief = None
        item = self._one("SELECT slot_at, goal FROM crm_plan_items WHERE post_id = ?", (post_id,))
        return {
            "id": post["id"],
            "title": post.get("title"),
            "body": post.get("body"),
            "status": post.get("status"),
            "kind": post.get("media_type"),
            "views": post.get("views") or 0,
            "reactions": post.get("reactions") or 0,
            "published_at": post.get("published_at"),
            "brand_version": self.get_brand().get("version"),
            "visual_brief": brief,
            "plan": dict(item) if item else None,
            "lint": self.lint_post(post_id)["issues"],
            "similar": similar,
        }

    # -- radar angles -------------------------------------------------------
    def add_angle(self, item: dict) -> dict | None:
        """Insert unless the URL is already known. Returns the stored row or None."""
        if not item.get("url") or not item.get("title"):
            return None
        existing = self._one("SELECT * FROM crm_angles WHERE url = ?", (item["url"],))
        if existing:
            return None
        angle_id = item.get("id") or uuid.uuid4().hex[:12]
        self._exec(
            "INSERT OR IGNORE INTO crm_angles (id, title, url, source, angle, score, novelty,"
            " status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'new', ?)",
            (angle_id, item["title"][:300], item["url"], item.get("source", "")[:60],
             (item.get("angle") or "")[:400], float(item.get("score") or 0),
             float(item.get("novelty") or 0), int(item.get("created_at") or time.time())))
        return self._one("SELECT * FROM crm_angles WHERE url = ?", (item["url"],))

    def list_angles(self, status: str = "new", limit: int = 20) -> list[dict]:
        if status:
            return self._all(
                "SELECT * FROM crm_angles WHERE status = ? ORDER BY score DESC, created_at DESC"
                " LIMIT ?", (status, limit))
        return self._all("SELECT * FROM crm_angles ORDER BY created_at DESC LIMIT ?", (limit,))

    def count_angles(self, status: str = "new") -> int:
        row = self._one("SELECT COUNT(*) AS n FROM crm_angles WHERE status = ?", (status,))
        return int(row["n"]) if row else 0

    def angle(self, angle_id: str) -> dict | None:
        return self._one("SELECT * FROM crm_angles WHERE id = ?", (angle_id,))

    def set_angle_status(self, angle_id: str, status: str, post_id: str | None = None) -> dict | None:
        self._exec(
            "UPDATE crm_angles SET status = ?, post_id = COALESCE(?, post_id), decided_at = ?"
            " WHERE id = ?", (status, post_id, int(time.time()), angle_id))
        return self.angle(angle_id)

    def content_gaps(self, days: int = 90) -> dict:
        """Which topics are under-used (high views, few posts) or saturated.

        Lexical, local and explainable: a term's average views is compared with the
        channel average, and its post count with the archive size. No model, no cloud.
        """
        since = _now() - max(7, days) * 86400
        rows = self._all(
            "SELECT id, title, body, media_type AS kind, views, forwards, reactions, "
            "published_at FROM crm_posts WHERE status='published' AND published_at >= ?",
            (since,))
        if not rows:
            return {"days": days, "posts": 0, "note": "لا منشورات منشورة في هذه المدة"}
        views = [r["views"] or 0 for r in rows]
        avg_all = sum(views) / len(rows)
        terms: dict[str, list[dict]] = {}
        topics: dict[str, list[dict]] = {}
        for row in rows:
            tokens = _tokens(f"{row['title'] or ''} {row['title'] or ''} {row['body'] or ''}")
            for term in set(tokens):
                terms.setdefault(term, []).append(row)
            for phrase in set(_bigrams(tokens)):
                topics.setdefault(phrase, []).append(row)
        total = len(rows)

        def stats_of(bucket: dict[str, list[dict]]) -> list[dict]:
            out = []
            for term, rs in bucket.items():
                term_views = [r["views"] or 0 for r in rs]
                out.append({"term": term, "posts": len(rs),
                            "avg_views": round(sum(term_views) / len(rs), 1)})
            return out

        stats = stats_of(topics) or stats_of(terms)
        # A term seen in a single post is that post's vocabulary, not a theme:
        # requiring two posts stops one lucky post from filling the list.
        max_opportunity_posts = max(2, round(total * 0.25))
        opportunities = [s for s in stats
                         if 2 <= s["posts"] <= max_opportunity_posts
                         and s["avg_views"] >= avg_all * 1.25]
        opportunities.sort(key=lambda s: (-s["avg_views"], s["term"]))
        saturated = [s for s in stats_of(terms)
                     if s["posts"] >= max(3, round(total * 0.25))
                     and s["avg_views"] <= avg_all]
        saturated.sort(key=lambda s: (-s["posts"], s["term"]))
        kinds: dict[str, dict] = {}
        for row in rows:
            kind = row["kind"] or "text"
            if kind in ("none", ""):
                kind = "text"
            k = kinds.setdefault(kind, {"posts": 0, "views": 0})
            k["posts"] += 1
            k["views"] += row["views"] or 0
        per_type = [
            {"type": k, "posts": v["posts"], "avg_views": round(v["views"] / v["posts"], 1)}
            for k, v in kinds.items()
        ]
        per_type.sort(key=lambda x: -x["avg_views"])
        stamps = sorted(int(r["published_at"]) for r in rows if r["published_at"])
        gaps = [b - a for a, b in zip(stamps, stamps[1:], strict=False)]
        return {
            "days": days,
            "posts": total,
            "avg_views": round(avg_all, 1),
            "cadence_per_week": round(total / max(1, days / 7), 1),
            "longest_gap_days": round(max(gaps) / 86400, 1) if gaps else None,
            "days_since_last": round((_now() - stamps[-1]) / 86400, 1) if stamps else None,
            "per_type": per_type,
            "opportunities": opportunities[:6],
            "saturated": saturated[:6],
            "note": ("عينة صغيرة: اقرأ الفرص كمؤشر لا حكم" if total < 20 else
                     "الفرص مصطلحات تكررت في منشورين على الأقل بمشاهدات أعلى من المتوسط"),
        }

    def semantic_search(self, query: str, limit: int = 5) -> dict:
        """BM25 over titles (weighted twice) and bodies — works offline, no embeddings."""
        words = _tokens(query or "")
        if not words:
            return {"query": query, "results": [], "note": "اكتب كلمتين على الأقل"}
        rows = self._all(
            "SELECT id, title, body, media_type AS kind, status, views, published_at "
            "FROM crm_posts")
        if not rows:
            return {"query": query, "results": []}
        docs = []
        for row in rows:
            title_tokens = _tokens(row["title"] or "")
            body_tokens = _tokens(row["body"] or "")
            docs.append((row, title_tokens * 2 + body_tokens))
        avg_len = sum(len(t) for _, t in docs) / max(1, len(docs)) or 1.0
        df: dict[str, int] = {}
        for _, tokens in docs:
            for term in set(tokens):
                df[term] = df.get(term, 0) + 1
        k1, b = 1.5, 0.75
        scored = []
        for row, tokens in docs:
            if not tokens:
                continue
            score = 0.0
            for term in words:
                tf = tokens.count(term)
                if not tf:
                    continue
                idf = math.log(1 + (len(docs) - df.get(term, 0) + 0.5) / (df.get(term, 0) + 0.5))
                score += idf * (tf * (k1 + 1)) / (tf + k1 * (1 - b + b * len(tokens) / avg_len))
            if score > 0:
                scored.append((score, row))
        scored.sort(key=lambda pair: -pair[0])
        results = []
        for score, row in scored[:max(1, min(limit, 20))]:
            snippet = " ".join((row["body"] or "").split())[:140]
            results.append({"id": row["id"], "title": row["title"], "status": row["status"],
                            "type": row["kind"], "views": row["views"] or 0,
                            "score": round(score, 2), "snippet": snippet})
        return {"query": query, "results": results, "searched": len(docs)}

    # -- history / channel profile -----------------------------------------
    def record_stats(self, post_id: str) -> None:
        """Snapshot today's counters for a post (one row per day)."""
        post = self.get_channel_post(post_id)
        if not post:
            return
        day = time.strftime("%Y-%m-%d", time.gmtime())
        self._exec(
            "INSERT INTO crm_stats (post_id, day, views, forwards, reactions, captured_at) "
            "VALUES (?,?,?,?,?,?) ON CONFLICT(post_id, day) DO UPDATE SET "
            "views=excluded.views, forwards=excluded.forwards, reactions=excluded.reactions, "
            "captured_at=excluded.captured_at",
            (post_id, day, post.get("views") or 0, post.get("forwards") or 0,
             post.get("reactions") or 0, _now()),
        )

    def post_history(self, post_id: str, days: int = 30) -> list[dict]:
        return self._all(
            "SELECT day, views, forwards, reactions FROM crm_stats "
            "WHERE post_id = ? ORDER BY day ASC", (post_id,))[-max(1, days):]

    def save_channel_info(self, info: dict) -> dict:
        self._exec(
            "INSERT INTO crm_channel_info (jid, name, subscribers, invite, picture, fetched_at) "
            "VALUES (?,?,?,?,?,?) ON CONFLICT(jid) DO UPDATE SET name=excluded.name, "
            "subscribers=excluded.subscribers, invite=excluded.invite, picture=excluded.picture, "
            "fetched_at=excluded.fetched_at",
            (info.get("jid"), info.get("name"), info.get("subscribers"),
             info.get("invite"), info.get("picture"), _now()),
        )
        return self.get_channel_info(info.get("jid") or "") or {}

    def get_channel_info(self, jid: str) -> dict | None:
        return self._one("SELECT * FROM crm_channel_info WHERE jid = ?", (jid,))

    def channel_summary(self, days: int = 30) -> dict:
        since = _now() - max(1, days) * 86400
        posts = self._all(
            "SELECT id, title, body, views, reactions, published_at FROM crm_posts "
            "WHERE status='published' AND COALESCE(published_at, updated_at) >= ? "
            "ORDER BY COALESCE(published_at, updated_at) DESC", (since,))
        views = sum(p["views"] or 0 for p in posts)
        reactions = sum(p["reactions"] or 0 for p in posts)
        best = max(posts, key=lambda p: p["views"] or 0, default=None)
        return {
            "days": days,
            "count": len(posts),
            "views": views,
            "reactions": reactions,
            "avg_views": round(views / len(posts), 1) if posts else 0,
            "engagement_pct": round(reactions * 100 / views, 2) if views else 0,
            "best": best,
            "top": sorted(posts, key=lambda p: (p["views"] or 0), reverse=True)[:5],
            "posts": posts,
        }

    def daily_series(self, days: int = 14) -> list[dict]:
        rows = self._all(
            "SELECT day, SUM(views) AS views, SUM(reactions) AS reactions "
            "FROM crm_stats WHERE day >= date('now', ?) GROUP BY day ORDER BY day ASC",
            (f"-{max(1, days)} day",))
        return rows

    # -- notifications ------------------------------------------------------
    def notify(self, kind: str, title: str, body: str = "", link: str = "",
               dedupe_key: str | None = None) -> bool:
        try:
            self._exec(
                "INSERT INTO crm_notifications (id, kind, title, body, link, at, dedupe_key) "
                "VALUES (?,?,?,?,?,?,?)",
                (uuid.uuid4().hex[:12], kind, title, body, link, _now(), dedupe_key))
            if self.pusher is not None:
                self.pusher.send(kind, title, body, link)
            return True
        except Exception:  # duplicate dedupe_key
            return False

    def notifications(self, limit: int = 50) -> list[dict]:
        return self._all("SELECT * FROM crm_notifications ORDER BY at DESC LIMIT ?", (limit,))

    def unread_notifications(self) -> int:
        row = self._one("SELECT COUNT(*) AS n FROM crm_notifications WHERE read = 0")
        return int(row["n"]) if row else 0

    def mark_notifications_read(self) -> None:
        self._exec("UPDATE crm_notifications SET read = 1 WHERE read = 0")

    # -- chat transcript ----------------------------------------------------
    def add_chat(self, role: str, content: str) -> dict:
        cid = uuid.uuid4().hex[:12]
        self._exec("INSERT INTO crm_chat (id, role, content, at) VALUES (?,?,?,?)",
                   (cid, role, content, _now()))
        return {"id": cid, "role": role, "content": content}

    def chat_history(self, limit: int = 50) -> list[dict]:
        rows = self._all("SELECT * FROM crm_chat ORDER BY at DESC, rowid DESC LIMIT ?", (limit,))
        return list(reversed(rows))

    def stats(self) -> dict:
        def count(sql: str) -> int:
            row = self._one(sql)
            return int(row["n"]) if row else 0
        return {
            "contacts": count("SELECT COUNT(*) AS n FROM crm_contacts"),
            "posts": count("SELECT COUNT(*) AS n FROM crm_posts"),
            "published": count("SELECT COUNT(*) AS n FROM crm_posts WHERE status='published'"),
            "scheduled": count("SELECT COUNT(*) AS n FROM crm_posts WHERE status='scheduled'"),
            "deals": count("SELECT COUNT(*) AS n FROM crm_deals"),
            "unread": count("SELECT COUNT(*) AS n FROM crm_messages WHERE direction='in' AND read=0"),
        }

    def search(self, entity: str, q: str | None = None, phone: str | None = None,
               limit: int = 20) -> dict:
        limit = max(1, min(int(limit or 20), 100))
        if entity in ("Contact", "contacts"):
            if phone:
                row = self.find_contact_by_phone(phone)
                return {"total": 1 if row else 0, "list": [row] if row else []}
            return {"total": len(self.list_contacts(q, limit)), "list": self.list_contacts(q, limit)}
        if entity in ("WhatsAppChannelPost", "posts", "content"):
            rows = self.list_posts(None, limit)
            if q:
                rows = [r for r in rows if q.lower() in (r["body"] or "").lower()
                        or q.lower() in (r["title"] or "").lower()]
            return {"total": len(rows), "list": rows[:limit]}
        if entity in ("Deal", "deals"):
            return {"total": len(self.list_deals(None, limit)), "list": self.list_deals(None, limit)}
        raise ValueError(f"unsupported entity: {entity}")

    def get_record(self, entity: str, record_id: str) -> dict:
        if entity in ("Contact", "contacts"):
            rec = self.get_contact(record_id)
        elif entity in ("WhatsAppChannelPost", "posts", "content"):
            rec = self.get_channel_post(record_id)
        elif entity in ("Deal", "deals"):
            rec = self._one("SELECT * FROM crm_deals WHERE id = ?", (record_id,))
        else:
            raise ValueError(f"unsupported entity: {entity}")
        if not rec:
            raise ValueError(f"{entity} {record_id} not found")
        return rec


def dump_json(value) -> str:
    return json.dumps(value, ensure_ascii=False)
