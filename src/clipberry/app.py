import os
import sys
import time
from pathlib import Path

from PySide6.QtCore import QLockFile, QObject, QTimer
from PySide6.QtGui import QImage
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from .clipboard import Clipboard
from .domain import DEFAULTS
from .platform import Hotkey
from .privacy import CapturePolicy
from .settings import Settings
from .style import apply, icon
from .ui import Library, Picker
from .worker import Worker


class Controller(QObject):
    def __init__(self, app, directory, background):
        super().__init__()
        self.app = app
        self.settings = dict(DEFAULTS)
        self.exiting = False
        self.initialized = False
        self.first_launch = not (directory / 'clipboard.sqlite3').exists()
        self.policy = CapturePolicy(self.settings)
        self.worker = Worker(directory / "clipboard.sqlite3", self.policy)
        self.worker.result.connect(self.result)
        self.worker.capture_result.connect(self.captured)
        self.clipboard = Clipboard(app.clipboard(), self.policy, self.worker)
        self.tray = QSystemTrayIcon(icon(), self)
        self.tray.activated.connect(self.tray_activated)
        self.hotkey = Hotkey(app, self.show_picker)
        self.library = Library(self)
        self.picker = Picker(self)
        self.settings_window = None
        self.tick = QTimer(self)
        self.tick.setInterval(1000)
        self.tick.timeout.connect(self.check_timer)
        self.last_timed = False
        self.tick.start()
        self.maintenance = QTimer(self)
        self.maintenance.setInterval(60 * 60 * 1000)
        self.maintenance.timeout.connect(self.prune)
        self.maintenance.start()
        self.refresh_timer = QTimer(self, interval=100, singleShot=True)
        self.refresh_timer.timeout.connect(self.refresh)
        self.submit(lambda s: s.settings(), lambda settings: self.load(settings, background),
                    self.database_failed)
        app.aboutToQuit.connect(self.close)

    def load(self, settings, background):
        self.settings = settings
        self.invalidate()
        self.initialized = True
        self.update_appearance()
        self.refresh()
        if not background or not self.tray.isVisible() or not settings["consent"]:
            self.show_library()
        try:
            self.hotkey.register(settings["hotkey"])
        except ValueError as error:
            self.feedback(str(error), notice=background)
        self.prune()
        if self.first_launch:
            self.library.status.setText("Would you like ClipBerry to save future copies? Choose Enable capture to opt in.")

    def database_failed(self, error):
        self.show_library()
        self.feedback(error)
        QMessageBox.warning(self.library, "ClipBerry database", error + "\nBack up the local data folder before attempting recovery.")

    def prune(self):
        settings = dict(self.settings)

        def run(store):
            with store.db:
                return store.prune(settings)

        self.submit(run, self.budget)

    def budget(self, ok):
        self.policy.set_budget(ok)
        if not ok:
            self.feedback("Protected clips exceed the storage budget. Increase the budget or remove clips.")
        self.refresh()

    def submit(self, action, done=None, failed=None):
        self.worker.submit(action, (done, failed))

    def result(self, callbacks, value, error):
        if error:
            (callbacks[1] or self.feedback)(error)
        elif callbacks[0]:
            callbacks[0](value)

    def mutate(self, action, then=None):
        def done(_):
            if then:
                then()
            self.refresh()
            self.prune()
        self.submit(action, done)

    def timed(self):
        return self.settings["until"] > time.time()

    def invalidate(self):
        self.policy.update(self.settings)
        self.clipboard.reset()

    def check_timer(self):
        timed = self.timed()
        if self.initialized and self.last_timed and not timed:
            self.refresh()
        self.last_timed = timed

    def capture_status(self):
        if self.settings["private"]:
            return "Private mode"
        if not self.settings["consent"]:
            return "Capture off"
        if self.settings["paused"] or self.timed():
            return "Paused"
        if self.policy.blocked:
            return "Storage full"
        return "Capture on"

    def update(self, **changes):
        if not self.initialized:
            return
        previous = self.settings
        self.settings = self.settings | changes
        self.invalidate()
        self.last_timed = self.timed()
        snapshot = dict(self.settings)
        self.submit(lambda s: s.save_settings(snapshot), self.budget, self.settings_failed)
        if any(previous[key] != self.settings[key] for key in ("theme", "tray")):
            self.update_appearance()
        self.refresh()

    def settings_failed(self, message):
        self.settings = self.settings | {"paused": True}
        self.invalidate()
        self.refresh()
        self.feedback("Settings could not be saved. Capture is paused for this session. " + message)

    def configure_capture(self, parent=None, toggle=False):
        window = parent if hasattr(parent, "winId") else self.library
        if not self.initialized:
            self.feedback("The local database is unavailable or still opening.")
        elif not self.settings["consent"]:
            if QMessageBox.question(window, "Enable clipboard capture?",
                                    "Save supported future copies to your local ClipBerry library? The current clipboard will be skipped. "
                                    "The database is unencrypted. You can pause or disable capture at any time.") == QMessageBox.StandardButton.Yes:
                self.update(consent=True, paused=False, until=0)
        elif not toggle and (self.settings["private"] or self.settings["paused"] or self.timed() or self.policy.blocked):
            self.open_settings()
        elif QMessageBox.question(window, "Disable clipboard capture?",
                                  "Disable automatic capture? Saved clips will remain in your library.") == QMessageBox.StandardButton.Yes:
            self.update(consent=False)

    def pause_for(self, minutes):
        if self.settings["consent"] and not self.settings["private"]:
            self.update(paused=False, until=time.time() + minutes * 60)

    def toggle_pause(self):
        if not self.settings["consent"]:
            self.show_library()
            self.configure_capture()
        elif self.settings["paused"] or self.timed() or self.settings["private"]:
            self.resume()
        else:
            self.update(paused=True)

    def toggle_private(self, parent=None):
        if self.settings["private"]:
            self.resume(parent if hasattr(parent, 'winId') else None)
        else:
            self.update(private=True)

    def resume(self, parent=None):
        if self.settings["private"]:
            if QMessageBox.question(parent or self.library, "Leave private mode?", "Turn off private mode and resume capture if enabled?") != QMessageBox.StandardButton.Yes:
                return
        self.update(private=False, paused=False, until=0)

    def update_appearance(self):
        apply(self.app, self.settings["theme"])
        self.tray.setVisible(self.settings["tray"] and QSystemTrayIcon.isSystemTrayAvailable())

    def refresh(self):
        self.library.refresh()
        self.picker.refresh()
        if self.settings_window:
            self.settings_window.sync_privacy()
        status = self.capture_status()
        self.tray.setToolTip(f"ClipBerry · {status}")
        if not hasattr(self, "tray_menu"):
            self.tray_menu = QMenu(self.library)
            self.tray_menu.addAction("Open picker", self.show_picker)
            self.tray_menu.addAction("Open library", self.show_library)
            self.tray_menu.addSeparator()
            self.pause_action = self.tray_menu.addAction("Pause capture", self.toggle_pause)
            self.private_action = self.tray_menu.addAction("Private mode", self.toggle_private)
            self.private_action.setCheckable(True)
            self.tray_menu.addAction("Settings", self.open_settings)
            self.tray_menu.addSeparator()
            self.tray_menu.addAction("Exit", self.app.quit)
            self.tray.setContextMenu(self.tray_menu)
        self.pause_action.setText("Enable capture…" if not self.settings["consent"] else
                                  "Pause capture" if status == "Capture on" else "Resume capture…")
        self.private_action.setChecked(self.settings["private"])

    def captured(self, message):
        if message:
            self.feedback(message)
        if not self.refresh_timer.isActive():
            self.refresh_timer.start()

    def feedback(self, message, notice=False):
        self.library.status.setText(message)
        if notice and self.settings["notices"] and self.tray.isVisible():
            self.tray.showMessage("ClipBerry", message, QSystemTrayIcon.MessageIcon.NoIcon, 1600)

    def copy(self, key, then=None):
        def done(row):
            if row and self.clipboard.copy(row):
                self.submit(lambda s: s.copied(key))
                self.feedback("Copied to the clipboard.", notice=then is not None)
                if then:
                    then()
                self.refresh()
            else:
                self.feedback("Clip could not be copied.")
        def prepare(store):
            row = store.get(key)
            if row and row["type"] == "image":
                row["clipboard_image"] = QImage.fromData(row.pop("image_blob"), "PNG")
            return row

        self.submit(prepare, done)

    def tray_activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.show_picker()

    def show_library(self):
        if self.library.isMinimized():
            self.library.showNormal()
        else:
            self.library.show()
        self.library.raise_()
        self.library.activateWindow()
        self.library.refresh_collections()
        self.library.refresh()

    def show_picker(self):
        if self.initialized:
            self.picker.present()
        else:
            self.show_library()

    def open_settings(self):
        self.show_library()
        if self.settings_window is None:
            self.settings_window = Settings(self)
            self.settings_window.finished.connect(self.settings_closed)
        self.settings_window.show()
        self.settings_window.raise_()
        self.settings_window.activateWindow()

    def settings_closed(self):
        self.settings_window.deleteLater()
        self.settings_window = None

    def close(self):
        self.exiting = True
        self.hotkey.close()
        self.tray.hide()
        self.worker.close()


