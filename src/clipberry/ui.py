from datetime import datetime, timedelta, timezone
from pathlib import Path

from PySide6.QtCore import QByteArray, QBuffer, QEasingCurve, QEvent, QIODevice, QPropertyAnimation, QRect, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QCursor, QDesktopServices, QFont, QGuiApplication, QImageReader, QKeySequence, QPainter, QPalette, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox,
    QFileDialog, QFormLayout, QFrame, QGroupBox, QHBoxLayout, QInputDialog, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPlainTextEdit,
    QMenu, QPushButton, QSplitter, QStyle, QStyledItemDelegate, QTabBar, QVBoxLayout, QWidget,
)

from .domain import TEXT_LIMIT, TYPES, classify, preview, sensitive, valid_link
from .style import THEMES, berry

ROLE = Qt.ItemDataRole.UserRole
KINDS = ("All", "Text", "Links", "Images", "Code", "Pinned")
FILTERS = (None, "text", "link", "image", "code", "pinned")


def label(value, name="", wrap=False):
    widget = QLabel(value)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setObjectName(name)
    widget.setWordWrap(wrap)
    return widget


def button(value, action, primary=False):
    widget = QPushButton(value)
    widget.setAutoDefault(False)
    if primary:
        widget.setObjectName("primary")
    widget.clicked.connect(action)
    return widget


def combo(values):
    box = QComboBox()
    for title, data in values:
        box.addItem(title, data)
    return box


def shortcut(widget, key, action):
    QShortcut(QKeySequence(key), widget, activated=action)


def row_layout(*widgets):
    layout = QHBoxLayout()
    for widget in widgets:
        layout.addWidget(widget)
    return layout


def local_stamp(value):
    return datetime.fromisoformat(value).astimezone().strftime("%d %b %Y, %H:%M")


def age(value):
    elapsed = datetime.now(timezone.utc) - datetime.fromisoformat(value)
    if elapsed.total_seconds() < 60:
        return "Just now"
    if elapsed.total_seconds() < 3600:
        return f"{elapsed.seconds // 60} min ago"
    return local_stamp(value)


def picker_geometry(point, work):
    width, height = min(420, work.width()), min(520, work.height())
    x = max(work.left(), min(point.x() - 20, work.right() - width + 1))
    y = max(work.top(), min(point.y() - 20, work.bottom() - height + 1))
    return QRect(x, y, width, height)


def detail_row(store, key):
    row = store.get(key)
    if row and row["type"] == "image":
        buffer = QBuffer()
        buffer.setData(QByteArray(row.pop("image_blob")))
        buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        reader = QImageReader(buffer, b"png")
        size = reader.size()
        if size.isValid():
            reader.setScaledSize(size.scaled(QSize(300, 265), Qt.AspectRatioMode.KeepAspectRatio))
        row["thumbnail"] = reader.read()
    return row


class ClipRows(QStyledItemDelegate):
    def __init__(self, view, settings):
        super().__init__(view)
        self.settings = settings

    def sizeHint(self, option, index):
        return QSize(160, 58)

    def paint(self, painter, option, index):
        badge, primary, description, pinned = index.data(ROLE + 1)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        colors = THEMES.get(self.settings()["theme"])
        palette = option.palette
        if colors:
            background, _, tint, accent, ink, muted = map(QColor, colors)
        else:
            background = palette.color(QPalette.ColorRole.Base)
            tint = palette.color(QPalette.ColorRole.Highlight)
            accent = palette.color(QPalette.ColorRole.Link)
            ink = palette.color(QPalette.ColorRole.Text)
            muted = palette.color(QPalette.ColorRole.PlaceholderText)
            if selected:
                ink = muted = accent = palette.color(QPalette.ColorRole.HighlightedText)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        card = option.rect.adjusted(3, 2, -3, -2)
        painter.setBrush(tint if selected else background)
        painter.setPen(QPen(accent, 1) if selected and self.parent().hasFocus() else Qt.PenStyle.NoPen)
        painter.drawRoundedRect(card, 10, 10)
        badge_rect = QRect(card.x() + 9, card.y() + 12, 30, 30)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(background if selected and colors else tint)
        painter.drawRoundedRect(badge_rect, 8, 8)
        painter.setPen(accent)
        painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, badge)
        text_left = badge_rect.right() + 9
        width = max(0, card.right() - text_left - (28 if pinned else 8))
        painter.setPen(ink)
        heading = QFont(option.font)
        heading.setWeight(QFont.Weight.DemiBold)
        painter.setFont(heading)
        title = painter.fontMetrics().elidedText(primary, Qt.TextElideMode.ElideRight, width)
        painter.drawText(QRect(text_left, card.y() + 5, width, 22), Qt.AlignmentFlag.AlignVCenter, title)
        painter.setFont(option.font)
        painter.setPen(muted)
        detail = painter.fontMetrics().elidedText(description, Qt.TextElideMode.ElideRight, width)
        painter.drawText(QRect(text_left, card.y() + 27, width, 20), Qt.AlignmentFlag.AlignVCenter, detail)
        if pinned:
            painter.setPen(accent)
            painter.drawText(QRect(card.right() - 25, card.y(), 20, card.height()), Qt.AlignmentFlag.AlignCenter, "★")
        painter.restore()


