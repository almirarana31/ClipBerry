import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from clipberry.style import berry

app = QApplication([])
sizes = (16, 24, 32, 48, 64, 128, 256)
offset = 6 + len(sizes) * 16
header = bytearray(struct.pack("<HHH", 0, 1, len(sizes)))
images = bytearray()
for size in sizes:
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not berry(size).save(buffer, "PNG"):
        raise SystemExit("Could not generate mascot icon.")
    png = bytes(buffer.data())
    header += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(png), offset)
    offset += len(png)
    images += png
Path(sys.argv[1]).write_bytes(header + images)
