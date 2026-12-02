import sys
import threading

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QSystemTrayIcon

from clipberry import platform
from clipberry.app import Controller
from clipberry.domain import DEFAULTS
from clipberry.platform import Hotkey, hotkey_parts
from clipberry.privacy import CapturePolicy
from clipberry.worker import Worker


def test_hotkey_validation():
    assert hotkey_parts("Ctrl+Alt+V") == (0x4003, ord("V"))
    assert hotkey_parts("Win+Shift+F12") == (0x400c, 0x7b)
    for bad in ("Win+V", "nothing", "Ctrl+Ctrl+V", "Ctrl+F25"):
        with pytest.raises(ValueError):
            hotkey_parts(bad)


@pytest.mark.skipif(sys.platform != "win32", reason="Requires Windows")
def test_native_hotkey_conflict(qapp):
    first = Hotkey(qapp, lambda: None)
    second = Hotkey(qapp, lambda: None)
    try:
        first.register("Ctrl+Shift+Alt+F11")
        # RegisterHotKey is per-thread plus key combination.
        with pytest.raises(ValueError):
            second.register("Ctrl+Shift+Alt+F11")
        first.close()
        second.register("Ctrl+Shift+Alt+F11")
    finally:
        first.close()
        second.close()
        qapp.removeNativeEventFilter(first)
        qapp.removeNativeEventFilter(second)


@pytest.fixture
def controller(qapp, qtbot, tmp_path):
    qapp.setQuitOnLastWindowClosed(False)
    c = Controller(qapp, tmp_path, False)
    qtbot.waitUntil(lambda: c.initialized)
    try:
        yield c
    finally:
        qapp.aboutToQuit.disconnect(c.close)
        qapp.removeNativeEventFilter(c.hotkey)
        c.app.clipboard().dataChanged.disconnect(c.clipboard.changed)
        for timer in (c.tick, c.maintenance, c.refresh_timer):
            timer.stop()
        c.close()
        c.library.hide()
        c.picker.hide()


def result(c, qtbot, operation):
    results = []
    c.submit(operation, results.append)
    qtbot.waitUntil(lambda: bool(results))
    return results[0]


def set_clip(qtbot, write):
    prior = platform.sequence()

    def changed():
        if platform.sequence() != prior:
            return True
        write()
        return platform.sequence() != prior

    qtbot.waitUntil(changed, timeout=1500)


def test_clipboard_consent_dedupe_picker_and_privacy(controller, qtbot):
    c = controller
    qt = c.app.clipboard()
    qt.setText("old synthetic clipboard")
    assert not result(c, qtbot, lambda s: s.search())
    c.update(consent=True)
    assert not result(c, qtbot, lambda s: s.search())
    for value in ("synthetic 🫐\n second line ", "other synthetic", "synthetic 🫐\n second line "):
        with qtbot.waitSignal(c.worker.capture_result, timeout=1200):
            set_clip(qtbot, lambda: qt.setText(value))
    assert len(result(c, qtbot, lambda s: s.search())) == 2
    row = result(c, qtbot, lambda s: s.search("🫐"))[0]
    assert result(c, qtbot, lambda s: s.get(row["id"]))["copy_count"] == 2
    c.update(private=True)
    qt.setText("new private synthetic")
    assert not result(c, qtbot, lambda s: s.search("new private"))
    c.show_picker()
    qtbot.waitUntil(lambda: c.picker.items.count() == 2)
    assert c.picker.status.text() == "Private mode"
    c.picker.search.setText("🫐")
    qtbot.waitUntil(lambda: c.picker.items.count() == 1)
    qtbot.keyClick(c.picker.search, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: not c.picker.isVisible())
    assert qt.text() == "synthetic 🫐\n second line "
    c.update(private=False)
    c.copy(row["id"])
    qtbot.waitUntil(lambda: c.library.status.text() == "Copied to the clipboard.")
    assert len(result(c, qtbot, lambda s: s.search())) == 2
    assert result(c, qtbot, lambda s: s.get(row['id']))['copy_count'] == 4


def test_queued_capture_generation(qtbot, tmp_path):
    policy = CapturePolicy(DEFAULTS | {"consent": True})
    worker = Worker(tmp_path / "queued.db", policy)
    started, release = threading.Event(), threading.Event()
    worker.submit(lambda _: (started.set(), release.wait(5)))
    try:
        assert started.wait(2)
        ticket = policy.ticket("")
        worker.capture(*ticket, "queued synthetic")
        policy.update(DEFAULTS | {"consent": True, "private": True})
        policy.update(DEFAULTS | {"consent": True})
        release.set()
        import queue
        results = queue.Queue()
        worker.submit(lambda s: results.put(s.search()))
        assert results.get(timeout=3) == []
    finally:
        release.set()
        worker.close()