def fill_list(widget, rows, mask):
    selected = widget.currentItem().data(ROLE) if widget.currentItem() else None
    widget.blockSignals(True)
    widget.clear()
    active = 0
    for index, row in enumerate(rows):
        caption = preview(row, mask)
        category = row["type"].title()
        badge = {"text": "Aa", "link": "↗", "code": "</>", "image": "▧"}[row["type"]]
        description = f"{category}  ·  {age(row['last_used_at'])}"
        if row["collection"]:
            description += f"  ·  {row['collection']}"
        item = QListWidgetItem(f"{caption[:110]}\n{description}" + (" · Pinned" if row["pinned"] else ""))
        item.setData(ROLE, row["id"])
        item.setData(ROLE + 1, (badge, caption[:300], description, row["pinned"]))
        widget.addItem(item)
        if selected == row["id"]:
            active = index
    widget.setCurrentRow(active)
    widget.blockSignals(False)


class Picker(QDialog):
    def __init__(self, controller):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.c = controller
        self.setWindowTitle("ClipBerry Quick Picker")
        self.setObjectName("page")
        self.resize(420, 520)
        self.setMinimumSize(320, 330)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 13, 15, 13)
        mascot = label("")
        mascot.setPixmap(berry(38))
        mascot.setFixedSize(38, 38)
        self.status = label("", "status")
        header = row_layout(mascot, label("clipberry.", "brand"))
        header.addStretch()
        header.addWidget(self.status)
        header.addWidget(button("×", self.hide))
        header.itemAt(header.count()-1).widget().setAccessibleName("Close picker")
        layout.addLayout(header)
        self.search = QLineEdit()
        self.search.setAccessibleName("Search clipboard history")
        self.search.setPlaceholderText("Search your clipboard…")
        self.search_timer = QTimer(self, interval=70, singleShot=True)
        self.search_timer.timeout.connect(self.refresh)
        self.search.textChanged.connect(self.invalidate_search)
        self.pending = False
        layout.addWidget(self.search)
        self.tabs = QTabBar()
        for tab in KINDS:
            self.tabs.addTab(tab)
        self.tabs.setExpanding(False)
        self.tabs.currentChanged.connect(self.refresh)
        layout.addWidget(self.tabs)
        self.items = QListWidget()
        self.items.setAccessibleName("Clipboard results")
        self.items.setItemDelegate(ClipRows(self.items, lambda: self.c.settings))
        self.items.setUniformItemSizes(True)
        self.items.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.items.customContextMenuRequested.connect(self.clip_menu)
        self.items.itemDoubleClicked.connect(lambda _: self.copy())
        self.items.itemActivated.connect(lambda _: self.copy())
        layout.addWidget(self.items, 1)
        self.empty = label("No clips yet. Enable capture in the library and copy something.", "muted", True)
        layout.addWidget(self.empty)
        layout.addWidget(label("↑ ↓ Navigate     Enter Copy     Esc Close", "muted"))
        self.pause = button("Pause 15 min", self.toggle_pause)
        layout.addLayout(row_layout(self.pause, button("Open library", self.open_library, True)))
        for widget in (self.search, self.items):
            widget.installEventFilter(self)
        shortcut(self, "Ctrl+F", self.search.setFocus)
        shortcut(self, "Ctrl+P", self.pin)
        self.serial = 0
        self.fade = QPropertyAnimation(self, b"windowOpacity", self)
        self.fade.setDuration(145)
        self.fade.setStartValue(0.76)
        self.fade.setEndValue(1.0)
        self.fade.setEasingCurve(QEasingCurve.Type.OutCubic)

    def eventFilter(self, widget, event):
        if event.type() == QEvent.Type.KeyPress:
            key = event.key()
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.copy()
                return True
            if widget == self.search and key in (Qt.Key.Key_Up, Qt.Key.Key_Down) and self.items.count():
                step = 1 if key == Qt.Key.Key_Down else -1
                self.items.setCurrentRow((self.items.currentRow() + step) % self.items.count())
                return True
        return super().eventFilter(widget, event)

    def reject(self):
        self.hide()

    def toggle_pause(self):
        if self.c.settings["consent"]:
            if self.c.settings["private"] or self.c.settings["paused"] or self.c.timed():
                self.c.resume()
            else:
                self.c.pause_for(15)
        else:
            self.open_library()
            self.c.open_settings()

    def clip_menu(self, point):
        item = self.items.itemAt(point)
        if item is None or self.pending:
            return
        self.items.setCurrentItem(item)
        menu = QMenu(self)
        menu.addAction("Copy", self.copy)
        menu.addAction("Unpin" if item.data(ROLE + 1)[3] else "Pin", self.pin)
        menu.exec(self.items.viewport().mapToGlobal(point))

    def pin(self):
        if not self.pending and (item := self.items.currentItem()):
            key = item.data(ROLE)
            self.c.mutate(lambda s: s.change("pin", key))

    def copy(self):
        if not self.pending and (item := self.items.currentItem()):
            self.c.copy(item.data(ROLE), self.hide)

    def open_library(self):
        self.hide()
        self.c.show_library()

    def invalidate_search(self):
        self.serial += 1
        self.pending = True
        self.search_timer.start()

    def refresh(self):
        self.status.setText(self.c.capture_status())
        stopped = self.c.settings["paused"] or self.c.settings["private"] or self.c.timed()
        self.pause.setText("Enable capture…" if not self.c.settings["consent"] else "Resume…" if stopped else "Pause 15 min")
        if not self.isVisible():
            return
        self.serial += 1
        serial = self.serial
        self.pending = True
        query, kind = self.search.text(), FILTERS[self.tabs.currentIndex()]
        self.c.submit(lambda s: s.search(query, kind), lambda rows: self.render(rows) if serial == self.serial else None)

    def render(self, rows):
        self.pending = False
        fill_list(self.items, rows, self.c.settings["mask"])
        self.empty.setText("No matching clips." if self.search.text().strip() or self.tabs.currentIndex() else
                           "No clips yet. Enable capture in the library and copy something.")
        self.empty.setVisible(not rows)

    def present(self):
        point = QCursor.pos()
        screen = QGuiApplication.screenAt(point) or QGuiApplication.primaryScreen()
        self.setGeometry(picker_geometry(point, screen.availableGeometry()))
        self.show()
        self.raise_()
        self.activateWindow()
        self.search.setFocus()
        self.search.selectAll()
        self.refresh()
        self.fade.stop()
        if self.c.settings["motion"]:
            self.fade.start()
        else:
            self.setWindowOpacity(1.0)


