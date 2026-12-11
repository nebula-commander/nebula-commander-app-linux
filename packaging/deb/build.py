#!/usr/bin/env python3
"""
Build the nebula-commander-desktop .deb: the GTK4/libadwaita desktop app, shipped
as plain Python source (GTK/PyGObject freezes poorly with PyInstaller), depending on
python3-gi/gir1.2-gtk-4.0/gir1.2-adw-1 (arch: all).

The app talks to the nebula-commander-service package over the system D-Bus service
org.beardedtek.NebulaCommander1 (ncclient/linux/dbus_server.py in the
nebula-commander-service repo). The client and service packages are built there.

Built via plain `dpkg-deb --build --root-owner-group` against a staged tree.
Requires dpkg-deb (Debian/Ubuntu host, container or WSL).

Usage:
    python3 build.py --version 0.5.2
"""
from __future__ import annotations

import argparse
import platform
import shutil
import subprocess  # nosec B404 - fixed args, shell=False throughout
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).parent.resolve()
REPO_ROOT = HERE.parent.parent
DIST_DIR = HERE / "dist"

_DEB_ARCH_MAP = {"x86_64": "amd64", "aarch64": "arm64", "amd64": "amd64", "arm64": "arm64"}

_APP_SOURCE_FILES = [
    "__init__.py",
    "desktop.py",
    "notify.py",
    "service_control.py",
    "autostart.py",
    "dbus_client.py",
]
ICON_SOURCE = REPO_ROOT / "packaging" / "flatpak" / "org.beardedtek.NebulaCommander.svg"


def deb_arch(machine: str | None) -> str:
    machine = (machine or platform.machine()).lower()
    if machine not in _DEB_ARCH_MAP:
        raise SystemExit(f"Unsupported architecture for .deb build: {machine}")
    return _DEB_ARCH_MAP[machine]


def get_version(explicit: str | None) -> str:
    if explicit:
        return explicit.lstrip("v")
    try:
        out = subprocess.run(  # nosec B603 B607 - build script, fixed git command
            ["git", "describe", "--tags", "--always"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        tag = out.stdout.strip().lstrip("v")
        return tag or "0.0.0"
    except (subprocess.SubprocessError, OSError):
        return "0.0.0"


def render_control(template_path: Path, version: str, arch: str) -> str:
    text = template_path.read_text(encoding="utf-8")
    return text.replace("@VERSION@", version).replace("@ARCH@", arch)


def copy_tree(src: Path, dst: Path) -> None:
    if src.exists():
        shutil.copytree(src, dst, dirs_exist_ok=True)


def build_deb(stage_dir: Path, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(  # nosec B603 B607 - build script, fixed dpkg-deb command
        ["dpkg-deb", "--build", "--root-owner-group", str(stage_dir), str(output_path)],
        check=True,
    )
    print(f"Built {output_path}")


def stage_desktop(version: str, arch: str, work_dir: Path) -> Path:
    stage = work_dir / "nebula-commander-desktop"
    copy_tree(HERE / "desktop" / "payload", stage)
    (stage / "DEBIAN").mkdir(parents=True, exist_ok=True)
    control = render_control(HERE / "desktop" / "DEBIAN" / "control.in", version, arch)
    (stage / "DEBIAN" / "control").write_text(control, encoding="utf-8")
    for name in ("postinst", "postrm"):
        src = HERE / "desktop" / "DEBIAN" / name
        dst = stage / "DEBIAN" / name
        shutil.copy2(src, dst)
        dst.chmod(0o755)

    app_dir = stage / "usr" / "share" / "nebula-commander-desktop" / "nebula_commander_app"
    app_dir.mkdir(parents=True, exist_ok=True)
    for name in _APP_SOURCE_FILES:
        shutil.copy2(REPO_ROOT / "nebula_commander_app" / name, app_dir / name)
        (app_dir / name).chmod(0o644)

    (stage / "usr" / "bin" / "nebula-commander-desktop").chmod(0o755)
    (stage / "usr" / "share" / "applications" / "org.beardedtek.NebulaCommander.desktop").chmod(0o644)

    icon_dst = (
        stage / "usr" / "share" / "icons" / "hicolor" / "scalable" / "apps" / "org.beardedtek.NebulaCommander.svg"
    )
    icon_dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ICON_SOURCE, icon_dst)
    icon_dst.chmod(0o644)
    return stage


def main() -> int:
    ap = argparse.ArgumentParser(description="Build the nebula-commander-desktop .deb")
    ap.add_argument("--version", help="Package version (default: git describe)")
    ap.add_argument("--arch", default=None, help="Debian arch (default: detect; the package is arch 'all')")
    args = ap.parse_args()

    if shutil.which("dpkg-deb") is None:
        print(
            "dpkg-deb not found - run this on a Debian/Ubuntu host "
            "(a debian:12/ubuntu:24.04 container or WSL works).",
            file=sys.stderr,
        )
        return 1

    version = get_version(args.version)
    arch = deb_arch(args.arch)
    print(f"Building nebula-commander-desktop .deb: version={version}")

    with tempfile.TemporaryDirectory(prefix="nc-deb-") as tmp:
        stage = stage_desktop(version, arch, Path(tmp))
        build_deb(stage, DIST_DIR / f"nebula-commander-desktop_{version}_all.deb")
    return 0


if __name__ == "__main__":
    sys.exit(main())
