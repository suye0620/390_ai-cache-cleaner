"""Build Prune release assets. Native targets must run on their own OS."""
import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from aicleaner import __version__

# Files copied into standalone Antigravity and Codex plugins from a desktop build.
# Keep in sync with the wheel's aicleaner._bundle in pyproject.toml.
PLUGIN_FILES = (
    "app.py", "plugin.json", "mcp_config.json", "assets/logo.svg", "assets/mark.svg",
    "rules/AGENTS.md", "skills/ai-cache-cleaner/SKILL.md",
    ".agents/plugins/marketplace.json", ".codex-plugin/plugin.json", ".codex-plugin/mcp.json",
    "assets/icon.png", "web/index.html", "web/app.js", "web/app.css", "web/tokens.css",
)

# Keep network, TLS and compression intact for AI review and transcript readers.
NATIVE_EXCLUDES = (
    "tkinter", "unittest", "pydoc", "doctest", "xmlrpc", "ftplib", "imaplib",
    "poplib", "smtplib", "nntplib", "sqlite3", "lib2to3", "ensurepip",
    "idlelib", "turtledemo", "turtle", "test",
)


def run(*args):
    subprocess.run(args, cwd=ROOT, check=True)


def architecture():
    machine = platform.machine().lower()
    return {"amd64": "x64", "x86_64": "x64", "aarch64": "arm64"}.get(machine, machine)


def mac_icon(work):
    if not (shutil.which("sips") and shutil.which("iconutil")):
        return None
    iconset = work / "Prune.iconset"
    iconset.mkdir()
    icon = work / "Prune.icns"
    try:
        for size in (16, 32, 128, 256, 512):
            for scale, suffix in ((1, ""), (2, "@2x")):
                pixels = str(size * scale)
                dest = iconset / f"icon_{size}x{size}{suffix}.png"
                run("sips", "-s", "format", "png", "-z", pixels, pixels,
                    ROOT / "assets/icon.png", "--out", dest)
        run("iconutil", "-c", "icns", "-o", icon, iconset)
    except (OSError, subprocess.CalledProcessError) as exc:
        print(f"Using the default icon: {exc}", file=sys.stderr)
        return None
    return icon


def build_native(target, dist, work):
    name = "prune" if target == "linux" else "Prune"
    options = [
        "--noconfirm", "--name", name, "--distpath", dist,
        "--workpath", work / "build", "--specpath", work,
        "--collect-submodules", "aicleaner",
        # PyInstaller's PYZ is not usable by the plugin's external python3.
        "--add-data", f"{ROOT / 'aicleaner/*.py'}{os.pathsep}aicleaner",
    ]
    for module in NATIVE_EXCLUDES:
        options += ["--exclude-module", module]
    for asset in PLUGIN_FILES:
        options += ["--add-data", f"{ROOT / asset}{os.pathsep}{Path(asset).parent}"]
    if target == "macos":
        options += ["--onedir", "--windowed", "--osx-bundle-identifier", "io.github.yoyowu98.prune"]
        if icon := mac_icon(work):
            options += ["--icon", icon]
    elif target == "windows":
        options += ["--onefile", "--windowed", "--icon", ROOT / "assets/icon.ico"]
    else:
        # A stock Linux desktop may not have a WebKitGTK or Qt runtime.
        options += ["--onefile", "--exclude-module", "webview"]
    run(sys.executable, "-m", "PyInstaller", *options, ROOT / "app.py")

    stem = f"Prune-{target}-{architecture()}"
    if target == "macos":
        app = dist / "Prune.app"
        run("ditto", "-c", "-k", "--keepParent", app, dist / f"{stem}.zip")
        image = work / "image"
        image.mkdir()
        run("ditto", app, image / "Prune.app")
        (image / "Applications").symlink_to("/Applications")
        run("hdiutil", "create", "-volname", "Prune", "-srcfolder", image,
            "-ov", "-format", "UDZO", dist / f"{stem}.dmg")
    elif target == "windows":
        exe = dist / "Prune.exe"  # Legacy build.bat output.
        shutil.copy2(exe, dist / f"{stem}.exe")
        with zipfile.ZipFile(dist / f"{stem}.zip", "w", zipfile.ZIP_DEFLATED) as archive:
            archive.write(exe, exe.name)
    else:
        linux = ROOT / "packaging/linux"
        with tarfile.open(dist / f"{stem}.tar.gz", "w:gz") as archive:
            for path in (dist / name, linux / "prune.desktop", ROOT / "assets/mark.svg",
                         linux / "install-desktop.sh"):
                archive.add(path, arcname=path.name)


