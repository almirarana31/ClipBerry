import sys
from pathlib import PurePosixPath
from zipfile import ZipFile

with ZipFile(sys.argv[1]) as archive:
    paths = {item.filename.replace("\\", "/") for item in archive.infolist()}
    expected = {"ClipBerry.exe", "QUICK_START.txt", "_internal/python312.dll",
                "_internal/Qt6Core.dll", "Licenses/CPython.txt"}
    if not expected <= paths or archive.testzip() is not None:
        raise SystemExit("Missing runtime files or invalid ZIP checksums.")
    for path in paths:
        name = PurePosixPath(path)
        if (name.is_absolute() or ".." in name.parts or
                name.suffix.lower() in {".sqlite", ".sqlite3", ".db", ".zip", ".log", ".py", ".pyc", ".spec"}
                and path != "_internal/base_library.zip"):
            raise SystemExit(f"Unexpected archive member: {path}")
    print(f"Verified {len(paths)} archive entries and ZIP checksums.")
