import hashlib
import re
from urllib.parse import urlsplit

TEXT_LIMIT = 256 * 1024
IMAGE_LIMIT = 10 * 1024 * 1024
PIXELS = 16_000_000
TYPES = ("text", "link", "image", "code")
DEFAULTS = dict(consent=False, paused=False, until=0, private=False, secrets=True,
                mask=True, exclusions="", managers=True, types=list(TYPES),
                count=500, days=30, mib=100, theme="Berry Milk", motion=True,
                tray=True, notices=True, hotkey="Ctrl+Alt+V")
MANAGERS = {"1password.exe", "bitwarden.exe", "keepass.exe", "keepassxc.exe",
            "dashlane.exe", "enpass.exe", "keeperpasswordmanager.exe"}
SECRET = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|"
    r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[\w]{20,}|"
    r"xox[baprs]-[\w-]{10,}|AKIA[A-Z0-9]{16}|sk-[\w-]{20,})\b|"
    r"\b(?:password|api[_ -]?key|access[_ -]?token|secret)\s*[:=]\s*\S{6,}",
    re.IGNORECASE,
)


def sensitive(text):
    if SECRET.search(text) or re.fullmatch(r"\s*[0-9]{4,8}\s*", text):
        return True
    for match in re.finditer(r"(?<!\d)(?:[0-9][ -]?){13,19}(?!\d)", text):
        digits = [int(c) for c in match[0] if c.isascii() and c.isdigit()]
        if len(set(digits)) > 1 and sum(
            n if i % 2 == 0 else n * 2 - (9 if n > 4 else 0)
            for i, n in enumerate(reversed(digits))
        ) % 10 == 0:
            return True
    return False


def valid_link(text):
    try:
        if re.search(r"[\s\\\x00-\x1f\x7f]", text):
            return False
        url = urlsplit(text)
        return url.scheme in {"https", "http"} and bool(url.hostname) and not url.username and not url.password
    except ValueError:
        return False


def file_path_text(text):
    paths = text.strip().splitlines()
    return bool(paths) and all(re.match(r'^(?:[a-z]:[\\/]|\\\\[^\\]+\\|file://)', p.strip().strip('"'), re.I) for p in paths)


def classify(text):
    candidate = text.strip()
    if valid_link(candidate):
        return "link"
    if re.search(r"^(?:def |class |import |from \w+ import |SELECT |function |git |#!)", candidate, re.M):
        return "code"
    return "text"


def digest(kind, payload):
    if isinstance(payload, str):
        payload = payload.encode("utf-8")
    return hashlib.sha256(kind.encode("ascii") + b"\0" + payload).hexdigest()


def preview(row, mask=True):
    text = row.get("text")
    if mask and (row['masked'] if 'masked' in row else bool(text and sensitive(text))):
        return "Sensitive-looking text"
    return row.get("title") or ("Clipboard image" if text is None else " ".join(text[:300].split()) or "Whitespace")
