#!/usr/bin/env python3
"""Automated unit and contract tests for public-tools."""

from __future__ import annotations

import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
WALLPAPER_DIR = ROOT / "wallpaper-calendar"
SCRIPTS_DIR = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import check_binary_ratchet
import check_code_comments
import check_public_hygiene


def extract_script(html_path: Path) -> str:
    text = html_path.read_text(encoding="utf-8")
    match = re.search(r"<script>(.*)</script>", text, re.S)
    if not match:
        raise AssertionError(f"missing <script> block in {html_path}")
    return match.group(1)


class TestLaunchAgentPlists(unittest.TestCase):
    def test_plist_templates_expand_and_resolve(self) -> None:
        plists = sorted(WALLPAPER_DIR.glob("*.plist"))
        self.assertEqual(
            [p.name for p in plists],
            ["wallpaper-calendar-display-watch.plist", "wallpaper-calendar.plist"],
        )
        for path in plists:
            expanded = path.read_text(encoding="utf-8").replace("__DIR__", str(WALLPAPER_DIR))
            data = plistlib.loads(expanded.encode("utf-8"))
            self.assertTrue(data.get("Label"))
            self.assertTrue(data.get("RunAtLoad"))
            args = data.get("ProgramArguments")
            self.assertIsInstance(args, list)
            self.assertGreaterEqual(len(args), 2)
            for arg in args:
                if arg.startswith(str(WALLPAPER_DIR) + "/"):
                    self.assertTrue(Path(arg).is_file(), f"missing target {arg}")
            self.assertIn("out/live/", data.get("StandardOutPath", ""))
            self.assertIn("out/live/", data.get("StandardErrorPath", ""))

    def test_shell_scripts_executable_and_valid_syntax(self) -> None:
        for name in ("generate.sh", "install.sh", "refresh-system-wallpaper.sh"):
            script = WALLPAPER_DIR / name
            self.assertTrue(os.access(script, os.X_OK), f"{name} must be executable")
            result = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)


