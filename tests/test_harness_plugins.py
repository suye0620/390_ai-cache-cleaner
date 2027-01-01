"""Manifest contracts, isolated installer round trips and release ZIP smoke tests."""
import io
import json
import os
import shlex
import struct
import subprocess
import sys
import unittest
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree

from fixtures_cleaner import FakeHome, PROJECT
from aicleaner import harness, paths
from aicleaner.harness import install_harnesses, uninstall_harnesses

VERSION = "2.1.0"
REPO = "https://github.com/yoyo-wu98/390_ai-cache-cleaner"
HOMEPAGE = "https://yoyo-wu98.github.io/tools/prune.html"
MANIFESTS = ("plugin.json", "mcp_config.json", ".mcp.json", ".claude-plugin/plugin.json",
             ".claude-plugin/marketplace.json", ".codex-plugin/plugin.json", ".cursor-plugin/plugin.json",
             ".agents/plugins/marketplace.json", ".codex-plugin/mcp.json",
             "commands/prune.md", "rules/prune.mdc", "rules/AGENTS.md", "assets/logo.svg")


def read(path):
    return json.loads(path.read_bytes())


def put(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data.encode() if isinstance(data, str) else json.dumps(data).encode())


def cli(*args, cwd=PROJECT, check=True):
    return subprocess.run([sys.executable, "-B", PROJECT / "app.py", *args], cwd=cwd,
                          capture_output=True, check=check, timeout=30)


