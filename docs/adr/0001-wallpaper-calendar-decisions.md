# ADR 0001: wallpaper calendar external constraints

- Status: Accepted
- Date: 2026-11-21

## Context

External quirks in headless Chrome, macOS desktop wallpaper caching, and Plash sleep behaviour cannot be inferred from the scripts alone.

## Decisions

1. **Chrome timeout and atomic writes (`generate.sh`, `refresh-system-wallpaper.sh`).** Chrome's updater can keep the headless process alive after writing the PNG. Run Chrome under a `perl` alarm timeout, ignore the timeout exit status, verify the output PNG is non-empty, and write live renders to a `.tmp.png` file before replacing `system-wallpaper.png`.
2. **Pre-rendered midnight swap and `--apply` (`refresh-system-wallpaper.sh`).** Headless Chrome takes 30 to 40 seconds on wake. Pre-render tomorrow's PNG into `out/live/staged-<date>.png` for instant swap, skip a duplicate wallpaper flush when live bytes match, and support `--apply` without invoking Chrome on display events.
3. **WallpaperAgent cache flush (`refresh-system-wallpaper.sh`).** Modern macOS ignores scripted desktop picture updates on some displays when the image path stays the same. Restart `WallpaperAgent` after `osascript`.
4. **Plash sleep recovery (`wallpaper.html`).** System sleep strands JavaScript timers. Keep `visibilitychange`, `focus`, `pageshow`, and a 60-second heartbeat in live mode alongside the midnight timeout.
