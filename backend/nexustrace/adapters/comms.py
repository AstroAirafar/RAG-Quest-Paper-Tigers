"""Read MWI JSON exports and retain the source objects and their explicit links."""

import json
from collections import Counter, defaultdict
from collections.abc import Iterator
from pathlib import Path, PureWindowsPath

from ..model import Issue, Record


# Canonical keys and native types in each observed JSON array. Preserve extra fields.
_EXPORTS = {
    "emails/emails.json": ("email", "email_id", {
        "email_id": str, "thread_id": str, "sender": str, "recipients": list,
        "cc": list, "subject": str, "body": str, "attachments": list,
        "timestamp_utc": str,
    }),
    "slack/users.json": ("slack_user", "user_id", {
        "user_id": str, "emp_id": str, "name": str, "display_name": str,
        "role": str, "department": str, "email": str, "is_admin": bool,
    }),
    "slack/channels.json": ("slack_channel", "channel_id", {
        "channel_id": str, "name": str, "channel_name": str, "is_private": bool,
        "created_at": str, "topic": str, "purpose": str, "member_user_ids": list,
        "message_count": int,
    }),
    "slack/messages.json": ("slack", "message_id", {
        "message_id": str, "channel_id": str, "channel_name": str, "user_id": str,
        "emp_id": str, "timestamp_utc": str, "text": str, "is_thread_reply": bool,
        "thread_ts": (str, type(None)),
    }),
}


def _rows(root: Path, relative: str) -> list:
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError(f"Source outside dataset root: {relative}")
    with path.open(encoding="utf-8-sig") as stream:
        rows = json.load(stream)
    if not isinstance(rows, list):
        raise ValueError(f"{relative} must contain a JSON array")
    return rows


def _row_error(row, schema) -> str | None:
    if not isinstance(row, dict):
        return "expected a JSON object"
    for name, expected in schema.items():
        if name not in row:
            return f"missing field {name}"
        value = row[name]
        if not isinstance(value, expected) or (expected is int and isinstance(value, bool)):
            return f"invalid type for {name}"
        if expected is list and any(not isinstance(item, str) for item in value):
            return f"{name} must contain strings"
    return None


def _unique_directory(root: Path, relative: str) -> dict:
    """Only attach context from an unambiguous, well-formed directory entry."""
    if not (root / relative).exists():
        return {}
    _, key, schema = _EXPORTS[relative]
    rows = _rows(root, relative)
    ids = Counter(row[key] for row in rows if isinstance(row, dict) and isinstance(row.get(key), str))
    return {row[key]: row for row in rows if not _row_error(row, schema) and ids[row[key]] == 1}


def _attachment_refs(root: Path, names: list[str]) -> list[dict]:
    refs = []
    for name in names:
        ref = {"name": name, "source_path": None, "exists": False}
        # The export specifies attachment basenames. Do not follow absolute paths,
        # traversal, alternate data streams, or a symlink outside the dataset.
        if name and name not in {".", ".."} and PureWindowsPath(name).name == name and ":" not in name:
            relative = Path("emails", "attachments", name)
            path = (root / relative).resolve()
            if path.is_relative_to(root.resolve()):
                ref.update(source_path=relative.as_posix(), exists=path.is_file())
        refs.append(ref)
    return refs


def parse(root: Path, relative: str) -> Iterator[Record | Issue]:
    try:
        kind, id_key, schema = _EXPORTS[relative]
    except KeyError as exc:
        raise ValueError(f"Unknown communication export: {relative}") from exc

    rows = _rows(root, relative)
    id_counts = Counter(row[id_key] for row in rows if isinstance(row, dict) and isinstance(row.get(id_key), str))
    parents = defaultdict(list)
    if kind == "slack":
        users = _unique_directory(root, "slack/users.json")
        channels = _unique_directory(root, "slack/channels.json")
        for row in rows:
            if (_row_error(row, schema) is None and row["thread_ts"] and not row["is_thread_reply"]
                    and row["thread_ts"] == row["timestamp_utc"] and id_counts[row[id_key]] == 1):
                parents[row["channel_id"], row["thread_ts"]].append(row[id_key])

    for index, row in enumerate(rows):
        error = _row_error(row, schema)
        if error is None and (not row[id_key].strip() or id_counts[row[id_key]] != 1):
            error = f"empty or duplicate {id_key}"
        if error:
            yield Issue({"json_index": index}, error)
            continue

        source_id = row[id_key]
        metadata = {"raw": row, "json_index": index}
        timestamp = row.get("timestamp_utc", row.get("created_at"))
        if kind == "email":
            metadata["attachment_refs"] = _attachment_refs(root, row["attachments"])
            entities = [row["thread_id"], row["sender"], *row["recipients"], *row["cc"], *row["attachments"]]
            lines = [f"From: {row['sender']}", f"To: {', '.join(row['recipients'])}"]
            if row["cc"]:
                lines.append(f"Cc: {', '.join(row['cc'])}")
            lines.extend([f"Subject: {row['subject']}", "", row["body"]])
            text = "\n".join(lines)
            citation = f"[EMAIL: {source_id}]"
        elif kind == "slack":
            parent_ids = parents.get((row["channel_id"], row["thread_ts"]), []) if row["is_thread_reply"] else []
            user = users.get(row["user_id"])
            channel = channels.get(row["channel_id"])
            metadata["context"] = {
                "user_directory": {"source_path": "slack/users.json", "user_id": user["user_id"],
                                   "emp_id": user["emp_id"], "name": user["name"], "email": user["email"]} if user else None,
                "channel_directory": {"source_path": "slack/channels.json", "channel_id": channel["channel_id"],
                                      "name": channel["channel_name"]} if channel else None,
                "parent_message_id": parent_ids[0] if len(parent_ids) == 1 else None,
            }
            entities = [row["emp_id"], row["user_id"], row["channel_id"], row["channel_name"]]
            if len(parent_ids) == 1:
                entities.append(parent_ids[0])
            if user:
                entities.extend([user["name"], user["email"]])
            text = row["text"]
            citation = f"[SLACK: {source_id}]"
        elif kind == "slack_user":
            entities = [row["emp_id"], row["name"], row["display_name"], row["email"]]
            text = json.dumps(row, ensure_ascii=False)
            citation = f"[SLACK_USER: {source_id}]"
        else:
            entities = [row["channel_name"], row["name"], *row["member_user_ids"]]
            text = json.dumps(row, ensure_ascii=False)
            citation = f"[SLACK_CHANNEL: {source_id}]"

        yield Record(source_type=kind, source_id=source_id, locator={id_key: source_id}, text=text,
                     citation=citation, metadata=metadata, timestamp_raw=timestamp,
                     entities=tuple(dict.fromkeys(entity for entity in entities if entity)))