class TestNativePlugins(FakeHome):
    def test_metadata_and_marketplace(self):
        ant, claude, codex, cursor = [
            read(PROJECT / parent / "plugin.json")
            for parent in ("", ".claude-plugin", ".codex-plugin", ".cursor-plugin")]
        for plugin in (ant, claude, codex, cursor):
            self.assertEqual(plugin["name"], "prune")
            self.assertEqual(plugin["version"], VERSION)
            self.assertEqual(plugin["homepage"], HOMEPAGE)
            self.assertEqual(plugin["repository"], REPO)
            self.assertEqual(plugin["author"], {"name": "yoyo-wu98", "url": "https://github.com/yoyo-wu98"})
            self.assertIn("28", plugin["description"])
        self.assertEqual(set(ant), {"name", "displayName", "version", "description", "logo",
                                    "suggestedPrompts", "author", "homepage", "repository"})
        self.assertEqual(ant["displayName"], "Prune")
        self.assertEqual(ant["logo"], "assets/logo.svg")
        self.assertEqual(len(ant["suggestedPrompts"]), 3)
        svg = ElementTree.parse(PROJECT / ant["logo"]).getroot()
        self.assertEqual(svg.attrib["viewBox"], "0 0 128 128")
        self.assertEqual(claude["displayName"], "Prune")
        self.assertEqual(claude["license"], "MIT")
        self.assertTrue(claude["keywords"])
        self.assertEqual(claude["engines"], {"claude-code": ">=2.0.0"})
        market = read(PROJECT / ".claude-plugin/marketplace.json")
        self.assertEqual(market["name"], "prune-marketplace")
        self.assertEqual(market["owner"], {"name": "yoyo-wu98"})
        self.assertIn("28 AI tools", market["metadata"]["description"])
        self.assertEqual(market["plugins"], [{"name": "prune", "description": claude["description"],
                                              "source": "./", "strict": True}])
        for plugin in (codex, cursor):
            self.assertEqual(plugin["skills"], "./skills/")
        self.assertEqual(cursor["mcpServers"], "./.mcp.json")
        self.assertEqual((cursor["commands"], cursor["rules"]), ("./commands/", "./rules/"))
        market = read(PROJECT / ".agents/plugins/marketplace.json")
        self.assertEqual(market["name"], "prune-marketplace")
        self.assertEqual(market["plugins"], [{
            "name": "prune", "source": {"source": "local", "path": "./"},
            "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"},
            "category": "Developer Tools"}])
        self.assertEqual(codex["license"], "MIT")
        self.assertTrue(codex["keywords"])
        ui = codex["interface"]
        self.assertEqual(ui["displayName"], "Prune")
        self.assertEqual(len(ui["defaultPrompt"]), 3)
        png = (PROJECT / ui["logo"]).read_bytes()
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(struct.unpack(">II", png[16:24]), (512, 512))
        self.assertEqual(read(PROJECT / codex["mcpServers"]), {"mcpServers": {"prune": {
            "command": "python3", "args": ["-B", "./app.py", "--mcp"], "cwd": "."}}})

    def test_mcp_paths_and_safety_rules(self):
        for name, variable in (("mcp_config.json", "PLUGIN_ROOT"), (".mcp.json", "CLAUDE_PLUGIN_ROOT")):
            self.assertEqual(read(PROJECT / name), {"mcpServers": {"prune": {
                "command": "python3", "args": ["-B", "${" + variable + "}/app.py", "--mcp"]}}})
        rules, command, mdc = [(PROJECT / name).read_text(encoding="utf-8")
                               for name in ("rules/AGENTS.md", "commands/prune.md", "rules/prune.mdc")]
        self.assertFalse(rules.startswith("---"))
        self.assertTrue(mdc.startswith("---\ndescription:"))
        self.assertIn("alwaysApply: false\n---", mdc)
        self.assertIn("/prune", command)
        for text in (rules, command, mdc):
            self.assertIn("open_prune_ui", text)
            self.assertIn("确认", text)
        for text in (command, mdc):
            self.assertIn("scan_ai_caches", text)
        for text in (rules, mdc):
            self.assertIn("跨会话", text)
            self.assertIn("摘要", text)

    def test_release_archive_runs_outside_checkout(self):
        subprocess.run([sys.executable, PROJECT / "packaging/build.py", "--target", "plugins",
                        "--dist-dir", self.root], check=True, cwd=self.root, timeout=30)
        with zipfile.ZipFile(Path(self.root, "prune-plugins-v2.1.0.zip")) as archive:
            self.assertIsNone(archive.testzip())
            names = archive.namelist()
            self.assertEqual(len(names), len(set(names)))
            expected = {*MANIFESTS, "skills/ai-cache-cleaner/SKILL.md", "app.py",
                        "assets/mark.svg", "assets/icon.png", "web/index.html",
                        "web/app.css", "web/app.js", "web/tokens.css"}
            expected.update(p.relative_to(PROJECT).as_posix() for p in PROJECT.glob("aicleaner/*.py")
                            if p.is_file() and not p.name.startswith("."))
            self.assertEqual(set(names), expected)
            for name in names:
                self.assertEqual(archive.read(name), (PROJECT / name).read_bytes())
            archive.extractall(Path(self.root, "bundle"))
        self.check_mcp(Path(self.root, "bundle"))

    def check_mcp(self, root):
        request = b'{"jsonrpc":"2.0","method":"tools/list","id":1}\n'
        args = read(root / "mcp_config.json")["mcpServers"]["prune"]["args"]
        args = [arg.replace("${PLUGIN_ROOT}", str(root)) for arg in args]
        result = subprocess.run([sys.executable, "-E", *args], input=request,
                                cwd=self.root, check=True, capture_output=True, timeout=30)
        self.assertEqual(result.stderr, b"")
        self.assertFalse((root / "aicleaner/__pycache__").exists())
        tools = json.loads(result.stdout)["result"]["tools"]
        visible = [t for t in tools if t.get("_meta", {}).get("ui", {}).get("visibility") != ["app"]]
        self.assertEqual(len(visible), 12)
        self.assertIn("open_prune_ui", {t["name"] for t in tools})

    def test_antigravity_self_contained_never_reads_gemini_config(self):
        gemini = Path(self.h(".gemini/config/config.json"))
        put(gemini, "not a plugin config")
        before = gemini.stat().st_mtime_ns
        original = io.open

        def guarded(path, *args, **kwargs):
            if not isinstance(path, int):
                self.assertNotEqual(Path(path), gemini)
            return original(path, *args, **kwargs)

        with patch("io.open", side_effect=guarded), patch("builtins.open", side_effect=guarded):
            root = gemini.parent / "plugins/prune"
            result = install_harnesses("antigravity", apply=True)
            self.assertEqual(result["status"], "ok", result)
            self.assertTrue((root / "web/app.js").is_file())
            self.assertTrue((root / "assets/mark.svg").is_file())
            self.assertFalse((root / "aicleaner/__pycache__").exists())
            self.check_mcp(root)
            put(root / "assets/logo.svg", "old")
            update, = install_harnesses("antigravity", apply=True)["results"]
            self.assertEqual((Path(update["backup"]) / "assets/logo.svg").read_bytes(), b"old")
            self.assertEqual(uninstall_harnesses("antigravity", apply=True)["status"], "ok")
            self.assertFalse(root.exists())
        self.assertEqual(gemini.read_bytes(), b"not a plugin config")
        self.assertEqual(gemini.stat().st_mtime_ns, before)