def build_plugins(dist):
    """Package the four plugin layouts at archive root, without checkout state."""
    names = {
        *PLUGIN_FILES, ".mcp.json", ".claude-plugin/plugin.json",
        ".claude-plugin/marketplace.json",
        ".cursor-plugin/plugin.json", "commands/prune.md", "rules/prune.mdc",
    }
    names.update(path.relative_to(ROOT).as_posix() for path in ROOT.glob("aicleaner/*.py")
                 if not path.name.startswith("."))
    with zipfile.ZipFile(dist / f"prune-plugins-v{__version__}.zip", "w", zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(names):
            path = ROOT / name
            if path.resolve() != path or not path.is_file():
                raise ValueError(f"Missing or linked plugin file: {name}")
            archive.writestr(zipfile.ZipInfo(name), path.read_bytes(),
                             compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)


def build_vsix(dist):
    """Build the local UI extension from an explicit allowlist, without npm/vsce."""
    root = ROOT / "extensions/prune-statusbar"
    files = ("package.json", "extension.js", "README.md")
    pkg = json.loads((root / "package.json").read_text(encoding="utf-8"))
    if pkg["version"] != __version__:
        raise ValueError("The status bar extension and Prune versions must match")

    manifest = ET.Element("PackageManifest", Version="2.0.0",
                          xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011")
    meta = ET.SubElement(manifest, "Metadata")
    ET.SubElement(meta, "Identity", Language="en-US", Id=pkg["name"],
                  Version=pkg["version"], Publisher=pkg["publisher"])
    ET.SubElement(meta, "DisplayName").text = pkg["displayName"]
    ET.SubElement(meta, "Description", {"xml:space": "preserve"}).text = pkg["description"]
    ET.SubElement(meta, "Categories").text = ",".join(pkg["categories"])
    props = ET.SubElement(meta, "Properties")
    ET.SubElement(props, "Property", Id="Microsoft.VisualStudio.Code.Engine", Value=pkg["engines"]["vscode"])
    ET.SubElement(props, "Property", Id="Microsoft.VisualStudio.Code.ExtensionKind",
                  Value=",".join(pkg["extensionKind"]))
    ET.SubElement(ET.SubElement(manifest, "Installation"), "InstallationTarget", Id="Microsoft.VisualStudio.Code")
    ET.SubElement(manifest, "Dependencies")
    assets = ET.SubElement(manifest, "Assets")
    ET.SubElement(assets, "Asset", Type="Microsoft.VisualStudio.Code.Manifest",
                  Path="extension/package.json", Addressable="true")
    ET.SubElement(assets, "Asset", Type="Microsoft.VisualStudio.Services.Content.Details",
                  Path="extension/README.md", Addressable="true")

    types = ET.Element("Types", xmlns="http://schemas.openxmlformats.org/package/2006/content-types")
    for suffix, mime in (("vsixmanifest", "text/xml"), ("json", "application/json"),
                         ("js", "application/javascript"), ("md", "text/markdown")):
        ET.SubElement(types, "Default", Extension=suffix, ContentType=mime)

    entries = {"[Content_Types].xml": ET.tostring(types, encoding="utf-8", xml_declaration=True),
               "extension.vsixmanifest": ET.tostring(manifest, encoding="utf-8", xml_declaration=True)}
    for name in files:
        entries[f"extension/{name}"] = (root / name).read_bytes()
    with zipfile.ZipFile(dist / f"prune-statusbar-{__version__}.vsix", "w") as archive:
        for name, data in entries.items():
            # Use a fixed timestamp so rebuilding the same checkout reproduces the package.
            archive.writestr(zipfile.ZipInfo(name), data, compress_type=zipfile.ZIP_DEFLATED)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", choices=("auto", "macos", "windows", "linux", "wheel", "plugins", "vsix"),
                        default="auto")
    parser.add_argument("--dist-dir", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    host = {"darwin": "macos", "win32": "windows", "linux": "linux"}.get(sys.platform)
    target = host if args.target == "auto" else args.target
    if not target or target not in (host, "wheel", "plugins", "vsix"):
        parser.error("Build native apps on the target operating system.")
    dist = args.dist_dir.resolve()
    dist.mkdir(parents=True, exist_ok=True)
    if target == "wheel":
        run(sys.executable, "-m", "pip", "wheel", "--no-build-isolation", "--no-deps",
            "--wheel-dir", dist, ".")
    elif target == "plugins":
        build_plugins(dist)
    elif target == "vsix":
        build_vsix(dist)
    else:
        with tempfile.TemporaryDirectory(prefix="prune-build-") as temp:
            build_native(target, dist, Path(temp))


if __name__ == "__main__":
    main()
