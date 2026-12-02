import base64
import binascii
import json
import re
import uuid
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QByteArray, QBuffer, QIODevice
from PySide6.QtGui import QImageReader

from .domain import IMAGE_LIMIT, PIXELS, TEXT_LIMIT, TYPES, digest, valid_link
from .storage import FIELDS

MAX_BACKUP = 192 * 1024**2


def png_valid(data):
    if not data.startswith(b"\x89PNG\r\n\x1a\n") or len(data) > IMAGE_LIMIT:
        return False
    buffer = QBuffer()
    buffer.setData(QByteArray(data))
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(buffer, b"png")
    size = reader.size()
    return (size.isValid() and 0 < size.width() * size.height() <= PIXELS
            and not reader.read().isNull())


def export_backup(store, path, history=True, images=True):
    entries = []
    total = 0
    for item in store.search():
        if (not history and not (item["is_snippet"] or item["pinned"])) or (not images and item["type"] == "image"):
            continue
        row = store.get(item["id"])
        blob = row.pop("image_blob")
        row.pop("sha256")
        if blob is not None:
            row["image"] = base64.b64encode(blob).decode("ascii")
        total += len(json.dumps(row, ensure_ascii=False).encode("utf-8"))
        if total > MAX_BACKUP - 1024 * 1024:
            raise ValueError("Backup too large")
        entries.append(row)
    document = dict(version=1, collections=store.collections(), clips=entries)
    data = json.dumps(document, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(data) > MAX_BACKUP:
        raise ValueError("Backup too large")
    path = Path(path)
    temp = path.with_name(f".clipberry-{uuid.uuid4().hex}.tmp")
    try:
        with temp.open("xb") as file:
            file.write(data)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def require(condition):
    if not condition:
        raise ValueError("Invalid ClipBerry backup")


def identifier(value):
    require(isinstance(value, str) and str(uuid.UUID(value)) == value)
    return value


def string(value, limit, nonempty=False):
    require(isinstance(value, str) and len(value.encode("utf-8")) <= limit and (not nonempty or bool(value.strip())))
    return value


def date(value):
    dt = datetime.fromisoformat(string(value, 40, True))
    require(dt.utcoffset() is not None and dt.utcoffset().total_seconds() == 0)
    return dt.isoformat(timespec="microseconds")


def parse(path):
    with open(path, "rb") as file:
        data = file.read(MAX_BACKUP + 1)
    require(len(data) <= MAX_BACKUP)
    doc = json.loads(data)
    require(isinstance(doc, dict) and type(doc.get("version")) is int and doc["version"] == 1)
    collections, clips = doc.get("collections"), doc.get("clips")
    require(isinstance(collections, list) and isinstance(clips, list) and len(clips) <= 50000 and len(collections) <= 5000)
    names, keys, clip_keys = set(), set(), set()
    for entry in collections:
        require(isinstance(entry, dict))
        key = identifier(entry.get("id"))
        name = string(entry.get("name"), 256, True).casefold()
        require(key not in keys and name not in names and re.fullmatch(r"#[a-fA-F0-9]{6}", string(entry.get("color"), 7)))
        entry["created_at"] = date(entry.get("created_at"))
        keys.add(key)
        names.add(name)
    for row in clips:
        require(isinstance(row, dict))
        key = identifier(row.get("id"))
        kind = row.get("type")
        require(key not in clip_keys and kind in TYPES and (row.get("collection_id") is None or
                                                           identifier(row["collection_id"]) in keys))
        clip_keys.add(key)
        row.setdefault("collection_id", None)
        string(row.get("title"), 1024)
        string(row.get("language"), 256)
        for field in ("created_at", "last_used_at"):
            row[field] = date(row.get(field))
        require(type(row.get("copy_count")) is int and 1 <= row["copy_count"] <= 2**31-1)
        require(all(type(row.get(k)) is int and row[k] in (0, 1) for k in ("pinned", "is_snippet")))
        tags = row.get("tags")
        require(isinstance(tags, list) and len(tags) <= 64)
        for tag in tags:
            string(tag, 256, True)
        row["image_blob"] = None
        if kind == "image":
            encoded = string(row.get("image"), ((IMAGE_LIMIT + 2) // 3) * 4, True)
            try:
                blob = base64.b64decode(encoded, validate=True)
            except binascii.Error:
                raise ValueError("Invalid image encoding") from None
            require(row.get("text") is None and png_valid(blob))
            row["text"] = None
            row["image_blob"] = blob
            row["sha256"] = digest(kind, blob)
        else:
            value = string(row.get("text"), TEXT_LIMIT)
            require(bool(value) and (kind != "link" or valid_link(value.strip())))
            row["sha256"] = digest(kind, value)
    return collections, clips


def import_backup(store, path, safety_copy=None):
    collections, clips = parse(path)
    if safety_copy is not None:
        export_backup(store, safety_copy)
    with store.db:
        if safety_copy is not None:
            store.db.execute("DELETE FROM clips")
            store.db.execute("DELETE FROM collections")
            store.db.execute("DELETE FROM tags")
        existing = {item["name"].casefold(): item["id"] for item in store.collections()}
        mapping = {}
        for entry in collections:
            key = existing.get(entry["name"].casefold())
            if key is None:
                key = entry["id"] if safety_copy is not None else str(uuid.uuid4())
                store.db.execute("INSERT INTO collections VALUES(?,?,?,?)",
                                 (key, entry["name"], entry["color"], entry["created_at"]))
                existing[entry["name"].casefold()] = key
            mapping[entry["id"]] = key
        for row in clips:
            row["id"] = row["id"] if safety_copy is not None else str(uuid.uuid4())
            row["collection_id"] = mapping.get(row["collection_id"])
            result = store.db.execute(f"""INSERT INTO clips({','.join(FIELDS)})
                VALUES({','.join('?' for _ in FIELDS)})
                ON CONFLICT(type,sha256) WHERE is_snippet=0 DO UPDATE SET
                pinned=max(clips.pinned,excluded.pinned),
                last_used_at=max(clips.last_used_at,excluded.last_used_at),
                copy_count=max(clips.copy_count,excluded.copy_count),
                title=coalesce(nullif(clips.title,''),excluded.title),
                language=coalesce(nullif(clips.language,''),excluded.language),
                collection_id=coalesce(clips.collection_id,excluded.collection_id)
                RETURNING id""", tuple(row[k] for k in FIELDS)).fetchone()
            current = store.get(result[0])
            store.set_tags(result[0], dict.fromkeys(current["tags"] + row["tags"]))
        return store.prune(store.settings())
