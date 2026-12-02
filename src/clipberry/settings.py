from datetime import datetime
from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QGroupBox, QLineEdit,
    QMessageBox, QPlainTextEdit, QScrollArea, QSpinBox, QVBoxLayout, QWidget,
)

from . import platform
from .backup import export_backup, import_backup
from .domain import TYPES
from .style import THEMES
from .ui import button, combo, label, row_layout


class Settings(QDialog):
    def __init__(self, controller):
        super().__init__(controller.library)
        self.c = controller
        self.setWindowTitle("ClipBerry Settings")
        work = controller.library.screen().availableGeometry()
        self.resize(min(605, work.width() - 18), min(660, work.height() - 48))
        outer = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll, 1)
        page = QWidget(objectName="page")
        scroll.setWidget(page)
        layout = QVBoxLayout(page)
        status = label(self.c.capture_status(), "status")
        privacy = QGroupBox("Privacy and capture")
        form = QFormLayout(privacy)
        form.addRow(status)
        form.addRow(row_layout(button("Enable / disable capture…", self.capture), button("Private mode…", self.private)))
        timed = [button(f"Pause {n} min", lambda _, n=n: self.pause(n)) for n in (5, 15, 60)]
        form.addRow(row_layout(*timed))
        indefinite = button("Pause indefinitely", self.pause_forever)
        self.pause_buttons = (*timed, indefinite)
        self.resume_button = button("Resume…", self.resume)
        form.addRow(row_layout(indefinite, self.resume_button))
        self.checks = {}
        self.add_check(form, "secrets", "Skip suspected secrets")
        self.add_check(form, "managers", "Skip known password manager processes")
        self.add_check(form, "mask", "Mask sensitive-looking text previews")
        form.addRow(label(
            "Filters miss some secrets and may skip ordinary text. Process exclusions use the foreground "
            "application as a best-effort guess. They may miss background copies or protected processes. "
            "ClipBerry stores data locally without encryption and does not control Windows clipboard history.",
            "muted", True))
        self.exclusions = QPlainTextEdit(self.c.settings["exclusions"])
        self.exclusions.setPlaceholderText("One executable name per line")
        self.exclusions.setMaximumHeight(75)
        form.addRow("Excluded apps", self.exclusions)
        self.types = {}
        controls = []
        for kind in TYPES:
            check = QCheckBox(kind.title())
            check.setChecked(kind in self.c.settings["types"])
            self.types[kind] = check
            controls.append(check)
        form.addRow("Capture types", row_layout(*controls))
        layout.addWidget(privacy)
        storage = QGroupBox("Storage and backups")
        form = QFormLayout(storage)
        self.spins = {}
        for key, title, lo, hi in (("count", "Unpinned history", 1, 20000),
                                   ("days", "Retention days", 1, 3650), ("mib", "Storage budget (MiB)", 1, 4096)):
            spin = QSpinBox()
            spin.setRange(lo, hi)
            spin.setValue(self.c.settings[key])
            self.spins[key] = spin
            form.addRow(title, spin)
        form.addRow(label("Automatic cleanup keeps pins and snippets. The database file can retain unused space.", "muted", True))
        self.history = QCheckBox("Include unpinned history in backup")
        self.history.setChecked(True)
        self.images = QCheckBox("Include images in backup")
        self.images.setChecked(True)
        form.addRow(self.history)
        form.addRow(self.images)
        form.addRow(row_layout(button("Export backup…", self.export), button("Merge backup…", lambda: self.import_file(False)),
                               button("Replace from backup…", lambda: self.import_file(True))))
        form.addRow(row_layout(button("Clear history…", lambda: self.clear(False)),
                               button("Clear all clips…", lambda: self.clear(True))))
        layout.addWidget(storage)
        display = QGroupBox("Appearance and Windows")
        form = QFormLayout(display)
        self.theme = combo((name, name) for name in (*THEMES, "System"))
        self.theme.setCurrentText(self.c.settings["theme"])
        form.addRow("Theme", self.theme)
        self.add_check(form, "motion", "Animate the quick picker")
        self.add_check(form, "tray", "Keep ClipBerry in the system tray when closed")
        self.add_check(form, "notices", "Show taskbar notifications")
        self.start = QCheckBox("Start with Windows")
        self.start_requested = False
        try:
            self.start.setChecked(platform.startup())
        except OSError:
            self.start.setEnabled(False)
        self.start.toggled.connect(self.mark_start)
        form.addRow(self.start)
        self.hotkey = QLineEdit(self.c.settings["hotkey"])
        self.hotkey.setPlaceholderText("Ctrl+Alt+V")
        form.addRow("Global picker shortcut", self.hotkey)
        form.addRow(label("Use Ctrl, Alt, Shift or Win with a letter, digit or F-key. Windows reserves Win+V.", "muted", True))
        layout.addWidget(display)
        self.status = status
        self.error = label("", "muted", True)
        outer.addWidget(self.error)
        boxes = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        boxes.accepted.connect(self.save)
        boxes.rejected.connect(self.reject)
        outer.addWidget(boxes)
        self.sync_privacy()

    def sync_privacy(self):
        settings = self.c.settings
        self.status.setText(self.c.capture_status())
        for control in self.pause_buttons:
            control.setEnabled(settings['consent'] and not settings['private'])
        self.resume_button.setEnabled(settings['private'] or settings['paused'] or self.c.timed())

    def mark_start(self):
        self.start_requested = True

    def add_check(self, form, key, name):
        check = QCheckBox(name)
        check.setChecked(self.c.settings[key])
        self.checks[key] = check
        form.addRow(check)

    def capture(self):
        self.c.configure_capture(self, toggle=True)
        self.sync_privacy()

    def private(self):
        self.c.toggle_private(self)
        self.sync_privacy()

    def resume(self):
        self.c.resume(self)
        self.sync_privacy()

    def pause(self, minutes):
        self.c.pause_for(minutes)
        self.sync_privacy()

    def pause_forever(self):
        self.c.update(paused=True, until=0)
        self.sync_privacy()

    def save(self):
        values = {key: check.isChecked() for key, check in self.checks.items()}
        values.update({key: spin.value() for key, spin in self.spins.items()})
        values.update(theme=self.theme.currentData(), hotkey=self.hotkey.text().strip(),
                      exclusions=self.exclusions.toPlainText()[:8192],
                      types=[kind for kind, check in self.types.items() if check.isChecked()])
        try:
            self.c.hotkey.register(values["hotkey"])
        except ValueError as error:
            self.error.setText(str(error))
            return
        if self.start_requested:
            try:
                platform.startup(self.start.isChecked())
            except OSError:
                try:
                    self.c.hotkey.register(self.c.settings["hotkey"])
                except ValueError:
                    self.c.feedback("The previous shortcut is now unavailable.")
                self.error.setText("Windows denied the startup change.")
                return
        self.c.update(**values)
        self.accept()

    def report(self, message):
        if self.c.settings_window is self:
            self.error.setText(message)
        else:
            self.c.feedback(message)

    def export(self):
        if QMessageBox.question(self, "Export backup?",
                                "The exported backup is unencrypted and may contain private clipboard content. Continue?") != QMessageBox.StandardButton.Yes:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export ClipBerry backup", "ClipBerry-backup.json", "JSON (*.json)")
        if path:
            history, images = self.history.isChecked(), self.images.isChecked()
            self.c.submit(lambda s: export_backup(s, path, history, images),
                          lambda _: self.report("Backup exported."), self.report)

    def import_file(self, replacing):
        path, _ = QFileDialog.getOpenFileName(self, "Import ClipBerry backup", "", "JSON (*.json)")
        if not path:
            return
        safety = None
        if replacing:
            if QMessageBox.question(self, "Replace library?",
                                    "Replace all clips and collections? ClipBerry must first save an unencrypted backup of the current library.") != QMessageBox.StandardButton.Yes:
                return
            suggestion = f"ClipBerry-before-replace-{datetime.now():%Y%m%d-%H%M%S}.json"
            safety, _ = QFileDialog.getSaveFileName(self, "Save pre-replace backup", suggestion, "JSON (*.json)")
            if not safety:
                return
            if Path(safety).resolve() == Path(path).resolve():
                self.error.setText("Choose a different path for the pre-replace backup.")
                return

        def finished(within_budget):
            self.report("Backup imported." if within_budget else "Backup imported. Protected clips exceed the storage budget.")
            self.c.library.refresh_collections()
            self.c.budget(within_budget)

        self.c.submit(lambda s: import_backup(s, path, safety), finished,
                      lambda _: self.report("Import failed. Library data was preserved."))

    def clear(self, all_clips):
        message = ("Permanently delete every clip, including pins and snippets?" if all_clips else
                   "Permanently delete unpinned history? Pins and snippets will be kept.")
        if QMessageBox.question(self, "Clear ClipBerry clips?", message) == QMessageBox.StandardButton.Yes:
            self.c.invalidate()
            self.c.mutate(lambda s: s.change("clear_all" if all_clips else "clear"),
                          lambda: self.report("Clips cleared."))
