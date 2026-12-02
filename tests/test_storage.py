import json
import sqlite3

import pytest
from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QImage

from clipberry.backup import export_backup, import_backup, png_valid
from clipberry.domain import DEFAULTS, classify, digest, sensitive, valid_link
from clipberry.privacy import CapturePolicy
from clipberry.storage import Storage


@pytest.fixture
def store(tmp_path):
    result = Storage(tmp_path / "store.sqlite")
    yield result
    result.db.close()


@pytest.mark.parametrize("value,kind", [
    ("https://example.com/path", "link"), ("  HTTP://example.com\n", "link"),
    ("file:///C:/example.txt", "text"), ("git status", "code"),
    ("def hello():\n    pass", "code"), ("雪 🫐\r\n  ", "text"),
])
def test_classification(value, kind):
    assert classify(value) == kind


@pytest.mark.parametrize("value", ["-----BEGIN OPENSSH PRIVATE KEY-----",
                                    "ghp_" + "a" * 30, " 123456 ", "4111 1111 1111 1111"])
def test_sensitive(value):
    assert sensitive(value)


def test_secret_precision_and_url_credentials():
    assert not sensitive("Order 123456 was updated")
    assert not sensitive("4111 1111 1111 1112")
    assert not valid_link("https://example.com@other.example")


def test_duplicate_content_and_reopen(store, tmp_path):
    value = "雪🫐\r\n  end\t"
    with store.db:
        key = store.add("text", value)
        assert store.add("text", value) == key
        assert store.add("text", value.strip()) != key
        assert store.snippet("text", value) != key
    second = Storage(tmp_path / "store.sqlite")
    try:
        assert second.get(key)["text"] == value
        assert second.get(key)["copy_count"] == 2
        assert len(second.search()) == 3
    finally:
        second.db.close()


def test_search_literal_unicode_tag_collection(store):
    store.collection("Développement", "#7253a6")
    collection = store.collections()[0]["id"]
    key = store.snippet("text", "10% _ Straße", collection=collection, tags=["RÉVISION"])
    store.snippet("text", "100x")
    for query in ("%", "_", "STRASSE", "VELOP", "révis"):
        assert [item["id"] for item in store.search(query)] == [key]
    store.change("remove_collection", collection)
    assert store.get(key)["collection_id"] is None
    assert store.get(key)["tags"] == ["RÉVISION"]


def test_retention_protection_and_age(store):
    with store.db:
        pinned = store.add("text", "pin")
        store.change("pin", pinned)
        snippet = store.snippet("text", "kept")
        old = store.add("text", "old")
        store.db.execute("UPDATE clips SET last_used_at='2000-01-01' WHERE id=?", (old,))
        recent = store.add("text", "recent")
        assert store.prune(DEFAULTS | {"count": 1, "days": 1})
    assert {r["id"] for r in store.search()} == {pinned, snippet, recent}
    store.change("clear")
    assert {r["id"] for r in store.search()} == {pinned, snippet}


def test_protected_bytes_exceed_budget(store):
    with store.db:
        store.add("image", b"x" * (1024**2 + 1), snippet=True)
        store.add("text", "synthetic")
        assert not store.prune(DEFAULTS | {"mib": 1})
    assert len(store.search()) == 1
    assert store.search()[0]["is_snippet"]


def test_settings_and_unknown_schema(store, tmp_path):
    store.save_settings(DEFAULTS | {"private": True, "consent": True})
    assert store.settings()["private"]
    path = tmp_path / "unsupported.db"
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA user_version=50")
    with pytest.raises(ValueError):
        Storage(path)
    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 50


def test_disk_full_rolls_back(store):
    count = store.db.execute("PRAGMA page_count").fetchone()[0]
    store.db.execute(f"PRAGMA max_page_count={count}")
    with pytest.raises(sqlite3.OperationalError, match="full"):
        with store.db:
            store.add("image", b"x" * 500_000)
    assert not store.search()


def test_policy_gate_and_process_names():
    policy = CapturePolicy(DEFAULTS)
    assert policy.ticket("notepad.exe") is None
    policy.update(DEFAULTS | {"consent": True, "exclusions": "Custom.EXE"})
    token, _ = policy.ticket("notepad.exe")
    assert policy.ticket("KeePassXC.EXE") is None
    assert policy.ticket("custom.exe") is None
    policy.update(DEFAULTS | {"consent": True, "private": True})
    assert not policy.permits(token)
    assert policy.ticket("notepad.exe") is None


def test_backup_roundtrip_and_duplicate_merge(store, tmp_path):
    collection = "Tutorials"
    store.collection(collection, "#abcdef")
    key = store.collections()[0]["id"]
    with store.db:
        store.add("text", "hello")
        store.snippet("text", "🫐", tags=["QA"], collection=key, language="Text", title="Berry")
    path = tmp_path / "backup.json"
    export_backup(store, path)
    assert import_backup(store, path)
    assert len(store.search()) == 3
    safety = tmp_path / "before.json"
    assert import_backup(store, path, safety)
    assert safety.exists()
    assert len(store.search()) == 2
    assert store.get(store.search("QA")[0]["id"])["text"] == "🫐"


def test_corrupt_and_invalid_image_import_preserve_data(store, tmp_path):
    key = store.snippet("text", "synthetic")
    path = tmp_path / "backup.json"
    path.write_text("{", encoding="utf-8")
    with pytest.raises(ValueError):
        import_backup(store, path)
    export_backup(store, path)
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["clips"][0].update(type="image", text=None, image="aW52YWxpZA==")
    path.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(ValueError):
        import_backup(store, path)
    assert store.get(key)["text"] == "synthetic"


def test_rollback_on_sql_failure_after_delete(store, tmp_path):
    key = store.snippet("text", "synthetic")
    path = tmp_path / "valid.json"
    export_backup(store, path)
    store.db.execute("CREATE TRIGGER fail BEFORE INSERT ON clips BEGIN SELECT RAISE(ABORT,'test'); END")
    with pytest.raises(sqlite3.IntegrityError):
        import_backup(store, path, tmp_path / "pre.json")
    assert store.get(key)["text"] == "synthetic"


def test_png_validation_and_roundtrip(store, tmp_path):
    image = QImage(1600, 1000, QImage.Format.Format_RGB32)
    image.fill(0xff7253a6)
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert image.save(buffer, "PNG")
    blob = bytes(buffer.data())
    assert png_valid(blob)
    assert not png_valid(blob[:40])
    with store.db:
        key = store.add("image", blob)
    assert store.get(key)["sha256"] == digest("image", blob)
    path = tmp_path / "images.json"
    export_backup(store, path, images=False)
    assert json.loads(path.read_text())["clips"] == []
    export_backup(store, path)
    store.change("clear_all")
    assert import_backup(store, path)
    assert store.get(store.search()[0]["id"])["image_blob"] == blob
