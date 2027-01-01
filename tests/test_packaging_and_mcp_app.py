"""Distribution contracts and MCP Apps, isolated from the real home and browser."""
import io
import json
import os
import runpy
import shutil
import subprocess
import sys
import tarfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from urllib.request import urlopen

from fixtures_cleaner import PROJECT, FakeHome, write
from aicleaner import agent, cli, mcp_server, paths, server, sessions

URI = "ui://prune/app.html"
MIME = "text/html;profile=mcp-app"


def request(method, **params):
    return mcp_server._dispatch({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})


def open_ui(**arguments):
    return request("tools/call", name="open_prune_ui", arguments=arguments)


class TestVisualApp(FakeHome):
    def setUp(self):
        super().setUp()
        os.environ.pop("PRUNE_MCP_APP_HTML", None)
        write(self.h(".codex/log/example.log"), 1024, age_days=45)

    def test_resource_discovery_and_embedded_bridge(self):
        init = request("initialize")["result"]
        self.assertEqual(init["serverInfo"]["version"], "2.1.0")
        self.assertEqual(init["capabilities"], {"tools": {}, "resources": {}})
        resource, = request("resources/list")["result"]["resources"]
        self.assertEqual(resource, {
            "uri": URI, "mimeType": MIME, "name": "Prune Visual Space Map",
            "description": "Interactive ASCII Cartography disk map and cache/session inspector",
        })
        for params in ({}, {"uri": "file:///missing"}, {"uri": None}):
            self.assertEqual(request("resources/read", **params)["error"]["code"], -32602)
        content, = request("resources/read", uri=URI)["result"]["contents"]
        self.assertEqual((content["uri"], content["mimeType"]), (URI, MIME))
        self.assertIs(content["_meta"]["ui"]["prefersBorder"], False)
        html = content["text"]
        self.assertLess(len(html.encode()), 1024 * 1024)
        self.assertNotRegex(html, r"(?i)<(?:script|link)\b[^>]*\b(?:src|href)\s*=")
        for marker in ("postMessage", "ui/initialize", "2026-01-26", "ui/notifications/initialized",
                       "ui/notifications/tool-input", "ui/notifications/tool-result",
                       "ui/notifications/host-context-changed", "ui/notifications/size-changed",
                       "ResizeObserver", "--color-background-primary", "hostContext", "hostCapabilities",
                       "tools/call", "scan_ai_caches", "inspect_cache_rule", "plan_cache_clean",
                       "list_all_sessions", "detect_ai_reviewers", "open_prune_ui", "ui/open-link"):
            self.assertIn(marker, html)
        self.assertNotIn("apply_cache_clean", html)
        self.assertNotIn("review_session_transcripts", html)

    def test_live_override_is_reread(self):
        override = Path(self.root, "custom.html")
        os.environ["PRUNE_MCP_APP_HTML"] = str(override)
        for version in ("one", "two"):
            html = f"<h1>{version}</h1>"
            override.write_text(html, encoding="utf-8")
            self.assertEqual(request("resources/read", uri=URI)["result"]["contents"][0]["text"], html)

    def test_entrypoints_and_optional_schema(self):
        tools = request("tools/list")["result"]["tools"]
        self.assertEqual(len(tools), 14)
        by_name = {tool["name"]: tool for tool in tools}
        tool = by_name["open_prune_ui"]
        self.assertIs(tool["annotations"]["readOnlyHint"], True)
        for item in (tool, by_name["scan_ai_caches"]):
            self.assertEqual(item["_meta"]["ui"], {"resourceUri": URI})
        self.assertEqual(tool["_meta"]["com.google.antigravity/ui"]["entrypoints"], [
            {"type": "aux_pane", "title": "Prune", "hideFloatingComposer": True},
            {"type": "global", "title": "Prune"},
        ])
        self.assertEqual(tool["inputSchema"]["required"], [])
        props = tool["inputSchema"]["properties"]
        self.assertEqual([props[k]["default"] for k in ("fast", "launch_browser", "port")], [True, False, 0])

    def test_empty_arguments_read_only_and_invalid_options(self):
        before = self.snapshot()
        with patch.object(mcp_server, "_spawn_ui") as spawn, patch("webbrowser.open") as browser:
            result = open_ui()["result"]
            self.assertFalse(result["isError"])
            scan = result["structuredContent"]
            self.assertEqual(scan["action"], "scan")
            self.assertEqual(scan["phase"], "pending")
            self.assertEqual(scan["snapshot"], [])
            self.assertIn("codex", [u["id"] for u in scan["units"]])
            self.assertEqual(scan["filters"], {"fast": True, "limit": 30, "min_size": 0, "verbose": False})
            self.assertNotIn("ui_url", scan)
            self.assertLess(len(json.dumps(result).encode()), 1_000_000)
            for args in ({"tools": ["missing"]}, {"launch_browser": 1}, {"fast": "true"},
                         {"port": True}, {"port": -1}, {"port": 65536}, {"url": "bad"}):
                self.assertEqual(open_ui(**args)["error"]["code"], -32602)
            spawn.assert_not_called()
            browser.assert_not_called()
        self.assertEqual(self.snapshot(), before)

    def test_explicit_browser_launch_and_fallback_link(self):
        url = "http://127.0.0.1:8765/"
        with patch.object(mcp_server, "_spawn_ui", return_value=url) as spawn, \
                patch("webbrowser.open", return_value=False) as browser:
            result = open_ui(tools=["codex"], fast=False, port=8765, launch_browser=True)["result"]
        spawn.assert_called_once_with(8765)
        browser.assert_called_once_with(url)
        self.assertIn(f"]({url})", result["content"][0]["text"])
        scan = result["structuredContent"]
        self.assertEqual(scan["ui_url"], url)
        self.assertIs(scan["browser_opened"], False)
        self.assertIs(scan["filters"]["fast"], False)
        self.assertEqual(scan["filters"]["tools"], ["codex"])

    def test_handshake_accepts_only_bound_loopback_port(self):
        with patch("subprocess.Popen") as popen:
            proc = popen.return_value
            proc.poll.return_value = None
            proc.stdout = io.BytesIO(b"http://127.0.0.1:1234/\r\n")
            self.assertEqual(mcp_server._spawn_ui(0), "http://127.0.0.1:1234/")
            self.assertEqual(popen.call_args.args[0][-3:], ["--serve", "--port", "0"])
            self.assertEqual(popen.call_args.kwargs["stdin"], subprocess.DEVNULL)
            for line in (b"", b"http://localhost:1234/", b"http://127.0.0.1:65536/", b"http://127.0.0.1:9999/"):
                proc.stdout = io.BytesIO(line)
                with self.assertRaises(OSError):
                    mcp_server._spawn_ui(1234)
            self.assertEqual(proc.kill.call_count, 4)

    def test_oversize_samples_keep_scan_totals(self):
        raw = agent.scan_result(tools=["codex"])
        raw["items"][0]["paths"] = ["x" * 1_000_000]
        with patch.object(mcp_server.scan_units, "scan_unit", return_value=raw):
            result = request("tools/call", name="app_scan_unit", arguments={"unit": "codex"})["result"]
        self.assertLess(len(json.dumps(result).encode()), 1_000_000)
        self.assertEqual(result["structuredContent"]["total_bytes"], 1024)
        self.assertNotIn("paths", result["structuredContent"]["items"][0])


