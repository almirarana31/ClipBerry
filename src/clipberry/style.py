from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap

THEMES = {
    "Berry Milk": ("#FAF7FF", "#FFFFFF", "#E8DDF8", "#7253A6", "#30243F", "#655771"),
    "Matcha": ("#F2FAF1", "#FFFFFF", "#D5EBD2", "#386647", "#263B2A", "#49634F"),
    "Strawberry": ("#FFF5F7", "#FFFFFF", "#F8DDE6", "#9A3658", "#451D32", "#714B5E"),
    "Blueberry": ("#F3F6FF", "#FFFFFF", "#DDE7FF", "#4059A1", "#263354", "#4E5D7A"),
    "Midnight": ("#231D30", "#30283E", "#493D5F", "#DCC4FF", "#FAF4FF", "#D1C5E3"),
}


def berry(size=64):
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(size / 64, size / 64)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#7253A6"))
    painter.drawEllipse(QRectF(7, 15, 50, 45))
    painter.setBrush(QColor("#C8E6D3"))
    painter.save()
    painter.translate(30, 15)
    painter.rotate(-32)
    painter.drawEllipse(QRectF(-1, -8, 21, 11))
    painter.restore()
    painter.save()
    painter.translate(32, 15)
    painter.rotate(36)
    painter.drawEllipse(QRectF(-17, -6, 18, 9))
    painter.restore()
    painter.setBrush(QColor("#FAF7FF"))
    for x in (23, 41):
        painter.drawEllipse(QPointF(x, 34), 2.6, 3.3)
    painter.setBrush(QColor("#CBADEB"))
    for x in (17, 47):
        painter.drawEllipse(QPointF(x, 41), 3.6, 2.2)
    painter.setPen(QPen(QColor("#FAF7FF"), 2))
    painter.drawArc(QRectF(27, 33, 10, 12), 190 * 16, 160 * 16)
    painter.end()
    return pixmap


def icon():
    return QIcon(berry())


def apply(app, name):
    if name == "System":
        app.setStyleSheet("")
        return
    bg, surface, tint, accent, ink, muted = THEMES.get(name, THEMES["Berry Milk"])
    button_text = "#30243F" if name == "Midnight" else "#FFFFFF"
    app.setStyleSheet(f"""
        QWidget {{ color: {ink}; font-family: 'Segoe UI'; font-size: 10pt; }}
        QDialog, QMainWindow, QWidget#page {{ background: {bg}; }}
        QLabel#brand {{ color: {accent}; font-size: 21pt; font-weight: 750; }}
        QFrame#rail {{ background: {tint}; border-radius: 12px; }}
        QPushButton#railLink {{ text-align: left; padding-left: 12px; }}
        QPushButton#railLink:checked {{ background: {surface}; font-weight: 650; }}
        QLabel#heading {{ font-size: 17pt; font-weight: 700; }}
        QLabel#muted {{ color: {muted}; }}
        QLabel#status {{ background: {tint}; border-radius: 10px; padding: 5px 10px; }}
        QFrame#card {{ background: {surface}; border: 1px solid {tint}; border-radius: 12px; }}
        QLineEdit, QPlainTextEdit, QListWidget, QComboBox, QSpinBox, QDateEdit {{
            background: {surface}; border: 1px solid {tint}; border-radius: 9px; padding: 6px;
            selection-background-color: {tint}; selection-color: {ink}; }}
        QPushButton {{ background: {tint}; border: 1px solid transparent; border-radius: 9px;
            padding: 6px 10px; min-height: 18px; }}
        QPushButton#primary {{ background: {accent}; color: {button_text}; font-weight: 650; }}
        QPushButton:checked, QPushButton:hover, QComboBox:hover {{ border: 1px solid {accent}; }}
        QPushButton:disabled {{ color: {muted}; background: transparent; }}
        QLineEdit:focus, QPlainTextEdit:focus, QListWidget:focus, QPushButton:focus,
        QComboBox:focus, QSpinBox:focus, QDateEdit:focus {{ border: 1px solid {accent}; }}
        QListWidget::item:selected, QMenu::item:selected {{ background: {tint}; color: {ink}; }}
        QPlainTextEdit#codePreview {{ background: #30243F; color: #FAF7FF; padding: 10px; }}
        QSplitter::handle {{ background: transparent; width: 8px; }}
        QSplitter::handle:hover {{ background: {tint}; }}
        QComboBox::drop-down {{ border: 0; width: 20px; }}
        QScrollArea {{ border: 0; }}
        QScrollBar:vertical {{ background: transparent; width: 11px; margin: 3px 1px; }}
        QScrollBar::handle:vertical {{ min-height: 24px; background: {tint}; border-radius: 4px; }}
        QScrollBar::handle:hover:vertical {{ background: {accent}; }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
        QMenu {{ background: {surface}; border: 1px solid {tint}; }}
        QMenu::item {{ padding: 6px 22px; }}
        QTabBar::tab {{ padding: 7px 8px; border-bottom: 2px solid transparent; }}
        QTabBar::tab:selected {{ border-color: {accent}; font-weight: 650; }}
        QGroupBox {{ border: 1px solid {tint}; border-radius: 12px; margin-top: 12px; padding: 8px; }}
        QGroupBox::title {{ subcontrol-origin: margin; left: 12px; }}
    """)