def test_image_limit_and_timed_pause(controller, qtbot):
    c = controller
    c.update(consent=True, notices=False)
    c.pause_for(5)
    c.app.clipboard().setText("timed synthetic")
    assert not result(c, qtbot, lambda s: s.search())
    c.update(until=0)
    large = QImage(4096, 4096, QImage.Format.Format_RGB32)
    large.fill(0xffeeddee)
    c.app.clipboard().setImage(large)
    assert not result(c, qtbot, lambda s: s.search())
    small = QImage(240, 120, QImage.Format.Format_RGB32)
    small.fill(0xff7253a6)
    with qtbot.waitSignal(c.worker.capture_result, timeout=1500):
        set_clip(qtbot, lambda: c.app.clipboard().setImage(small))
    assert result(c, qtbot, lambda s: s.search(kind="image"))


def test_clipboard_lock_and_unsupported_content(controller, qtbot, monkeypatch):
    from PySide6.QtCore import QMimeData, QUrl
    c = controller
    c.update(consent=True)
    calls = []
    original = platform.clipboard_state

    def locked_once():
        calls.append(True)
        return "locked" if len(calls) == 1 else original()

    monkeypatch.setattr(platform, "clipboard_state", locked_once)
    with qtbot.waitSignal(c.worker.capture_result, timeout=2500):
        set_clip(qtbot, lambda: c.app.clipboard().setText("clipboard lock retry synthetic"))
    assert len(calls) >= 2
    assert result(c, qtbot, lambda s: s.search("retry"))
    mimedata = QMimeData()
    mimedata.setUrls([QUrl.fromLocalFile("C:/synthetic.txt")])
    c.app.clipboard().setMimeData(mimedata)
    assert len(result(c, qtbot, lambda s: s.search())) == 1


def test_actual_tray_close_and_restore(controller, qtbot):
    if not QSystemTrayIcon.isSystemTrayAvailable():
        pytest.skip("Windows shell tray unavailable")
    c = controller
    assert c.tray.isVisible()
    c.library.close()
    assert not c.library.isVisible() and c.tray.isVisible()
    c.tray_menu.actions()[1].trigger()
    assert c.library.isVisible()


def test_library_edit_pin_delete_theme(controller, qtbot, monkeypatch):
    from clipberry.storage import Storage
    snippet_calls = []
    original_snippet = Storage.snippet

    def record_snippet(store, kind, text, **metadata):
        snippet_calls.append(metadata.get('replace'))
        return original_snippet(store, kind, text, **metadata)

    monkeypatch.setattr(Storage, 'snippet', record_snippet)
    c = controller
    key = result(c, qtbot, lambda s: s.snippet("text", "clipboard UI synthetic", title="Test clip"))
    c.library.switch("Snippets")
    qtbot.waitUntil(lambda: c.library.row and c.library.row["id"] == key)
    c.library.pin_button.click()
    qtbot.waitUntil(lambda: c.library.row and c.library.row["pinned"])
    c.update(theme="Midnight")
    assert "#231D30" in c.app.styleSheet()
    c.open_settings()
    assert c.settings_window.isVisible()
    c.settings_window.reject()
    qtbot.waitUntil(lambda: c.library.row is not None and c.library.row['id'] == key)
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QCheckBox, QDialogButtonBox, QMessageBox, QPlainTextEdit

    edit_timer = QTimer()
    edit_timer.setInterval(15)

    def fill_editor():
        dialog = c.app.activeModalWidget()
        if dialog is None:
            return
        edit_timer.stop()
        if dialog.windowTitle() != "Edit text":
            dialog.reject()
            return
        dialog.findChild(QPlainTextEdit).setPlainText("edited synthetic")
        dialog.findChild(QCheckBox).setChecked(True)
        dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Save).click()

    edit_timer.timeout.connect(fill_editor)
    edit_timer.start()
    c.library.edit_button.click()
    qtbot.waitUntil(lambda: c.library.row and c.library.row["text"] == "edited synthetic")
    assert not edit_timer.isActive()
    assert snippet_calls == [None, key]
    assert [item['id'] for item in result(c, qtbot, lambda s: s.search())] == [key]

    def confirm():
        dialog = c.app.activeModalWidget()
        if isinstance(dialog, QMessageBox):
            dialog.button(QMessageBox.StandardButton.Yes).click()

    QTimer.singleShot(60, confirm)
    c.library.delete()
    qtbot.waitUntil(lambda: c.library.items.count() == 0)


