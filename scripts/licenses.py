import importlib.metadata as metadata
import shutil
import sys
from pathlib import Path

destination = Path(sys.argv[1])
for source in (Path(sys.base_prefix) / "LICENSE.txt", Path(sys.base_prefix) / "LICENSE"):
    if source.is_file():
        shutil.copyfile(source, destination / "CPython.txt")
        break
else:
    raise SystemExit("CPython license was not found.")

for name in ("PySide6-Essentials", "shiboken6", "PyInstaller"):
    dist = metadata.distribution(name)
    target = destination / name
    target.mkdir(exist_ok=True)
    copied = False
    for member in dist.files or ():
        basename = member.name.lower()
        if basename.startswith(("license", "copying", "notice")) and member.locate().is_file():
            shutil.copyfile(member.locate(), target / member.name)
            copied = True
    if not copied:
        raise SystemExit(f"No license file found for {name}.")