class TestWallpaperHtmlContracts(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node runtime required for JS evaluation")
    def test_wallpaper_rendering_invariants(self) -> None:
        script_src = extract_script(WALLPAPER_DIR / "wallpaper.html")
        harness = r"""
const vm = require("vm");
const fs = require("fs");
const code = fs.readFileSync(process.argv[1], "utf8");

function runScenario(search, prefersDark) {
  const listeners = { window: [], document: [], media: [] };
  const intervals = [];
  const timeouts = [];
  const cssVars = {};
  const makeEl = (tag) => ({
    tag,
    style: {},
    innerHTML: "",
    textContent: "",
    children: [],
    classList: {
      set: new Set(),
      add(c) { this.set.add(c); },
      toggle(c) { this.set.has(c) ? this.set.delete(c) : this.set.add(c); },
    },
    appendChild(child) { this.children.push(child); return child; },
    getBoundingClientRect() { return { width: 120 }; },
  });
  const elements = {
    ".field": makeEl("div"),
    ".streak": makeEl("div"),
    ".num": makeEl("div"),
    ".weekday": makeEl("div"),
    ".month": makeEl("div"),
    ".credit": makeEl("div"),
    ".year": makeEl("div"),
    ".cal": makeEl("table"),
  };
  const rules = Array.from({ length: 7 }, () => makeEl("i"));
  const body = makeEl("body");
  const doc = {
    body,
    documentElement: { style: { setProperty(k, v) { cssVars[k] = v; } } },
    querySelector(sel) { return elements[sel]; },
    querySelectorAll(sel) {
      if (sel === ".rules i") return rules;
      if (sel === ".num span") return elements[".num"].children;
      return [];
    },
    createElement(tag) { return makeEl(tag); },
    addEventListener(type, fn) { listeners.document.push(type); },
    fonts: { ready: Promise.resolve() },
  };
  const sandbox = {
    URLSearchParams,
    Date,
    Math,
    Set,
    Array,
    Object,
    String,
    parseInt,
    innerWidth: 1920,
    location: { search },
    document: doc,
    matchMedia(q) {
      return {
        matches: Boolean(prefersDark),
        addEventListener(type) { listeners.media.push(type); },
      };
    },
    addEventListener(type) { listeners.window.push(type); },
    setTimeout(fn, ms) { timeouts.push(ms); return 1; },
    setInterval(fn, ms) { intervals.push(ms); return 1; },
  };
  const context = vm.createContext(sandbox);
  vm.runInContext(code + "\nthis.__exports = { CONFIG, hexToOklch, relLuminance, monthGrid, isoWeek, render };", context);
  return { exports: context.__exports, elements, cssVars, listeners, intervals, timeouts, rules };
}

const jan = runScenario("?year=2026&month=1&day=5&style=gradient", false);
const janAgain = runScenario("?year=2026&month=1&day=5&style=gradient", false);
const febClamp2026 = runScenario("?year=2026&month=2&day=31&style=solid", false);
const febClamp2024 = runScenario("?year=2024&month=2&day=31&style=solid", false);
const boneWhite = runScenario("?year=2026&month=3&day=10&style=gradient", false);
const liveMode = runScenario("", false);

const out = {
  paletteCount: jan.exports.CONFIG.palette.length,
  paletteValid: jan.exports.CONFIG.palette.every(
    (p) => typeof p.name === "string" && /^#[0-9A-Fa-f]{6}$/.test(p.hex) && typeof p.moods === "string"
  ),
  deterministic:
    jan.elements[".month"].style.left === janAgain.elements[".month"].style.left &&
    jan.elements[".weekday"].style.left === janAgain.elements[".weekday"].style.left &&
    jan.elements[".credit"].style.left === janAgain.elements[".credit"].style.left,
  calAnchored: jan.elements[".cal"].style.left === "5.8%" && jan.elements[".cal"].style.bottom === "11%",
  janInkLight: jan.cssVars["--ink"].includes("250,247,240"),
  boneInkDark: boneWhite.cssVars["--ink"].includes("12,12,14"),
  feb2026Clamped: febClamp2026.elements[".cal"].innerHTML.includes("class='today'>28<"),
  feb2024Clamped: febClamp2024.elements[".cal"].innerHTML.includes("class='today'>29<"),
  solidNoStreak: febClamp2026.elements[".streak"].style.background === "none",
  gradientHasOklab: jan.elements[".field"].style.background.includes("in oklab"),
  isoWeekJan1: jan.exports.isoWeek(2026, 0, 1),
  feb2024GridDays: febClamp2024.exports.monthGrid(2024, 1).flat().filter((d) => d !== null).length,
  liveWindowListeners: liveMode.listeners.window.sort(),
  liveDocListeners: liveMode.listeners.document.sort(),
  liveMediaListeners: liveMode.listeners.media,
  liveIntervals: liveMode.intervals,
};
console.log(JSON.stringify(out));
"""
        with tempfile.TemporaryDirectory() as tmp:
            js_file = Path(tmp) / "wallpaper.js"
            js_file.write_text(script_src, encoding="utf-8")
            result = subprocess.run(
                ["node", "-e", harness, str(js_file)],
                capture_output=True,
                text=True,
                check=True,
            )
        data = json.loads(result.stdout)
        self.assertEqual(data["paletteCount"], 12)
        self.assertTrue(data["paletteValid"])
        self.assertTrue(data["deterministic"])
        self.assertTrue(data["calAnchored"])
        self.assertTrue(data["janInkLight"])
        self.assertTrue(data["boneInkDark"])
        self.assertTrue(data["feb2026Clamped"])
        self.assertTrue(data["feb2024Clamped"])
        self.assertTrue(data["solidNoStreak"])
        self.assertTrue(data["gradientHasOklab"])
        self.assertEqual(data["isoWeekJan1"], 1)
        self.assertEqual(data["feb2024GridDays"], 29)
        self.assertIn("focus", data["liveWindowListeners"])
        self.assertIn("pageshow", data["liveWindowListeners"])
        self.assertIn("visibilitychange", data["liveDocListeners"])
        self.assertIn("change", data["liveMediaListeners"])
        self.assertIn(60000, data["liveIntervals"])

    def test_preview_pages_wire_controls(self) -> None:
        for name in ("compare.html", "year.html"):
            body = (WALLPAPER_DIR / name).read_text(encoding="utf-8")
            self.assertIn('id="day"', body)
            self.assertIn('data-style="gradient"', body)
            self.assertIn('data-style="solid"', body)
            self.assertIn("wallpaper.html?", body)


class TestRefreshScriptContracts(unittest.TestCase):
    def test_refresh_script_preserves_macos_invariants(self) -> None:
        refresh = (WALLPAPER_DIR / "refresh-system-wallpaper.sh").read_text(encoding="utf-8")
        self.assertIn("WallpaperAgent", refresh)
        self.assertIn(".tmp.png", refresh)
        self.assertIn("alarm shift", refresh)
        self.assertIn("--apply", refresh)
        self.assertIn("staged-", refresh)
        generate = (WALLPAPER_DIR / "generate.sh").read_text(encoding="utf-8")
        self.assertIn("alarm shift", generate)

    def test_apply_mode_uses_existing_image_and_flushes_wallpaper_agent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            work = tmp_path / "wc"
            work.mkdir()
            script = work / "refresh-system-wallpaper.sh"
            shutil.copy2(WALLPAPER_DIR / "refresh-system-wallpaper.sh", script)
            log_file = tmp_path / "calls.log"
            fake_bin = tmp_path / "bin"
            fake_bin.mkdir()
            for tool in ("osascript", "killall"):
                stub = fake_bin / tool
                stub.write_text(f"#!/bin/bash\necho '{tool}:' \"$@\" >> '{log_file}'\n", encoding="utf-8")
                stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
            env = dict(os.environ, PATH=f"{fake_bin}:/usr/bin:/bin:/usr/sbin:/sbin")
            missing = subprocess.run([str(script), "--apply"], env=env, capture_output=True, text=True)
            self.assertNotEqual(missing.returncode, 0)
            live_dir = work / "out" / "live"
            live_dir.mkdir(parents=True, exist_ok=True)
            (live_dir / "system-wallpaper.png").write_bytes(b"PNGDATA")
            ok = subprocess.run([str(script), "--apply"], env=env, capture_output=True, text=True)
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
            logged = log_file.read_text(encoding="utf-8")
            self.assertIn("osascript:", logged)
            self.assertIn("system-wallpaper.png", logged)
            self.assertIn("killall: WallpaperAgent", logged)

    def test_failed_live_render_exits_nonzero_and_preserves_existing_wallpaper(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            work = tmp_path / "wc"
            work.mkdir()
            script = work / "refresh-system-wallpaper.sh"
            shutil.copy2(WALLPAPER_DIR / "refresh-system-wallpaper.sh", script)
            fake_bin = tmp_path / "bin"
            fake_bin.mkdir()
            for tool in ("osascript", "killall"):
                stub = fake_bin / tool
                stub.write_text("#!/bin/bash\nexit 0\n", encoding="utf-8")
                stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
            fake_date = fake_bin / "date"
            fake_date.write_text(
                "#!/bin/bash\n"
                "case \"$*\" in\n"
                "  *+%Y-%m-%d*) echo 2026-06-01 ;;\n"
                "  *+%Y*) echo 2026 ;;\n"
                "  *+%m*) echo 06 ;;\n"
                "  *+%d*) echo 02 ;;\n"
                "  *) echo '2026-06-01 00:04:00' ;;\n"
                "esac\n",
                encoding="utf-8",
            )
            fake_date.chmod(fake_date.stat().st_mode | stat.S_IXUSR)
            fake_perl = fake_bin / "perl"
            fake_perl.write_text(
                "#!/bin/bash\n"
                "out=\"\"\n"
                "for arg in \"$@\"; do\n"
                "  case \"$arg\" in --screenshot=*) out=\"${arg#--screenshot=}\" ;; esac\n"
                "done\n"
                "if [[ \"${MOCK_RENDER:-empty}\" == \"zero\" && -n \"$out\" ]]; then : > \"$out\"; fi\n"
                "exit 0\n",
                encoding="utf-8",
            )
            fake_perl.chmod(fake_perl.stat().st_mode | stat.S_IXUSR)

            live_dir = work / "out" / "live"
            live_dir.mkdir(parents=True)
            out_png = live_dir / "system-wallpaper.png"
            out_png.write_bytes(b"PREVIOUS-GOOD-PNG")
            stale_tmp = live_dir / "system-wallpaper.png.tmp.png"
            stale_tmp.write_bytes(b"STALE-TMP-BYTES")

            env = dict(os.environ, PATH=f"{fake_bin}:/usr/bin:/bin:/usr/sbin:/sbin", MOCK_RENDER="zero")
            result = subprocess.run([str(script)], env=env, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(out_png.read_bytes(), b"PREVIOUS-GOOD-PNG")
            self.assertFalse(stale_tmp.exists())
            self.assertFalse((live_dir / "staged-2026-06-01.png").exists())


class TestHygieneCheckers(unittest.TestCase):
    def test_public_hygiene_detects_leaks_and_allows_placeholders(self) -> None:
        bad_samples = [
            "/" + "Users/" + "alice/Documents/secret.txt",
            "~/Obs" + "idian/Core/note.md",
            "ssh root@" + "100." + "110.23.1",
            "host." + "ts.net",
            "contact alice" + "@" + "company.io",
            "token=" + "ghp_" + "A" * 24,
        ]
        for sample in bad_samples:
            self.assertTrue(check_public_hygiene.scan_text("sample.txt", sample), f"missed: {sample}")
        good_samples = [
            "file:///Users/<you>/Projects/public-tools/wallpaper-calendar/wallpaper.html",
            "author@example.com",
            "final class DisplayWatcher: @unchecked Sendable",
        ]
        for sample in good_samples:
            self.assertEqual(check_public_hygiene.scan_text("ok.txt", sample), [], f"false positive: {sample}")

    def test_adr_checker_validates_index_and_naming(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            adr_dir = repo / "docs" / "adr"
            adr_dir.mkdir(parents=True)
            (adr_dir / "README.md").write_text("| 0001 | [One](0001-first-choice.md) |\n", encoding="utf-8")
            (adr_dir / "0001-first-choice.md").write_text(
                "# ADR 0001\n- Status: Accepted\n- Date: 2026-01-01\n## Context\nx\n## Decisions\ny\n",
                encoding="utf-8",
            )
            self.assertEqual(check_public_hygiene.check_adrs(repo), [])
            (adr_dir / "bad_name.md").write_text("oops\n", encoding="utf-8")
            self.assertTrue(check_public_hygiene.check_adrs(repo))

    def test_binary_ratchet_classify(self) -> None:
        self.assertIn("banned-ext:.pdf", check_binary_ratchet.classify_path("doc.pdf", 100))
        self.assertIn("stray-font", check_binary_ratchet.classify_path("font.ttf", 100))
        self.assertIn("banned-archive-or-legacy-dir", check_binary_ratchet.classify_path("_archive/a.txt", 10))
        self.assertEqual(check_binary_ratchet.classify_path("wallpaper-calendar/wallpaper.html", 15000), [])

    def test_comment_scanner_rejects_inline_comment(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "sample.py"
            f.write_text("#!/usr/bin/env python3\nx = 1\n# redundant note\n", encoding="utf-8")
            counts = check_code_comments.scan_ratchet_counts(Path(tmp), ["sample.py"])
            self.assertEqual(counts.get("sample.py"), 1)


if __name__ == "__main__":
    unittest.main()
