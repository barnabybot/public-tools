# public-tools

Public repository of standalone macOS utilities.

## Rules

- Obtain explicit approval before pushing `main` or cutting a public release.
- Never install LaunchAgents or change the live desktop wallpaper during checks.
- Enable local hooks with `git config core.hooksPath .githooks` and run `bash .githooks/pre-push` to verify changes.
- See `docs/adr/` for external macOS, Chrome, and Plash constraints.