def main():
    # Qt/platform diagnostics can include strings provided by external clipboard owners.
    from PySide6.QtCore import qInstallMessageHandler
    qInstallMessageHandler(lambda *_: None)
    sys.excepthook = lambda *_: None
    app = QApplication(sys.argv)
    app.setApplicationName("ClipBerry")
    app.setWindowIcon(icon())
    app.setQuitOnLastWindowClosed(False)
    directory = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "ClipBerry"
    try:
        directory.mkdir(parents=True, exist_ok=True)
    except OSError:
        QMessageBox.critical(None, "ClipBerry", "Could not create the per-user data folder.")
        return 1
    lock = QLockFile(str(directory / "instance.lock"))
    lock.setStaleLockTime(0)
    import hashlib
    key = "ClipBerry-" + hashlib.sha256(str(directory).casefold().encode()).hexdigest()[:24]
    if not lock.tryLock(100):
        socket = QLocalSocket()
        socket.connectToServer(key)
        if not socket.waitForConnected(1200):
            QMessageBox.warning(None, "ClipBerry", "An existing ClipBerry session is busy.")
        else:
            socket.write(b"show")
            socket.flush()
            socket.waitForBytesWritten(400)
        return 0
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    QLocalServer.removeServer(key)
    if not server.listen(key):
        QMessageBox.warning(None, "ClipBerry", "Could not initialize the local single-instance service.")
        return 1
    apply(app, DEFAULTS["theme"])
    controller = Controller(app, directory, "--tray" in sys.argv)

    def connected():
        while server.hasPendingConnections():
            socket = server.nextPendingConnection()
            controller.show_library()
            socket.disconnected.connect(socket.deleteLater)
            socket.disconnectFromServer()

    server.newConnection.connect(connected)
    result = app.exec()
    server.close()
    lock.unlock()
    return result