class TestHarnesses(FakeHome):
    def setUp(self):
        super().setUp()
        home, support = Path(self.home), Path(self.roaming)
        self.plugin = home / ".gemini/config/plugins/prune"
        self.settings = home / ".claude/settings.json"
        self.codex = home / ".codex/config.toml"
        self.configs = {
            "claude_code": home / ".claude.json",
            "claude_desktop": support / "Claude/claude_desktop_config.json",
            "cursor": home / ".cursor/mcp.json",
            "windsurf": home / ".codeium/windsurf/mcp_config.json",
            "trae": support / "Trae CN/User/mcp.json",
            "vscode": support / "Code/User/mcp.json",
            "opencode": home / ".config/opencode/opencode.json",
        }

    def test_detection_and_preview_never_write(self):
        self.configs["cursor"].parent.mkdir()
        original = self.snapshot()
        for result in (install_harnesses(), uninstall_harnesses(), install_harnesses(["codex", "cursor"])):
            self.assertTrue(result["dry_run"])
            self.assertEqual(result["status"], "ok", result)
            self.assertEqual(self.snapshot(), original)
        rows = {r["harness"]: r for r in install_harnesses("all")["results"]}
        self.assertEqual(set(rows), {*self.configs, "antigravity", "codex"})
        self.assertEqual(rows["cursor"]["status"], "detected")
        self.assertEqual(rows["cursor"]["path"], str(self.configs["cursor"]))
        self.assertEqual(rows["cursor"]["action"], "would_install")
        self.assertEqual(rows["codex"]["status"], "not_installed")
        self.assertEqual(install_harnesses("all", apply=True)["status"], "ok")
        self.assertEqual(set(self.snapshot()) - set(original), {self.configs["cursor"]})
        self.assertEqual(install_harnesses("cursor")["results"][0]["action"], "already_configured")

    def test_all_install_backup_idempotence_and_uninstall(self):
        self.plugin.parent.mkdir(parents=True)
        other = {"other": {"command": "other", "args": ["保留"]}}
        keys = {"vscode": "servers", "opencode": "mcp"}
        for name, path in self.configs.items():
            put(path, {"theme": "dark", keys.get(name, "mcpServers"): other})
        put(self.settings, {"theme": "dark", "statusLine": {"type": "command", "command": "old"}})
        put(self.codex, '# 保留\r\nmodel = "test"\r\n[mcp_servers.other]\r\ncommand = "other"\r\n')
        before = self.snapshot()
        dry = install_harnesses(with_statusline=True)
        self.assertEqual(len(dry["results"]), 10)
        self.assertTrue(all(r["action"] == "would_install" for r in dry["results"]), dry)
        self.assertEqual(self.snapshot(), before)
        result = install_harnesses(apply=True, with_statusline=True)
        self.assertEqual(result["status"], "ok", result)
        for row in result["results"]:
            self.assertEqual(row["action"], "installed")
            if row["component"] != "plugin":
                backup = Path(row["backup"])
                self.assertTrue(backup.name.endswith(".prune.bak"))
                self.assertEqual(backup.read_bytes(), before[Path(row["path"])][1])
        command = [sys.executable, "-B", str(PROJECT / "app.py"), "--mcp"]
        for name, path in self.configs.items():
            data = read(path)
            servers = data[keys.get(name, "mcpServers")]
            self.assertEqual(data["theme"], "dark")
            self.assertEqual(servers["other"], other["other"])
            expected = {"command": command[0], "args": command[1:]}
            if name == "vscode":
                expected["type"] = "stdio"
            elif name == "opencode":
                expected = {"type": "local", "command": command}
            self.assertEqual(servers["prune"], expected)
        self.assertEqual(read(self.settings)["theme"], "dark")
        self.assertEqual(read(self.settings)["statusLine"]["type"], "command")
        self.assertIn(" -B ", read(self.settings)["statusLine"]["command"])
        self.assertTrue(read(self.settings)["statusLine"]["command"].endswith(" --statusline --harness claude_code"))
        self.assertIn(b"[mcp_servers.prune]\r\n", self.codex.read_bytes())
        self.assertTrue(self.codex.read_bytes().startswith(before[self.codex][1]))
        self.assertFalse(Path(self.h(".gemini/config/config.json")).exists())
        self.assertTrue((self.plugin / "plugin.json").exists())
        after = self.snapshot()
        again = install_harnesses(apply=True, with_statusline=True)
        self.assertTrue(all(r["action"] == "already_configured" for r in again["results"]), again)
        self.assertTrue(uninstall_harnesses()["dry_run"])
        self.assertEqual(self.snapshot(), after)
        removed = uninstall_harnesses(apply=True)
        self.assertEqual(removed["status"], "ok", removed)
        for name, path in self.configs.items():
            self.assertEqual(read(path), json.loads(before[path][1]))
        self.assertEqual(read(self.settings), {"theme": "dark"})
        self.assertEqual(self.codex.read_bytes(), before[self.codex][1])
        self.assertFalse(self.plugin.exists())
        self.assertFalse(Path(self.h(".gemini/config/config.json")).exists())
        end = self.snapshot()
        self.assertEqual(uninstall_harnesses(apply=True)["status"], "ok")
        self.assertEqual(self.snapshot(), end)

    def test_statusline_preserves_user_replacement(self):
        put(self.settings, {"statusLine": {"command": "other"}})
        install_harnesses("claude_code", apply=True)
        self.assertEqual(read(self.settings)["statusLine"]["command"], "other")
        install_harnesses("claude_code", apply=True, with_statusline=True)
        custom = {"type": "command", "command": "custom --statusline --harness claude_code"}
        put(self.settings, {"statusLine": custom})
        uninstall_harnesses("claude_code", apply=True)
        self.assertEqual(read(self.settings)["statusLine"], custom)

    def test_uninstall_recognizes_pre_bytecode_flag_commands(self):
        from aicleaner._harness_toml import merge

        script = [sys.executable, str(PROJECT / "app.py")]
        join = subprocess.list2cmdline if os.name == "nt" else shlex.join
        old = join([*script, "--statusline", "--harness", "claude_code"])
        put(self.settings, {"statusLine": {"type": "command", "command": old}})
        put(self.codex, merge("", [*script, "--mcp"]))
        result = uninstall_harnesses(["claude_code", "codex"], apply=True)
        self.assertEqual(result["status"], "ok", result)
        self.assertEqual(read(self.settings), {})
        self.assertEqual(self.codex.read_bytes(), b"")

    def test_codex_update_quoted_tables_arrays_and_comments(self):
        start = ('note = """\n[mcp_servers.prune]\nnot a real table\n"""\n'
                 '[mcp_servers.other]\ncommand = "keep" # untouched\n')
        end = '[[things]]\nname = "keep"\n'
        put(self.codex, start + '[mcp_servers."prune"] # header\ncommand = "old"\n'
            'args = [\n  "old", # argument\n]\nenabled = true\n[mcp_servers.prune.env]\nA = "1"\n' + end)
        result = install_harnesses("codex", apply=True)
        self.assertEqual(result["status"], "ok", result)
        body = self.codex.read_text(encoding="utf-8")
        self.assertTrue(body.startswith(start) and body.endswith(end))
        for marker in ("# header", "# argument", "enabled = true", "[mcp_servers.prune.env]", "--mcp"):
            self.assertIn(marker, body)
        self.assertNotIn('"old"', body)
        self.assertEqual(install_harnesses("codex", apply=True)["results"][0]["action"], "already_configured")
        uninstall_harnesses("codex", apply=True)
        self.assertEqual(self.codex.read_text(encoding="utf-8"), start + "# header\n# argument\n" + end)

    def test_invalid_files_and_unowned_directory_are_untouched(self):
        put(self.configs["cursor"], '{"mcpServers": null}')
        put(self.configs["vscode"], '{"name":1,"name":2}')
        put(self.settings, "broken")
        put(self.codex, "[mcp_servers.prune\n")
        put(self.plugin / "notes", "not a plugin")
        original = self.snapshot()
        for fn in (install_harnesses, uninstall_harnesses):
            result = fn(apply=True, **({"with_statusline": True} if fn == install_harnesses else {}))
            errors = {r["harness"] for r in result["results"] if r["action"] == "error"}
            self.assertEqual(errors, {"cursor", "vscode", "claude_code", "codex", "antigravity"})
            self.assertEqual(self.snapshot(), original)

    def test_codex_unsupported_layouts_and_python310_fallback(self):
        from aicleaner import _harness_toml

        for parser in (_harness_toml.tomllib, None):
            with patch.object(_harness_toml, "tomllib", parser):
                for text in ("mcp_servers = 1", "mcp_servers = {}", "[mcp_servers]\nprune = {}"):
                    put(self.codex, text)
                    original = self.snapshot()
                    for fn in (install_harnesses, uninstall_harnesses):
                        self.assertEqual(fn("codex", apply=True)["status"], "error")
                        self.assertEqual(original, self.snapshot())
                original = '# header\n[mcp_servers.other]\ncommand = "a#b"\n'
                put(self.codex, original)
                for fn in (install_harnesses, uninstall_harnesses):
                    result = fn("codex", apply=True)
                    self.assertEqual(result["status"], "ok", result)
                self.assertEqual(self.codex.read_bytes(), original.encode())

    def test_codex_backup_names_when_clock_does_not_advance(self):
        put(self.codex, 'model = "test"\n')
        backups = []
        with patch.object(harness, "datetime") as clock:
            clock.now.return_value = datetime(2026, 12, 31, tzinfo=timezone.utc)
            for fn in (install_harnesses, uninstall_harnesses, install_harnesses):
                before = self.codex.read_bytes()
                result = fn("codex", apply=True)
                self.assertEqual(result["status"], "ok", result)
                backup = Path(result["results"][0]["backup"])
                self.assertNotIn(backup, backups)
                self.assertEqual(backup.read_bytes(), before)
                backups.append(backup)
        self.assertEqual(set(self.codex.parent.glob("*.prune.bak")), set(backups))

    def test_windows_replace_retries_only_transient_permission_errors(self):
        put(self.codex, "# original\n")
        replace = os.replace
        tries = []

        def transient(src, dest):
            tries.append(dest)
            if len(tries) < 3:
                raise PermissionError("sharing violation")
            return replace(src, dest)

        with patch.object(sys, "platform", "win32"), patch("time.sleep") as sleep, \
                patch("os.replace", side_effect=transient):
            result = install_harnesses("codex", apply=True)
            self.assertEqual(result["status"], "ok", result)
            self.assertEqual(len(tries), 3)
            self.assertEqual(sleep.call_count, 2)
            sleep.assert_called_with(0.05)
        before = self.codex.read_bytes()
        with patch.object(sys, "platform", "win32"), patch("time.sleep"), \
                patch("os.replace", side_effect=PermissionError("sharing violation")) as fail:
            result = uninstall_harnesses("codex", apply=True)
            self.assertEqual(result["status"], "error")
            self.assertEqual(fail.call_count, 5)
            self.assertIn("sharing violation", result["results"][0]["error"])
            self.assertEqual(self.codex.read_bytes(), before)

    def test_codex_plugin_dry_run_migrate_and_reverse(self):
        from aicleaner import _harness_toml

        put(self.codex, '# preserve\nmodel = "test"\n')
        install_harnesses("codex", apply=True)  # legacy fallback
        before = self.snapshot()
        marker = ('[marketplaces.prune-marketplace]\nsource_type = "local"\n'
                  f'source = {json.dumps(str(PROJECT))}\n[plugins."prune@prune-marketplace"]\nenabled = true\n')

        def invoke(cmd, **kwargs):
            self.assertEqual(kwargs["env"]["CODEX_HOME"], str(self.codex.parent))
            if cmd[2] == "add":
                put(self.codex, self.codex.read_bytes().decode() + marker)
            return subprocess.CompletedProcess(cmd, 0)

        expected = [["mock-codex", "plugin", "marketplace", "add", str(PROJECT)],
                    ["mock-codex", "plugin", "add", "prune@prune-marketplace"]]
        with patch.object(harness, "_codex_cli", return_value="mock-codex"), \
                patch.object(harness, "_marketplace_source", return_value=PROJECT), \
                patch("subprocess.run", side_effect=invoke) as run:
            row, = install_harnesses("codex")["results"]
            self.assertEqual(row["commands"], expected)
            run.assert_not_called()
            self.assertEqual(self.snapshot(), before)
            result = install_harnesses("codex", apply=True)
            self.assertEqual(result["status"], "ok", result)
            self.assertEqual([call.args[0] for call in run.call_args_list], expected)
            self.assertEqual(self.codex.read_bytes().decode(), '# preserve\nmodel = "test"\n' + marker)
            run.reset_mock()
            expected = [["mock-codex", "plugin", "remove", "prune@prune-marketplace"],
                        ["mock-codex", "plugin", "marketplace", "remove", "prune-marketplace"]]
            with patch.object(_harness_toml, "tomllib", None):
                self.assertEqual(uninstall_harnesses("codex")["results"][0]["commands"], expected)
            result = uninstall_harnesses("codex", apply=True)
            self.assertEqual(result["status"], "ok", result)
            self.assertEqual([call.args[0] for call in run.call_args_list], expected)

    def test_codex_plugin_failure_and_custom_config(self):
        install_harnesses("codex", apply=True)
        original = self.codex.read_bytes()
        with patch.object(harness, "_codex_cli", return_value="mock-codex"), patch("subprocess.run") as run:
            run.return_value = subprocess.CompletedProcess([], 1, stderr=b"marketplace unavailable")
            result = install_harnesses("codex", apply=True)
            self.assertEqual(result["status"], "error")
            self.assertIn("marketplace unavailable", result["results"][0]["error"])
            self.assertEqual(self.codex.read_bytes(), original)
            run.return_value = subprocess.CompletedProcess([], 0)
            custom = '[mcp_servers.prune]\ncommand = "custom"\nargs = ["my-server"]\n'
            put(self.codex, custom)
            for fn in (install_harnesses, uninstall_harnesses):
                result = fn("codex", apply=True)
                self.assertEqual(result["status"], "ok", result)
                self.assertEqual(self.codex.read_bytes(), custom.encode())
            put(self.codex, '[marketplaces.prune-marketplace]\nsource_type = "git"\n')
            run.reset_mock()
            self.assertEqual(install_harnesses("codex", apply=True)["status"], "error")
            run.assert_not_called()

    def test_codex_staged_marketplace_has_no_checkout_state(self):
        destination = self.codex.parent / "prune" / "marketplace"
        with patch.object(harness, "_codex_cli", return_value="mock-codex"), \
                patch.object(sys, "frozen", True, create=True), patch("subprocess.run") as run:
            run.return_value = subprocess.CompletedProcess([], 0)
            row, = install_harnesses("codex")["results"]
            self.assertEqual(row["commands"][0][-1], str(destination))
            self.assertFalse(destination.exists())
            result = install_harnesses("codex", apply=True)
            self.assertEqual(result["status"], "ok", result)
            for name in (".codex-plugin/mcp.json", ".agents/plugins/marketplace.json",
                         "assets/icon.png", "aicleaner/cli.py", "app.py"):
                self.assertEqual((destination / name).read_bytes(), (PROJECT / name).read_bytes())
            for name in (".git", "build", "dist", ".codex-home", "demo_home"):
                self.assertFalse((destination / name).exists())
            result = uninstall_harnesses("codex", apply=True)
            self.assertEqual(result["status"], "ok", result)
            self.assertFalse(destination.exists())

    def test_links_and_parent_links_refused(self):
        target = Path(self.root, "other")
        put(target / "mcp.json", {"mcpServers": {"prune": {}}})
        try:
            self.configs["cursor"].parent.symlink_to(target, target_is_directory=True)
            self.configs["claude_code"].symlink_to(target / "mcp.json")
            self.plugin.parent.mkdir(parents=True)
            self.plugin.symlink_to(target, target_is_directory=True)
        except OSError as exc:
            self.skipTest(str(exc))
        before = self.snapshot()
        for fn in (install_harnesses, uninstall_harnesses):
            result = fn(["cursor", "claude_code", "antigravity"], apply=True)
            self.assertEqual({r["harness"] for r in result["results"] if r["action"] == "error"},
                             {"cursor", "claude_code", "antigravity"})
            self.assertEqual(before, self.snapshot())

    def test_command_resolution(self):
        self.assertIsNone(harness._codex_cli(self.codex.parent))
        with patch.dict(os.environ, HOME=self.home, CODEX_HOME=str(self.codex.parent)), \
                patch.object(sys, "platform", "darwin"), patch.object(Path, "is_file", return_value=False), \
                patch("shutil.which", return_value="/usr/local/bin/codex"):
            self.assertIsNone(harness._codex_cli(self.codex.parent))
        with patch.object(sys, "frozen", True, create=True):
            self.assertEqual(harness._mcp_command(), [sys.executable, "--mcp"])
        with patch("shutil.which", return_value="/bin/prune-mcp"):
            self.assertEqual(harness._mcp_command(), [sys.executable, "-B", str(PROJECT / "app.py"), "--mcp"])
            with patch.dict(os.environ):
                del os.environ["AICLEAN_FAKE_ROOT"]
                self.assertEqual(harness._mcp_command(), ["prune-mcp"])

    def test_app_support_and_trae_editions(self):
        for platform, relative in (("windows", "AppData/Roaming"), ("macos", "Library/Application Support"),
                                   ("linux", ".config")):
            os.environ["AICLEAN_FAKE_PLATFORM"] = platform
            base = Path(self.h(relative))
            self.assertEqual(paths.bases()["%APP_SUPPORT%"], str(base))
            for app in ("Trae", "Trae CN", "TRAE SOLO", "TRAE SOLO CN"):
                (base / app / "User").mkdir(parents=True)
            rows = install_harnesses(["trae", "vscode", "claude_desktop"], apply=True)["results"]
            self.assertEqual(len(rows), 6)
            for row in rows:
                self.assertTrue(Path(row["path"]).is_relative_to(base))
                self.assertEqual(row["action"], "installed")


    def test_cli_formats_repeated_flags_and_confirmation(self):
        install = ["--install-harness", "claude_code", "--install-harness", "cursor", "--with-statusline"]
        before = self.snapshot()
        for fmt in ("json", "agent", "text", "agent-md"):
            result = cli(*install, "--format", fmt)
            self.assertFalse(result.stderr)
            if fmt in ("json", "agent"):
                plan = json.loads(result.stdout)
                self.assertTrue(plan["dry_run"])
                self.assertEqual(len(plan["results"]), 3)
            else:
                self.assertIn(b"would_install", result.stdout)
                self.assertIn(b"--yes", result.stdout)
        for args in (["--uninstall-harness", "all"], ["--clean"], ["--statusline"], ["--tool", "codex"]):
            self.assertEqual(cli(*install, "--yes", *args, check=False).returncode, 2)
        self.assertEqual(self.snapshot(), before)
        applied = json.loads(cli(*install, "--json", "--yes").stdout)
        self.assertFalse(applied["dry_run"])
        self.assertTrue(all(r["action"] == "installed" for r in applied["results"]))
        self.assertIn("statusLine", read(self.settings))
        uninstall = ["--uninstall-harness", "claude_code", "--uninstall-harness", "cursor"]
        self.assertIn(b"would_uninstall", cli(*uninstall, "--format", "agent-md").stdout)
        self.assertIn("statusLine", read(self.settings))
        self.assertEqual(json.loads(cli(*uninstall, "--yes", "--format", "agent").stdout)["status"], "ok")
        self.assertNotIn("statusLine", read(self.settings))

    def test_atomic_write_failure_keeps_original(self):
        path = self.configs["cursor"]
        put(path, {"foo": 1})
        original = path.read_bytes()
        with patch("os.replace", side_effect=PermissionError("blocked")):
            result = install_harnesses("cursor", apply=True)
        self.assertEqual(result["status"], "error")
        self.assertEqual(path.read_bytes(), original)
        backup, = path.parent.glob("*.prune.bak")
        self.assertEqual(backup.read_bytes(), original)
        self.assertEqual(set(path.parent.iterdir()), {path, backup})

    def test_vsix_preview_validation_and_no_editor_in_fake_root(self):
        subprocess.run([sys.executable, PROJECT / "packaging/build.py", "--target", "vsix",
                        "--dist-dir", self.root], check=True, cwd=self.root, timeout=30)
        vsix = Path(self.root, "prune-statusbar-2.1.0.vsix")
        before = self.snapshot()
        with patch("subprocess.run") as run:
            preview = install_harnesses("vscode", with_vsix=vsix)
            self.assertEqual(preview["results"][1]["command"], ["code", "--install-extension", str(vsix)])
            self.assertEqual(self.snapshot(), before)
            fail = install_harnesses("cursor", apply=True, with_vsix=vsix.with_suffix(".missing"))
            self.assertEqual(fail["status"], "error")
            self.assertEqual(self.snapshot(), before)
            result = install_harnesses("vscode", apply=True, with_vsix=vsix)
            self.assertEqual(result["results"][1]["action"], "skipped")
            run.assert_not_called()
        self.assertTrue(self.configs["vscode"].is_file())
        # Exercise only the editor adapter with a mocked executable and subprocess.
        with patch("shutil.which", return_value="/mock/code"), patch("subprocess.run") as run, \
                patch.dict(os.environ):
            del os.environ["AICLEAN_FAKE_ROOT"]
            row = {}
            invoke = harness._vsix(vsix, "code", row)
            run.return_value.stdout = b"yoyo-wu98.prune-statusbar@2.1.0\n"
            invoke()
            self.assertEqual(row["action"], "already_configured")
            run.assert_called_once()
            run.return_value.stdout = b""
            invoke()
            self.assertEqual(run.call_args.args[0], ["/mock/code", "--install-extension", str(vsix)])

    def test_waybar_standalone_snippet_no_overwrite(self):
        path = Path(self.home, "waybar fragment.json")
        cli("--write-waybar", path)
        snippet = read(path)["custom/prune"]
        self.assertEqual(snippet["return-type"], "json")
        self.assertEqual(shlex.split(snippet["exec"])[-3:], ["--statusline", "--status-format", "json"])
        self.assertEqual(shlex.split(snippet["on-click"])[-1], "--open-ui")
        before = self.snapshot()
        self.assertNotEqual(cli("--write-waybar", path, check=False).returncode, 0)
        self.assertEqual(before, self.snapshot())


if __name__ == "__main__":
    unittest.main()
