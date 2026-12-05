---
name: verify-public-tools
description: >
  Verify barnabybot/public-tools with a single wallpaper screenshot, interactive
  preview checks, a sandboxed installer preflight, and read-only hygiene checks.
  Use after local changes.
---

# verify-public-tools

Run from the repository root via `python3 scripts/verify.py`:

```bash
python3 scripts/verify.py doctor
python3 scripts/verify.py repo-hygiene
python3 scripts/verify.py install-scripts
python3 scripts/verify.py wallpaper-previews
python3 scripts/verify.py wallpaper-calendar 2026 1 gradient 1280 720
```

- Set `SHOT_OUT` to write receipts outside the worktree; never commit `scratchpad/`.
- Set `CHROME` to override Chrome for browser drives; report missing prerequisites rather than installing them.
- Never install LaunchAgents, alter the desktop wallpaper, file issues, or rewrite baselines during verification.
- Preflight checks do not prove native Plash rendering, overnight rollover, wake recovery, or macOS desktop application; record those limits in your report.
