import queue
import sqlite3
import threading

from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QObject, Signal

from .domain import IMAGE_LIMIT, classify, digest, file_path_text, sensitive
from .storage import Storage


class Worker(QObject):
    result = Signal(object, object, str)
    capture_result = Signal(str)

    def __init__(self, path, policy):
        super().__init__()
        self.jobs = queue.Queue()
        self.capture_lock = threading.Lock()
        self.pending_count = 0
        self.pending_bytes = 0
        self.policy = policy
        self.path = path
        self.stopping = threading.Event()
        self.thread = threading.Thread(target=self.run, name="ClipBerry database")
        self.thread.start()

    def submit(self, operation, callback=None):
        self.jobs.put((operation, callback, 0))

    def capture(self, generation, settings, value):
        size = len(value) * 4 if isinstance(value, str) else value.sizeInBytes()
        with self.capture_lock:
            if self.pending_count < 16 and self.pending_bytes + size <= 96 * 1024**2:
                self.pending_count += 1
                self.pending_bytes += size
                self.jobs.put((lambda store: self.save_capture(store, generation, settings, value), None, size))
                return
        self.capture_result.emit("Clipboard busy. Some changes were skipped.")

    def save_capture(self, store, generation, settings, value):
        with self.policy.lock:
            if not self.policy.permits(generation):
                return
        if isinstance(value, str):
            kind = classify(value)
            if file_path_text(value) or kind not in settings["types"] or settings["secrets"] and sensitive(value):
                return
            payload = value
        else:
            kind = "image"
            data = QByteArray()
            buffer = QBuffer(data)
            buffer.open(QIODevice.OpenModeFlag.WriteOnly)
            encoded = value.save(buffer, "PNG")
            buffer.close()
            if not encoded or data.size() > IMAGE_LIMIT:
                self.capture_result.emit("Image exceeds the capture limit.")
                return
            payload = bytes(data)
        checksum = digest(kind, payload)
        # Keep dirty pages in memory until the privacy check permits commit.
        store.db.execute("PRAGMA cache_spill=OFF")
        try:
            with store.db:
                key = store.add(kind, payload, checksum=checksum)
                within_budget = store.prune(settings)
                retained = store.db.execute("SELECT 1 FROM clips WHERE id=?", (key,)).fetchone()
                with self.policy.lock:
                    if not self.policy.permits(generation):
                        store.db.rollback()
                        return
                    if not within_budget:
                        store.db.rollback()
                    else:
                        store.db.commit()
        finally:
            store.db.execute("PRAGMA cache_spill=ON")
        if not within_budget:
            self.capture_result.emit("Storage limit reached. Increase the budget or remove protected items.")
        elif not retained:
            self.capture_result.emit("Clip could not fit in the current storage budget.")
        else:
            self.capture_result.emit("")

    def run(self):
        try:
            store = Storage(self.path)
        except (sqlite3.Error, OSError, ValueError):
            store = None
        while True:
            job = self.jobs.get()
            if job is None:
                break
            operation, callback, capture = job
            try:
                if store is None:
                    raise OSError
                if not capture or not self.stopping.is_set():
                    value = operation(store)
                    if callback:
                        self.result.emit(callback, value, "")
            except Exception:
                message = "Capture could not be saved." if capture else "Operation failed. Check the data, file permissions, or free disk space."
                if store is None:
                    message = "The local database could not be opened. Existing files were preserved."
                if capture:
                    self.capture_result.emit(message)
                elif callback:
                    self.result.emit(callback, None, message)
            finally:
                if capture:
                    with self.capture_lock:
                        self.pending_count -= 1
                        self.pending_bytes -= capture
        if store:
            store.db.close()

    def close(self):
        self.policy.stop()
        self.stopping.set()
        self.jobs.put(None)
        self.thread.join()

