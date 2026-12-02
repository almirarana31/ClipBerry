# ClipBerry v1.0.0

The first ClipBerry release brings offline clipboard history and reusable snippets to Windows x64.

- Search captured text, links, code and images from the library or the **Ctrl+Alt+V** picker.
- Organize clips with pins, tags and collections. Capture history deduplicates repeated copies.
- Control capture with explicit consent, private mode, timed pauses and best-effort exclusions.
- Customize themes and retention, manage local backups and opt in to Windows startup.

## Install

Download **ClipBerry-v1.0.0-Windows.zip** from the release assets, extract the complete archive, then open **ClipBerry.exe**. Capture starts off. Windows may show a SmartScreen warning for the unsigned executable.

**SHA-256**  
6AB6696401BB3240E0927FA9D347F03F0A75960825139DEC80BAC103CBC0B22D

## Verification

39 regression tests passed on Windows 11. The extracted executable passed smoke tests at Qt scale factors 1.0 and 1.5. Windows 10 and physical multi-monitor behavior remain unverified. See the [QA report](QA_REPORT.md) for details.
