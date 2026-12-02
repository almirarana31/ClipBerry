# ClipBerry contributor guide

## Architecture

- Target Windows 10 and 11 x64, CPython 3.12, PySide6 Essentials and SQLite. Keep the application offline and portable.
- app.py coordinates the Qt event loop, settings, tray and local single-instance handoff. ui.py and settings.py own widgets and user interactions. style.py contains palette tokens and the original mascot.
- clipboard.py reads supported formats on the GUI thread. platform.py wraps Win32 clipboard sequence, exclusion markers, executable lookup, global shortcuts and startup registration.
- worker.py owns the SQLite connection and runs captures, PNG encoding, queries and import/export jobs. Its capture queue is bounded by both item count and estimated bytes.
- storage.py owns schema and transactions, duplicate identity, indexed search with a parameterized literal fallback, and retention. backup.py validates serialized data before importing it.
- privacy.py owns the capture generation. A policy transition invalidates older work. The worker checks the generation under the same lock immediately before committing a capture.

## Coding conventions

Use clear names and small modules. Keep SQLite write transactions on the worker and use parameters for input. Store timestamps in UTC and render them in local time. Update the schema version for migrations, preserve older data and verify migration behavior. Catch expected errors at the application boundary and show messages without raw exceptions, raw database rows or file payloads. Preserve exact captured text, including case and whitespace.

Pin build dependencies in requirements.txt. Use repository-local build directories and keep packaging reproducible with scripts/build.ps1. The release directory should contain one versioned ZIP.

## Design

Use the ClipBerry visual guide as the reference. Berry Milk uses berry #7253A6, lilac #E8DDF8, cream #FAF7FF, mint #C8E6D3 and ink #30243F. Use the mascot sparingly. Use rounded cards, readable semantic colors, visible keyboard focus and accessible names. Keep the picker compact, put focus in search and clamp it to the cursor monitor's available geometry. Honor the animation setting. Keep empty, paused, private, storage and error states legible.

## Privacy

Default to capture off. Never read clipboard content before consent and a subsequent clipboard change. Apply Windows markers, user exclusions and sensitive-content policy before storage. Invalidate queued capture on pause, private mode, disabling monitoring and shutdown. Treat foreground executable detection as approximate. Write a local unencrypted database under LocalAppData. Never put clipboard content in logs, crash reports, status messages or notifications. Validate untrusted imports and preserve existing data on error. Warn before exporting a backup, and require explicit confirmation for destructive actions and Windows startup changes.

## Tests and release

Use synthetic fixtures exclusively. Run pytest on Windows to cover the core storage/privacy tests plus native clipboard, shortcut and tray behavior. Use a test session because the tests overwrite the system clipboard. Validate packaged behavior by running scripts/package_smoke.ps1 against an extracted release on an interactive Windows desktop. Record exact outcomes in QA_REPORT.md and distinguish native, simulated and unavailable scenarios. Verify the ZIP inventory, CRCs and SHA-256. Keep development files, test data, clipboard history and local databases out of the archive.

### GitHub release checklist

1. Review the tracked files before pushing. Keep local build output and the release ZIP out of Git history.
2. Verify the release archive with `python scripts/verify_archive.py release/ClipBerry-v1.0.0-Windows.zip`. Compare `Get-FileHash -Algorithm SHA256 release/ClipBerry-v1.0.0-Windows.zip` with the release notes and QA report.
3. Tag the release commit `v1.0.0`. Create a GitHub release with `RELEASE_NOTES.md` as its body and attach `release/ClipBerry-v1.0.0-Windows.zip` as the single uploaded asset.
4. Check the download and README link from the published release. Confirm the asset retains its filename and checksum.
