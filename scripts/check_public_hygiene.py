#!/usr/bin/env python3
"""Verify public repository privacy, secret hygiene, and ADR index integrity."""

from __future__ import annotations

import argparse
import pathlib
import re
import subprocess
import sys

ALLOWED_USERS = {"you", "user", "username", "example", "runner", "ubuntu", "actions"}
ALLOWED_EMAIL_DOMAINS = {
    "example.com",
    "example.org",
    "example.net",
    "users.noreply.github.com",
}
USER_PATH_RE = re.compile(r"(?<![A-Za-z0-9_])/(?:Users|home)/([A-Za-z0-9._-]+)")
PRIVATE_PATH_RE = re.compile(
    r"(?:~/(?:"
    + "Obs" + "idian|"
    + "Re" + "pos/home|"
    + "Scr" + "atch|"
    + "Back" + "ups"
    + r")\b|/Library/"
    + "CloudStorage/)"
)
PRIVATE_HOST_RE = re.compile(
    r"(?:\b100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3}\b|\b[A-Za-z0-9-]+\.ts\.net\b|\bhermes"
    + r"-hostinger\b)"
)
EMAIL_RE = re.compile(r"\b([A-Za-z0-9._%+-]+)@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")
SECRET_RE = re.compile(
    r"(?:"
    + "ghp" + r"_[A-Za-z0-9]{20,}|"
    + "github_pat" + r"_[A-Za-z0-9_]{20,}|"
    + "sk" + r"-[A-Za-z0-9_-]{20,}|"
    + "AKIA" + r"[0-9A-Z]{16}|"
    + "-----BEGIN " + r"[A-Z0-9 ]*PRIVATE KEY-----)"
)
ADR_NAME_RE = re.compile(r"^\d{4}-[a-z0-9-]+\.md$")
ADR_LINK_RE = re.compile(r"\((\d{4}-[a-z0-9-]+\.md)\)")


def git_files(repo: pathlib.Path, staged: bool) -> list[str]:
    args = (
        ["git", "-C", str(repo), "diff", "--cached", "--relative", "--name-only", "--diff-filter=ACMR", "-z"]
        if staged
        else ["git", "-C", str(repo), "ls-files", "-z"]
    )
    result = subprocess.run(args, capture_output=True, check=True)
    return [f for f in result.stdout.decode("utf-8", errors="replace").split("\0") if f]


def scan_text(label: str, text: str) -> list[str]:
    errors: list[str] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        for match in USER_PATH_RE.finditer(line):
            user = match.group(1)
            if user.lower() not in ALLOWED_USERS:
                errors.append(f"{label}:{lineno}: personal home path '/.../{user}'")
        if PRIVATE_PATH_RE.search(line):
            errors.append(f"{label}:{lineno}: private workspace path")
        if PRIVATE_HOST_RE.search(line):
            errors.append(f"{label}:{lineno}: private hostname or tailnet IP")
        for match in EMAIL_RE.finditer(line):
            domain = match.group(2).lower()
            if domain not in ALLOWED_EMAIL_DOMAINS:
                errors.append(f"{label}:{lineno}: email address ({domain})")
        if SECRET_RE.search(line):
            errors.append(f"{label}:{lineno}: possible secret or credential")
    return errors


def scan_files(repo: pathlib.Path, rel_paths: list[str]) -> list[str]:
    errors: list[str] = []
    for rel in sorted(rel_paths):
        full = repo / rel
        if full.is_symlink() or not full.is_file():
            continue
        raw = full.read_bytes()
        if b"\x00" in raw:
            continue
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            continue
        errors.extend(scan_text(rel, text))
    return errors


def check_adrs(repo: pathlib.Path) -> list[str]:
    adr_dir = repo / "docs" / "adr"
    if not adr_dir.exists():
        return []
    errors: list[str] = []
    readme = adr_dir / "README.md"
    if not readme.is_file():
        return ["docs/adr/README.md: missing ADR index"]
    readme_text = readme.read_text(encoding="utf-8")
    indexed = set(ADR_LINK_RE.findall(readme_text))
    actual: set[str] = set()
    for path in sorted(adr_dir.iterdir()):
        if path.name == "README.md" or path.is_dir():
            continue
        if not ADR_NAME_RE.match(path.name):
            errors.append(f"docs/adr/{path.name}: filename must match NNNN-short-kebab-slug.md")
            continue
        actual.add(path.name)
        body = path.read_text(encoding="utf-8")
        for marker in ("- Status:", "- Date:", "## Context", "## Decisions"):
            if marker not in body:
                errors.append(f"docs/adr/{path.name}: missing required marker '{marker}'")
        if path.name not in indexed:
            errors.append(f"docs/adr/{path.name}: not listed in docs/adr/README.md")
    for missing in sorted(indexed - actual):
        errors.append(f"docs/adr/README.md: broken index entry '{missing}'")
    return errors


def scan_commit_message(path: pathlib.Path) -> list[str]:
    lines = [
        line
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines()
        if not line.lstrip().startswith("#")
    ]
    return scan_text(str(path.name), "\n".join(lines))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=str(pathlib.Path(__file__).resolve().parents[1]))
    parser.add_argument("--staged", action="store_true")
    parser.add_argument("--commit-msg", default=None)
    args = parser.parse_args(argv)

    if args.commit_msg:
        errors = scan_commit_message(pathlib.Path(args.commit_msg))
        if errors:
            for err in errors:
                print(err, file=sys.stderr)
            return 1
        print("public_hygiene: commit message ok")
        return 0

    repo = pathlib.Path(args.repo).resolve()
    rel_paths = git_files(repo, staged=args.staged)
    errors = scan_files(repo, rel_paths)
    if not args.staged or any(p.startswith("docs/adr/") for p in rel_paths):
        errors.extend(check_adrs(repo))

    if errors:
        for err in errors:
            print(err, file=sys.stderr)
        return 1
    print(f"public_hygiene: ok ({len(rel_paths)} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
