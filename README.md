# ClipBerry

**Copy it. Keep it. Find it again.**

ClipBerry is a portable, offline clipboard manager for Windows 10 and 11 (x64). Search recent copies with **Ctrl+Alt+V**, or save frequently used text as reusable snippets.

## Get started

1. Download **ClipBerry-v1.0.0-Windows.zip** from [GitHub Releases](../../releases).
2. Extract the entire ZIP and open **ClipBerry.exe**. Keep the runtime folder beside the executable. The executable is unsigned, so Windows SmartScreen may show a warning. The [release notes](RELEASE_NOTES.md) include the archive checksum.
3. Select **Enable capture** and confirm. ClipBerry starts with capture off and skips the clipboard content already present.
4. Copy something, press **Ctrl+Alt+V**, and choose a result. Press Enter to put it back on the clipboard, then paste in the target app.

## What you can do

- **Find past copies.** Search text, links, code and images. Filter by type or date, and group clips with tags and collections. Repeated copies update the existing history item.
- **Keep useful clips.** Pin items or save editable snippets. Pins and snippets survive routine cleanup. Use **Details** to edit a clip’s title, language, tags or collection.
- **Control capture.** Pause for 5, 15 or 60 minutes, pause indefinitely, or use private mode. Configure capture types, app exclusions and storage limits in Settings.
- **Take your library with you.** Export individual clips as UTF-8 text or PNG. Export, merge or replace a library with a versioned JSON backup. Replace requires a pre-replace backup. Backup files are limited to 192 MiB.
- **Make it yours.** Choose a theme, turn off animations, change the global shortcut, or opt in to starting with Windows. The tray menu provides access to the picker, library, privacy controls and Exit.

## Shortcuts

| Shortcut | Action |
| --- | --- |
| **Ctrl+Alt+V** | Open the picker. Configurable in Settings. |
| **↑ / ↓** | Navigate picker results. |
| **Enter** | Copy the selected picker result and close the picker. |
| **Esc** | Dismiss the picker or cancel a dialog. |
| **Ctrl+F** | Focus search in the picker or library. |
| **Ctrl+P** | Pin or unpin the selected picker result. |
| **Ctrl+N** | Create a snippet from the library. |

## Privacy

ClipBerry stores history in %LOCALAPPDATA%\ClipBerry. The database and exported files are unencrypted. Keep sensitive information in a dedicated password manager.

Private mode and pauses stop new capture and discard pending captures. Saved clips remain available for manual use. Secret filtering can both miss secrets and skip ordinary text. App exclusions use the foreground executable as a best-effort guess. Windows and other apps manage their own clipboard records independently.

Text capture supports up to 256 KiB per clip. Images support up to 16 megapixels and 10 MiB encoded. Capture is limited to plain text and bitmaps. Very rapid copies may be coalesced by Windows or skipped during clipboard contention.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Shortcut unavailable | Choose a different shortcut in Settings or open the picker from the tray. Windows reserves Win+V. |
| History stays empty | Check capture status, enabled formats, exclusion settings and storage budget. Copy a new item after resuming. |
| Image skipped | Try a smaller bitmap. |
| Storage full | Increase the budget or remove protected clips. Export anything you want to keep first. |
| Backup rejected | Use a ClipBerry version 1 JSON backup. If the database itself cannot open, exit and copy the local data folder before attempting recovery. |
| Tray icon missing | Check the taskbar overflow and the tray setting. Closing the library exits ClipBerry when tray mode is unavailable. |

To uninstall, turn off **Start with Windows** if enabled, exit ClipBerry and delete the extracted folder. To remove saved records, also delete %LOCALAPPDATA%\ClipBerry and any exports you created.

## Develop and build

Use Windows PowerShell and 64-bit CPython 3.12.

~~~powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe src\clipberry_entry.py
.\.venv\Scripts\python.exe -m pytest
.\scripts\build.ps1 -Python .\.venv\Scripts\python.exe
~~~

Windows clipboard tests replace the current system clipboard with synthetic fixtures. Run them in a test session. See the [QA report](QA_REPORT.md) for verified behavior and coverage limits, and the [contributor guide](AGENTS.md) for build and release checks.
