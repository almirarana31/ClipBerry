import secrets

from PySide6.QtCore import QMimeData, QObject, QTimer
from PySide6.QtGui import QImage

from . import platform
from .domain import PIXELS, TEXT_LIMIT

MARKER = "application/x-clipberry-origin"
EXCLUSION = ('ExcludeClipboardContentFromMonitorProcessing',)


class Clipboard(QObject):
    def __init__(self, clipboard, policy, worker):
        super().__init__()
        self.qt = clipboard
        self.policy = policy
        self.worker = worker
        self.baseline = platform.sequence()
        self.revision = 0
        self.writing = False
        self.marker = secrets.token_bytes(24)
        self.qt.dataChanged.connect(self.changed)

    def reset(self):
        self.baseline = platform.sequence()
        self.revision += 1

    def changed(self):
        sequence = platform.sequence()
        if self.writing or sequence is not None and sequence == self.baseline:
            return
        self.revision += 1
        revision = self.revision
        self.baseline = sequence
        if not self.policy.active():
            return
        ticket = self.policy.ticket(platform.foreground_process())
        if ticket:
            self.read(revision, sequence, ticket, 0)

    def retry(self, revision, sequence, ticket, attempt):
        if attempt < 4:
            QTimer.singleShot(15 * (attempt + 1), self,
                              lambda: self.read(revision, sequence, ticket, attempt + 1))

    def read(self, revision, sequence, ticket, attempt):
        if revision != self.revision or sequence != platform.sequence() or not self.policy.permits(ticket[0]):
            return
        state = platform.clipboard_state()
        if state == "locked":
            self.retry(revision, sequence, ticket, attempt)
        if state != "ready":
            return
        mime = self.qt.mimeData()
        if mime is None:
            self.retry(revision, sequence, ticket, attempt)
            return
        if (mime.hasFormat(MARKER) and bytes(mime.data(MARKER)) == self.marker
                and sequence == getattr(self, "own_sequence", None)):
            return
        if any(mime.hasFormat(f'application/x-qt-windows-mime;value="{name}"') for name in EXCLUSION):
            return
        if mime.hasUrls() and any(url.isLocalFile() for url in mime.urls()):
            return
        if mime.hasImage() and "image" in ticket[1]["types"]:
            image = self.qt.image()
            if not image.isNull():
                if image.width() * image.height() > PIXELS:
                    self.worker.capture_result.emit("Image exceeds the capture limit.")
                elif sequence == platform.sequence():
                    self.worker.capture(*ticket, QImage(image))
                return
        if mime.hasText():
            value = mime.text()
            if len(value) > TEXT_LIMIT or len(value.encode("utf-8", errors="replace")) > TEXT_LIMIT:
                self.worker.capture_result.emit("Text exceeds the capture limit.")
            elif value and sequence == platform.sequence():
                self.worker.capture(*ticket, value)

    def copy(self, row):
        mime = QMimeData()
        mime.setData(MARKER, self.marker)
        if row["type"] == "image":
            image = row["clipboard_image"]
            if image.isNull():
                return False
            mime.setImageData(image)
        else:
            mime.setText(row["text"])
        self.writing = True
        try:
            self.qt.setMimeData(mime)
            owned_sequence = platform.sequence()
            owns = self.qt.ownsClipboard() or self.qt.mimeData() is mime
            if owns:
                self.own_sequence = owned_sequence
                self.baseline = owned_sequence
                self.revision += 1
            return owns
        finally:
            self.writing = False
            if platform.sequence() != self.baseline:
                QTimer.singleShot(0, self, self.changed)