class Library(QMainWindow):
    def __init__(self, controller):
        super().__init__()
        self.c = controller
        self.setWindowTitle("ClipBerry Library")
        work = QGuiApplication.primaryScreen().availableGeometry()
        self.setMinimumSize(650, 360)
        self.resize(min(1040, work.width() - 18), min(650, work.height() - 48))
        page = QWidget(objectName="page")
        self.setCentralWidget(page)
        outer = QHBoxLayout(page)
        outer.setContentsMargins(18, 18, 18, 18)
        rail = QFrame(objectName="rail")
        sidebar = QVBoxLayout(rail)
        self.sections = {}
        mascot = label("")
        mascot.setPixmap(berry(46))
        sidebar.addLayout(row_layout(mascot, label("clipberry.", "brand")))
        for section in ("History", "Pinned", "Snippets", "Collections"):
            entry = button(section, lambda _, name=section: self.switch(name))
            entry.setObjectName("railLink")
            entry.setCheckable(True)
            entry.setChecked(section == "History")
            self.sections[section] = entry
            sidebar.addWidget(entry)
        settings_link = button("Settings", self.c.open_settings)
        settings_link.setObjectName("railLink")
        sidebar.addWidget(settings_link)
        sidebar.addStretch()
        self.capture = label("", "status", True)
        sidebar.addWidget(self.capture)
        self.capture_button = button("Enable capture…", self.c.configure_capture)
        sidebar.addWidget(self.capture_button)
        outer.addWidget(rail)
        main = QVBoxLayout()
        outer.addLayout(main, 1)
        self.section = "History"
        self.heading = label(self.section, "heading")
        heading_row = QHBoxLayout()
        heading_row.addWidget(self.heading, 1)
        heading_row.addWidget(button("+ New snippet", lambda: self.edit(None), True))
        main.addLayout(heading_row)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search text, titles, tags or collections…")
        self.search.setAccessibleName("Search library")
        main.addWidget(self.search)
        self.filter = combo(zip(KINDS, FILTERS))
        self.filter.setAccessibleName("Clip type")
        self.when = combo([("Any date", None), ("Last 24 hours", 1), ("Last 7 days", 7), ("Last 30 days", 30)])
        self.when.setAccessibleName("Date range")
        self.order = combo([("Most recent", False), ("Name", True)])
        self.order.setAccessibleName("Sort by")
        main.addLayout(row_layout(self.filter, self.when, self.order))
        self.collection_box = QWidget()
        controls = QHBoxLayout(self.collection_box)
        controls.setContentsMargins(0, 0, 0, 0)
        self.collections = combo([("All collections", None)])
        self.collections.setAccessibleName("Collection")
        controls.addWidget(self.collections, 1)
        controls.addWidget(button("New", lambda: self.edit_collection(False)))
        controls.addWidget(button("Edit", lambda: self.edit_collection(True)))
        controls.addWidget(button("Delete", self.remove_collection))
        main.addWidget(self.collection_box)
        self.collection_box.hide()
        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.items = QListWidget()
        self.items.setAccessibleName("Library results")
        self.items.setItemDelegate(ClipRows(self.items, lambda: self.c.settings))
        self.items.setUniformItemSizes(True)
        self.items.itemDoubleClicked.connect(lambda item: self.c.copy(item.data(ROLE)))
        self.items.currentItemChanged.connect(self.select)
        splitter.addWidget(self.items)
        self.detail = QFrame(objectName="card")
        detail = QVBoxLayout(self.detail)
        self.title = label("Select a clip", "heading", True)
        detail.addWidget(self.title)
        self.meta = label("", "muted", True)
        detail.addWidget(self.meta)
        self.content = QPlainTextEdit(readOnly=True)
        self.content.setAccessibleName("Clip text")
        self.image = label("")
        self.image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image.setMinimumHeight(115)
        self.image.hide()
        detail.addWidget(self.content, 1)
        detail.addWidget(self.image, 1)
        self.actions = QWidget()
        actions = QVBoxLayout(self.actions)
        actions.setContentsMargins(0, 0, 0, 0)
        self.copy_button = button("Copy", self.copy, True)
        self.pin_button = button("Pin", lambda: self.change("pin"))
        self.edit_button = button("Edit text…", lambda: self.edit(self.row))
        self.link_button = button("Open link", self.open_link)
        self.mask_button = button("Reveal text", self.reveal)
        actions.addLayout(row_layout(self.copy_button, self.pin_button, self.edit_button, self.link_button))
        actions.addLayout(row_layout(button("Details…", self.metadata), button("Export…", self.export_item),
                                     button("Delete…", self.delete), self.mask_button))
        self.actions.hide()
        detail.addWidget(self.actions)
        splitter.addWidget(self.detail)
        splitter.setSizes([290, 430])
        main.addWidget(splitter, 1)
        self.status = label("", "muted", True)
        main.addWidget(self.status)
        self.search_timer = QTimer(self, interval=90, singleShot=True)
        self.search_timer.timeout.connect(self.refresh)
        self.search.textChanged.connect(lambda: self.search_timer.start())
        for control in (self.filter, self.when, self.order, self.collections):
            control.currentIndexChanged.connect(self.refresh)
        shortcut(self, "Ctrl+F", self.search.setFocus)
        shortcut(self, "Ctrl+N", lambda: self.edit(None))
        self.serial = 0
        self.select_serial = 0
        self.row = None
        self.refresh()

    def switch(self, section):
        self.section = section
        for name, entry in self.sections.items():
            entry.setChecked(name == section)
        self.heading.setText(section)
        self.collection_box.setVisible(section == "Collections")
        self.refresh_collections()
        self.refresh()

    def refresh_collections(self):
        def render(rows):
            key = self.collections.currentData()
            self.collections.blockSignals(True)
            self.collections.clear()
            self.collections.addItem("All collections", None)
            for row in rows:
                self.collections.addItem(row["name"], row["id"])
            self.collections.setCurrentIndex(max(0, self.collections.findData(key)))
            self.collections.blockSignals(False)
            if self.section == "Collections":
                self.refresh()
        self.c.submit(lambda s: s.collections(), render)

    def refresh(self):
        status = self.c.capture_status()
        self.capture.setText(status)
        self.capture_button.setText("Enable capture…" if not self.c.settings["consent"] else
                                    "Pause…" if status == "Capture on" else "Capture controls…")
        if not self.isVisible():
            return
        self.serial += 1
        serial = self.serial
        query, kind, section = self.search.text(), self.filter.currentData(), self.section
        collection = self.collections.currentData() if section == "Collections" else None
        days = self.when.currentData()
        since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat() if days else None
        by_name = self.order.currentData()
        self.c.submit(lambda s: s.search(query, kind, section, collection, since, by_name),
                      lambda rows: self.render(rows) if serial == self.serial else None)

    def render(self, rows):
        fill_list(self.items, rows, self.c.settings["mask"])
        self.select(self.items.currentItem())
        if not rows:
            self.title.setText("No matching clips" if self.search.text() or self.filter.currentIndex() else
                               "Your clips will appear here" if self.section == "History" else f"No {self.section.lower()} yet")
            hints = {"History": "Enable capture and copy something to get started.",
                     "Snippets": "Select New snippet to save reusable text.",
                     "Pinned": "Pin a clip to keep it through automatic cleanup.",
                     "Collections": "Create a collection, then assign clips from Details."}
            self.meta.setText(hints[self.section])

    def select(self, item, *_):
        self.select_serial += 1
        serial = self.select_serial
        self.row = None
        self.actions.hide()
        self.content.clear()
        self.image.clear()
        self.image.hide()
        self.content.show()
        if item:
            key = item.data(ROLE)
            self.c.submit(lambda s: detail_row(s, key), lambda row: self.display(row) if serial == self.select_serial and row else None)

    def display(self, row):
        self.row = row
        image = row["type"] == "image"
        masked = not image and self.c.settings["mask"] and sensitive(row["text"])
        self.title.setText(preview(row, self.c.settings["mask"])[:70])
        tags = ", ".join(row["tags"])
        copies = f"{row['copy_count']} copies" if row['copy_count'] != 1 else "1 copy"
        self.meta.setText(f"{row['type'].title()}  ·  {copies}  ·  Added {local_stamp(row['created_at'])}\n"
                          f"Last copied {local_stamp(row['last_used_at'])}" +
                          (f"  ·  {row['language']}" if row["language"] else "") + (f"\nTags: {tags}" if tags else ""))
        self.content.setObjectName("codePreview" if row["type"] == "code" and not masked else "")
        self.content.style().unpolish(self.content)
        self.content.style().polish(self.content)
        self.content.setVisible(not image)
        self.image.setVisible(image)
        if image:
            if not row["thumbnail"].isNull():
                self.image.setPixmap(QPixmap.fromImage(row["thumbnail"]))
            else:
                self.image.setText("Image could not be decoded.")
        else:
            self.content.setPlainText("Sensitive-looking text is hidden." if masked else row["text"])
        self.mask_button.setVisible(masked)
        self.link_button.setVisible(row["type"] == "link" and not masked)
        self.edit_button.setVisible(not image)
        self.pin_button.setText("Unpin" if row["pinned"] else "Pin")
        self.actions.show()

    def reveal(self):
        if self.row:
            self.content.setPlainText(self.row["text"])
            self.mask_button.hide()
            self.link_button.setVisible(self.row["type"] == "link")

    def copy(self):
        if self.row:
            self.c.copy(self.row["id"])

    def change(self, action):
        if self.row:
            key = self.row["id"]
            self.c.mutate(lambda s: s.change(action, key))

    def delete(self):
        if not self.row:
            return
        key = self.row["id"]
        if QMessageBox.question(self, "Delete clip?", "Permanently remove the selected clip from ClipBerry?") == QMessageBox.StandardButton.Yes:
            self.c.mutate(lambda store: store.change("delete", key))

    def open_link(self):
        if self.row:
            value = self.row["text"].strip()
            url = QUrl(value, QUrl.ParsingMode.StrictMode)
            if valid_link(value) and url.isValid() and url.host():
                if not QDesktopServices.openUrl(url):
                    self.c.feedback("Windows could not open the link.")

    def export_item(self):
        if not self.row:
            return
        key = self.row["id"]
        image = self.row["type"] == "image"
        suffix = ".png" if image else ".txt"
        path, _ = QFileDialog.getSaveFileName(self, "Export clip", "ClipBerry" + suffix,
                                              "PNG (*.png)" if image else "Text (*.txt)")
        if path:
            def export(store):
                row = store.get(key)
                if row is None:
                    raise ValueError("Clip no longer exists")
                data = row["image_blob"] if image else row["text"].encode("utf-8")
                Path(path).write_bytes(data)

            self.c.submit(export, lambda _: self.c.feedback("Clip exported."))

    def edit(self, row):
        self.c.submit(lambda s: s.collections(), lambda collections: self.editor(row, collections))

    def metadata(self):
        if self.row:
            row = self.row
            self.c.submit(lambda s: s.collections(), lambda rows: self.editor(row, rows, metadata=True))

    def editor(self, row, collections, metadata=False):
        dialog = QDialog(self)
        dialog.setWindowTitle("Clip details" if metadata else "Edit text" if row else "New snippet")
        dialog.resize(475, 360 if not metadata else 220)
        layout = QFormLayout(dialog)
        source = row or {}
        title = QLineEdit(source.get("title", ""))
        title.setMaxLength(250)
        collection = combo([("No collection", None)] + [(c["name"], c["id"]) for c in collections])
        collection.setCurrentIndex(max(0, collection.findData(source.get("collection_id"))))
        tags = QLineEdit(", ".join(source.get("tags", [])))
        tags.setMaxLength(4096)
        language = QLineEdit(source.get("language", ""))
        language.setMaxLength(60)
        text = QPlainTextEdit()
        layout.addRow("Title", title)
        if not metadata:
            text.setPlainText(source.get("text") or "")
            layout.addRow("Text", text)
        layout.addRow("Language", language)
        layout.addRow("Tags (comma separated)", tags)
        layout.addRow("Collection", collection)
        replace = QCheckBox("Replace this snippet")
        if source.get("is_snippet") and not metadata:
            layout.addRow(replace)
        elif row and not metadata:
            layout.addRow(label("Edits are saved as a new snippet.", "muted"))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        error = label("", "status", True)
        error.hide()
        layout.addRow(error)
        layout.addRow(buttons)
        buttons.rejected.connect(dialog.reject)

        def save():
            value = text.toPlainText()
            names = list(dict.fromkeys(v.strip() for v in tags.text().split(",") if v.strip()))
            if len(names) > 64 or any(len(v.encode("utf-8")) > 256 for v in names):
                error.setText("Use up to 64 tags, each at most 256 bytes.")
                error.show()
                return
            if not metadata and (not value or len(value.encode("utf-8")) > TEXT_LIMIT):
                error.setText("Enter text between 1 byte and 256 KiB.")
                error.show()
                return
            name, key, lang = title.text().strip(), collection.currentData(), language.text().strip()
            replacement = source.get("id") if replace.isChecked() else None
            if metadata:
                operation = lambda s: s.metadata(source["id"], name, key, lang, names)
            else:
                kind = "code" if lang and classify(value) != "link" else classify(value)
                operation = lambda s: s.snippet(kind, value, title=name, tags=names, collection=key,
                                                language=lang, replace=replacement)
            self.c.mutate(operation)
            dialog.accept()

        buttons.accepted.connect(save)
        dialog.exec()

    def edit_collection(self, edit):
        key = self.collections.currentData() if edit else None
        current = self.collections.currentText() if key else ""
        if edit and not key:
            self.c.feedback("Select a collection to edit.")
            return
        name, ok = QInputDialog.getText(self, "Collection", "Name", text=current)
        if not ok:
            return
        name = name.strip()
        if not name or len(name.encode("utf-8")) > 256:
            self.c.feedback("Enter a collection name up to 256 bytes.")
            return
        color = QColorDialog.getColor(parent=self, title="Collection color")
        if color.isValid():
            color_name = color.name()
            self.c.mutate(lambda s: s.collection(name, color_name, key), self.refresh_collections)

    def remove_collection(self):
        key = self.collections.currentData()
        if not key:
            self.c.feedback("Select a collection to delete.")
        elif QMessageBox.question(self, "Delete collection?", "Remove this collection and keep its clips?") == QMessageBox.StandardButton.Yes:
            self.c.mutate(lambda s: s.change("remove_collection", key), self.refresh_collections)

    def closeEvent(self, event):
        if self.c.settings["tray"] and self.c.tray.isVisible() and not self.c.exiting:
            event.ignore()
            self.hide()
        else:
            event.accept()
            self.c.app.quit()