class TestDistribution(FakeHome):
    def test_finder_argument_and_console_entrypoints(self):
        psn = "-psn_0_12345"
        raw = subprocess.check_output([sys.executable, PROJECT / "app.py", psn, "--version"], cwd=self.root)
        self.assertEqual(raw.strip(), b"app.py 2.1.0")
        with patch.object(sys, "argv", ["prune", psn, "--version"]), redirect_stdout(io.StringIO()) as out:
            with self.assertRaises(SystemExit) as result:
                cli.main()
            self.assertEqual(result.exception.code, 0)
            self.assertEqual(out.getvalue().strip(), "prune 2.1.0")
        with patch.object(sys, "argv", ["prune-mcp", psn]), patch.object(mcp_server, "serve") as serve:
            cli.main_mcp()
            serve.assert_called_once_with()

    def test_demo_temp_home_and_shutdown(self):
        homes = []

        def visit(url):
            home = Path(paths.home())
            homes.append(home)
            self.assertNotEqual(home, Path(self.home))
            self.assertTrue((home / "ai-outputs/report_v1.md").is_file())
            self.assertTrue((home / ".codex/log/export.log").is_file())
            self.assertEqual(len(sessions.list_sessions()["sessions"]), 3)
            with urlopen(url, timeout=5) as response:
                self.assertIn(b"Prune", response.read())
            raise KeyboardInterrupt

        with patch.object(sys, "argv", ["prune-demo"]), patch("webbrowser.open", side_effect=visit), \
                redirect_stdout(io.StringIO()):
            cli.main_demo()
        self.assertEqual(len(homes), 1)
        self.assertFalse(homes[0].parent.exists())
        self.assertEqual(os.environ["AICLEAN_FAKE_ROOT"], self.root)

    def test_checkout_wheel_and_frozen_resources(self):
        self.assertEqual(Path(server.web_dir()), PROJECT / "web")
        self.assertEqual(Path(server.asset_file("mark.svg")), PROJECT / "assets/mark.svg")
        self.assertIsNone(server.asset_file("../app.py"))
        pkg = Path(self.root, "aicleaner")
        for root in (pkg / "_bundle", Path(self.root, "_MEI")):
            (root / "web").mkdir(parents=True)
            write(root / "assets/mark.svg")
        with patch.object(paths, "__file__", str(pkg / "paths.py")):
            self.assertEqual(Path(server.web_dir()), pkg / "_bundle/web")
            self.assertEqual(Path(server.asset_file("mark.svg")), pkg / "_bundle/assets/mark.svg")
            with patch.object(sys, "_MEIPASS", str(Path(self.root, "_MEI")), create=True):
                self.assertEqual(Path(server.web_dir()), Path(self.root, "_MEI/web"))
                self.assertEqual(Path(server.asset_file("mark.svg")), Path(self.root, "_MEI/assets/mark.svg"))

    @unittest.skipIf(sys.version_info < (3, 11), "tomllib requires Python 3.11+")
    def test_pep621(self):
        import tomllib

        config = tomllib.loads((PROJECT / "pyproject.toml").read_text(encoding="utf-8"))
        project = config["project"]
        self.assertEqual((project["name"], project["version"], project["requires-python"]),
                         ("prune-ai", "2.1.0", ">=3.10"))
        self.assertEqual(project["dependencies"], [])
        self.assertEqual(project["optional-dependencies"], {
            "desktop": ["pywebview>=5.0"], "build": ["pyinstaller>=6.0", "pywebview>=5.0"],
        })
        self.assertEqual(project["scripts"], {"prune": "aicleaner.cli:main", "prune-mcp": "aicleaner.cli:main_mcp",
                                              "prune-demo": "aicleaner.cli:main_demo"})

    def test_linux_archive_includes_executable_after_plugin_data(self):
        build = runpy.run_path(str(PROJECT / "packaging/build.py"))
        dist = Path(self.root)
        (dist / "prune").write_bytes(b"executable")
        with patch("subprocess.run") as freeze:
            build["build_native"]("linux", dist, dist)
        args = freeze.call_args.args[0]
        self.assertEqual(args[args.index("--name") + 1], "prune")
        excluded = {args[i + 1] for i, flag in enumerate(args) if flag == "--exclude-module"}
        self.assertTrue({"tkinter", "sqlite3", "unittest", "test", "webview"} <= excluded)
        self.assertFalse({"ssl", "urllib", "http", "compression", "email"} & excluded)
        for name in ("index.html", "app.js", "app.css", "tokens.css"):
            self.assertIn(f"{PROJECT / 'web' / name}{os.pathsep}web", args)
        with tarfile.open(next(dist.glob("Prune-linux-*.tar.gz"))) as archive:
            with archive.extractfile("prune") as exe:
                self.assertEqual(exe.read(), b"executable")

    def test_workflows_and_installers(self):
        workflows = PROJECT / ".github/workflows"
        ci = (workflows / "ci.yml").read_text(encoding="utf-8")
        release = (workflows / "release.yml").read_text(encoding="utf-8")
        for os_label in ("ubuntu-latest", "macos-latest", "windows-latest"):
            self.assertIn(os_label, ci)
            self.assertIn(os_label, release)
        for text in ("pull_request", "3.12", "unittest discover", "node --check web/app.js", "--describe", "4096"):
            self.assertIn(text, ci)
        for text in ("workflow_dispatch", "v*", "build-apps:", "build-packages:", "SHA256SUMS.txt",
                     "contents: write", "softprops/action-gh-release@v2"):
            self.assertIn(text, release)
        for name in ("install.sh", "install.ps1"):
            script = PROJECT / "scripts" / name
            body = script.read_text(encoding="utf-8")
            for marker in ("yoyo-wu98/390_ai-cache-cleaner", "PRUNE_REPO", "PRUNE_VERSION",
                           "SHA256SUMS.txt", "pipx", "uv", "prune --demo", "prune --mcp"):
                self.assertIn(marker, body)
            if name.endswith(".sh") and os.name == "posix":
                subprocess.run(["sh", "-n", script], check=True)
            if name.endswith(".ps1") and shutil.which("pwsh"):
                subprocess.run(["pwsh", "-NoProfile", "-Command",
                                "$null = [scriptblock]::Create((Get-Content -Raw scripts/install.ps1))"],
                               cwd=PROJECT, check=True)


if __name__ == "__main__":
    unittest.main()
