"""Build Prune release assets. Native targets must run on their own OS."""
import argparse
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from aicleaner import __version__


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
        "--add-data", f"{ROOT / 'web'}{os.pathsep}web",
        "--add-data", f"{ROOT / 'assets/mark.svg'}{os.pathsep}assets",
    ]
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
    """Include each harness's manifest directory next to the shared runtime."""
    roots = [ROOT / name for name in (
        "app.py", "aicleaner", "web", "assets", "skills", "plugins", "integrations",
        ".mcp.json", "mcp.json", "plugin.json", "manifest.json", "gemini-extension.json",
    )]
    roots.extend(ROOT.glob(".*-plugin"))
    skip = {".git", ".venv", "node_modules", "__pycache__", ".DS_Store", ".env"}
    with zipfile.ZipFile(dist / f"prune-plugins-v{__version__}.zip", "w", zipfile.ZIP_DEFLATED) as archive:
        for root in sorted(roots):
            if root.is_symlink():
                continue
            paths = sorted(root.rglob("*")) if root.is_dir() else [root]
            for path in paths:
                relative = path.relative_to(ROOT)
                if skip.intersection(relative.parts) or path.suffix in (".pyc", ".pyo"):
                    continue
                if dist.is_relative_to(root) and path.is_relative_to(dist):
                    continue
                if not path.is_symlink() and path.is_file():
                    archive.write(path, relative)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", choices=("auto", "macos", "windows", "linux", "wheel", "plugins"),
                        default="auto")
    parser.add_argument("--dist-dir", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    host = {"darwin": "macos", "win32": "windows", "linux": "linux"}.get(sys.platform)
    target = host if args.target == "auto" else args.target
    if not target or target not in (host, "wheel", "plugins"):
        parser.error("Build native apps on the target operating system.")
    dist = args.dist_dir.resolve()
    dist.mkdir(parents=True, exist_ok=True)
    if target == "wheel":
        run(sys.executable, "-m", "pip", "wheel", "--no-build-isolation", "--no-deps",
            "--wheel-dir", dist, ".")
    elif target == "plugins":
        build_plugins(dist)
    else:
        with tempfile.TemporaryDirectory(prefix="prune-build-") as temp:
            build_native(target, dist, Path(temp))


if __name__ == "__main__":
    main()
