# ScreenTake release history

## 1.4.2 — 28 December 2026

- Keeps the first frame’s even dimensions throughout each clip. Window resizing preserves the picture proportions with black bars when needed.
- Adds a regression test that decodes both tracks through the end of the recording after shrinking and enlarging a window.

## 1.4.1 — 28 December 2026

- Adds the ScreenTake icon to the desktop launcher and About window.
- Includes AppStream metadata, MIT licence information, project links and release notes.
- Reports the installed size in the Ubuntu package. The recording engine and desktop permission identifier remain unchanged.

## 1.4.0 — 28 December 2026

- Writes MP4 fragments throughout recording and attempts to save before disk space runs out.
- Trims one row or column when needed for odd-sized windows.
- Saves and exits on a single close request. A failed save leaves the error visible.

## 1.3 series — 28 December 2026

- Added GPU encoding, quality presets, keyboard shortcuts, remembered settings and diagnostic reports.
- Added a transparent workaround for frozen fullscreen recordings on compatible desktops.
- Added save progress, timeouts and reuse of available recording numbers.
