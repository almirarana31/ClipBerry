# ClipBerry 1.0.0 QA report

Test dates 1–2 December 2026. Windows 11 x64 build 26200, CPython 3.12.10, PySide6 6.8.3 and PyInstaller 6.13.0. All clips and import files used for testing were synthetic.

## Release verification

Validated the PyInstaller onedir ZIP inventory and CRCs. The ZIP has the executable, bundled runtime, quick start and license texts. The only embedded ZIP is PyInstaller's required Python standard library. The release directory contains one final archive.

**SHA-256** 6AB6696401BB3240E0927FA9D347F03F0A75960825139DEC80BAC103CBC0B22D

## Automated regression

39 tests passed in 4.18 seconds on Windows 11.

| Area | Result | Evidence |
| --- | --- | --- |
| Text and search | PASS | Unicode, newlines, whitespace, duplicate counts, URL/code classification, literal wildcard search, tags and collections. |
| Storage | PASS | Pin/snippet retention, item and age limits, protected bytes over budget, reopen and settings persistence, version guard, simulated SQLite disk-full rollback. |
| Privacy | PASS | Explicit consent, pre-consent clipboard skipped, secret patterns, foreground policy, Windows history marker, timed pause, no queued capture after re-enable, and rollback during an in-flight transaction. |
| Images | PASS | PNG round trip, invalid PNG rejection, bitmaps over the pixel or encoded size limit rejected, image thumbnail rendering, Windows bitmap copy and no own-write recapture. |
| Backup | PASS | Versioned round trip, merge deduplication, replace backup, malformed JSON, incorrect image payload and rollback after a synthetic database error. |
| Native clipboard | PASS | Windows Qt text and image writes, simulated transient lock and retry, file-drop exclusion, capture queue ordering, duplicate reuse and no write loop. |
| Snippet library | PASS | Pin, edit through the actual snippet dialog, replace under the same ID, and confirm deletion. |
| Keyboard and tray | PASS | Native hotkey registration/conflict and recovery, picker focus and Enter, Windows shell tray close and reopen. |
| Appearance and position | PASS | Theme application and native visual inspection of library, picker and settings. Geometry checks include negative virtual-screen coordinates and a smaller work area. |

## Packaged executable

Smoke tests launched ClipBerry.exe from a fresh extraction with an isolated, empty LocalAppData directory and cleared Python and Qt plugin overrides. Windows UI Automation drove consent and settings. A separate process wrote synthetic clipboard data.

| Scenario | Qt scale 1.0 | Qt scale 1.5 |
| --- | --- | --- |
| Fresh-profile consent, external Unicode capture and deduplication | PASS | PASS |
| Real Ctrl+Alt+V, Enter copy, work-area placement and no recapture | PASS | PASS |
| Second launch hands off to the running process | PASS | PASS |
| Rapid external clipboard changes and a 1600×900 external bitmap | PASS | PASS |
| Private-mode exclusion and closing the window to the tray | PASS | PASS |
| History and private-mode persistence across restart | PASS | PASS |

## Bugs found and fixed

- Clipboard tests initially queried SQLite before Qt delivered Windows clipboard notifications. The tests now synchronize with the actual notification or worker result. The retry path also preserves pending work when a duplicate sequence notification arrives.
- The initial archive verifier expected Qt6Core.dll under the Qt plugin folder. It now checks the actual onedir runtime layout, verifies each archive member and stages the archive before replacing the release file.
- A capture already in progress could have dirty pages written before its commit check. The worker disables capture cache spill and checks the capture generation at commit. Both queued and in-flight privacy transitions have regression tests.
- The delete and export dialogs originally read the current list selection again after a modal dialog returned. They now retain the original clip ID if an asynchronous list refresh changes the selection while the dialog is open.
- Preview masking initially looked only at truncated list text. The stored clip is now evaluated in full before the list renders.
- Qt detail previews and image copy preparation now decode off the GUI thread. The capture queue enforces both byte and item limits.

## Remaining coverage and limitations

- **BLOCKED** Physical multi-monitor and mixed per-monitor DPI checks. The test host exposed one display. Offset work-area geometry was tested in automation.
- **NOT TESTED** Separate Windows 10 machine, a newly provisioned Windows user account, OS sleep/resume, password-manager-specific behavior, startup on an actual sign-in, and manual runs in Notepad, browser and VS Code. Cross-process Windows clipboard tests used a native WinForms writer.
- Capture can miss intermediate clipboard values while Windows coalesces updates or another process holds the clipboard. Foreground exclusions and secret filtering are best effort. The database and exports are unencrypted.
- Deletion requires confirmation and takes effect immediately. Backup imports and exports are capped at 192 MiB.