def test_windows_exclusion_marker_and_foreground(controller, qtbot, monkeypatch):
    from PySide6.QtCore import QMimeData
    c = controller
    c.update(consent=True, exclusions="excluded-editor.exe")
    clipboard = c.app.clipboard()
    monkeypatch.setattr(platform, "foreground_process", lambda: "excluded-editor.exe")
    set_clip(qtbot, lambda: clipboard.setText("Excluded app synthetic"))
    qtbot.wait(100)
    assert result(c, qtbot, lambda s: s.search()) == []
    monkeypatch.setattr(platform, "foreground_process", lambda: "allowed-editor.exe")
    mime = QMimeData()
    mime.setText("Windows marker synthetic")
    mime.setData('application/x-qt-windows-mime;value="CanIncludeInClipboardHistory"', bytes(4))
    with qtbot.waitSignal(clipboard.dataChanged, timeout=1500):
        clipboard.setMimeData(mime)
    qtbot.wait(100)
    assert result(c, qtbot, lambda s: s.search()) == []
    with qtbot.waitSignal(c.worker.capture_result, timeout=1500):
        set_clip(qtbot, lambda: clipboard.setText("https://example.com/synthetic"))
    assert len(result(c, qtbot, lambda s: s.search(kind="link"))) == 1


def test_in_progress_capture_does_not_commit(qtbot, tmp_path, monkeypatch):
    import queue
    from clipberry.storage import Storage

    started, release = threading.Event(), threading.Event()
    original = Storage.add

    def interrupted(store, *args, **kwargs):
        result = original(store, *args, **kwargs)
        started.set()
        assert release.wait(5)
        return result

    monkeypatch.setattr(Storage, "add", interrupted)
    policy = CapturePolicy(DEFAULTS | {"consent": True})
    worker = Worker(tmp_path / "in-progress.db", policy)
    try:
        worker.capture(*policy.ticket(""), "transaction fixture")
        assert started.wait(2)
        policy.update(DEFAULTS | {"consent": True, "private": True})
        release.set()
        results = queue.Queue()
        worker.submit(lambda s: results.put(s.search()))
        assert results.get(timeout=3) == []
    finally:
        release.set()
        worker.close()


def test_rapid_queue_order_and_duplicate_reuse(qtbot, tmp_path):
    import queue

    policy = CapturePolicy(DEFAULTS | {"consent": True})
    worker = Worker(tmp_path / "rapid.db", policy)
    try:
        ticket = policy.ticket("")
        for number in range(12):
            worker.capture(*ticket, f"synthetic clip {number}")
        worker.capture(*ticket, "synthetic clip 2")
        results = queue.Queue()
        worker.submit(lambda s: results.put((s.search(), s.get(s.search()[0]["id"]))))
        rows, newest = results.get(timeout=4)
        assert len(rows) == 12
        assert [r["text"] for r in rows[:3]] == ["synthetic clip 2", "synthetic clip 11", "synthetic clip 10"]
        assert newest["copy_count"] == 2
    finally:
        worker.close()


@pytest.mark.parametrize("bounds,cursor", [
    ((0, 0, 1536, 816), (1535, 815)),
    ((-1920, 50, 1920, 1010), (-15, 1053)),
    ((1500, -930, 1000, 900), (1520, -913)),
    ((-350, -450, 350, 420), (-1, -32)),
])
def test_picker_geometry_on_displays(bounds, cursor):
    from PySide6.QtCore import QPoint, QRect
    from clipberry.ui import picker_geometry
    work = QRect(*bounds)
    geometry = picker_geometry(QPoint(*cursor), work)
    assert work.contains(geometry)
    assert geometry.width() == min(420, work.width())
    assert geometry.height() == min(520, work.height())


def test_image_copy_from_library(controller, qtbot):
    c = controller
    c.update(consent=True)
    source = QImage(190, 110, QImage.Format.Format_RGB32)
    source.fill(0xff7253a6)
    with qtbot.waitSignal(c.worker.capture_result, timeout=1800):
        set_clip(qtbot, lambda: c.app.clipboard().setImage(source))
    key = result(c, qtbot, lambda s: s.search(kind="image"))[0]["id"]
    qtbot.waitUntil(lambda: c.library.row is not None and c.library.row["id"] == key)
    assert not c.library.image.pixmap().isNull()
    c.library.copy_button.click()
    qtbot.waitUntil(lambda: c.library.status.text() == "Copied to the clipboard.")
    assert c.app.clipboard().image().pixel(20, 20) == source.pixel(20, 20)
    assert result(c, qtbot, lambda s: s.get(key))["copy_count"] == 2


def test_capture_rejects_encoded_image_over_limit(qtbot, tmp_path):
    from random import Random
    policy = CapturePolicy(DEFAULTS | {"consent": True})
    worker = Worker(tmp_path / "sizable.db", policy)
    pixels = Random(49).randbytes(2400 * 1800 * 3)
    image = QImage(pixels, 2400, 1800, 2400*3, QImage.Format.Format_RGB888)
    try:
        with qtbot.waitSignal(worker.capture_result, timeout=8000) as capture:
            worker.capture(*policy.ticket(""), image)
        assert capture.args == ["Image exceeds the capture limit."]
    finally:
        worker.close()
