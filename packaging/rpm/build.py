#!/usr/bin/env python3
"""
Build the nebula-commander-desktop .rpm from the same payload as packaging/deb/build.py
(freedesktop.org files are identical on Debian and Fedora/RHEL/openSUSE; only the
metadata differs, see desktop.spec and desktop/post.sh, postun.sh).

The staged tree is packaged via `cp -a` in the spec's %install plus a generated
`%files -f <filelist>`. Version, stage dir and file list are injected via
`rpmbuild --define`. The client and service packages are built in the
nebula-commander-service repo.

Requires rpmbuild.

Usage:
    python3 build.py --version 0.6.2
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
DEB_DIR = REPO_ROOT / "packaging" / "deb"
DIST_DIR = HERE / "dist"

_RPM_ARCH_MAP = {"x86_64": "x86_64", "aarch64": "aarch64", "amd64": "x86_64", "arm64": "aarch64"}

_APP_SOURCE_FILES = [
    "__init__.py",
    "desktop.py",
    "notify.py",
    "service_control.py",
    "autostart.py",
    "dbus_client.py",
]
ICON_SOURCE = REPO_ROOT / "packaging" / "flatpak" / "org.beardedtek.NebulaCommander.svg"


def rpm_arch(machine: str | None) -> str:
    machine = (machine or platform.machine()).lower()
    if machine not in _RPM_ARCH_MAP:
        raise SystemExit(f"Unsupported architecture for .rpm build: {machine}")
    return _RPM_ARCH_MAP[machine]


def get_version(explicit: str | None) -> str:
    if explicit:
        version = explicit.lstrip("v")
    else:
        try:
            out = subprocess.run(  # nosec B603 B607 - build script, fixed git command
                ["git", "describe", "--tags", "--always"],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                check=True,
            )
            version = out.stdout.strip().lstrip("v") or "0.0.0"
        except (subprocess.SubprocessError, OSError):
            version = "0.0.0"
    # RPM's Version field can't contain a hyphen (unlike Debian's, which
    # commonly uses one for a revision suffix) - a raw `git describe` past
    # a tag (e.g. "0.6.2-3-gabcdef") would otherwise make rpmbuild reject
    # the spec outright.
    return version.replace("-", "_")


def copy_tree(src: Path, dst: Path) -> None:
    if src.exists():
        shutil.copytree(src, dst, dirs_exist_ok=True)


def write_filelist(stage: Path, path: Path, *, owned_dirs: tuple[str, ...] = (), exclude: tuple[str, ...] = ()) -> None:
    """Walk `stage` and write an RPM %files-compatible list to `path`.

    Files under one of `owned_dirs` are collapsed into a single recursive
    entry for that directory (the standard RPM idiom for a package-private
    tree, so `rpm -e` removes the whole thing, not just the files
    individually listed) - see this module's docstring. Everything else is
    listed file-by-file, since those live in directories shared with other
    packages (systemd, polkit, dbus, filesystem) that this package must not
    claim ownership of. `exclude` is for files the spec already declares
    explicitly (e.g. via %config(noreplace)), which would otherwise be
    listed twice.
    """
    lines: list[str] = []
    covered_owned_dirs: set[str] = set()
    for p in sorted(stage.rglob("*")):
        if p.is_dir():
            continue
        rel = "/" + p.relative_to(stage).as_posix()
        if rel in exclude:
            continue
        owned = next((d for d in owned_dirs if rel == d or rel.startswith(d + "/")), None)
        if owned:
            if owned not in covered_owned_dirs:
                lines.append(owned)
                covered_owned_dirs.add(owned)
            continue
        lines.append(rel)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_rpm(
    spec: Path,
    stage: Path,
    filelist: Path,
    version: str,
    *,
    target_arch: str | None = None,
    post_script: Path | None = None,
    postun_script: Path | None = None,
) -> Path:
    with tempfile.TemporaryDirectory(prefix="nc-rpm-topdir-") as topdir_s:
        topdir = Path(topdir_s)
        for sub in ("BUILD", "RPMS", "SOURCES", "SPECS", "SRPMS", "BUILDROOT"):
            (topdir / sub).mkdir(parents=True, exist_ok=True)

        defines = [
            "--define", f"_topdir {topdir}",
            "--define", f"_version {version}",
            "--define", f"_stage_dir {stage}",
            "--define", f"_filelist {filelist}",
        ]
        if post_script is not None:
            defines += ["--define", f"_post_script {post_script}"]
        if postun_script is not None:
            defines += ["--define", f"_postun_script {postun_script}"]

        cmd = ["rpmbuild", "-bb", *defines]
        if target_arch:
            cmd += ["--target", target_arch]
        cmd.append(str(spec))
        subprocess.run(cmd, check=True)  # nosec B603

        built = list(topdir.glob("RPMS/*/*.rpm"))
        if not built:
            raise SystemExit(f"rpmbuild produced no .rpm under {topdir}/RPMS")
        if len(built) > 1:
            raise SystemExit(f"rpmbuild produced more than one .rpm: {built}")

        DIST_DIR.mkdir(parents=True, exist_ok=True)
        dest = DIST_DIR / built[0].name
        shutil.copy2(built[0], dest)
        print(f"Built {dest}")
        return dest


def stage_client(ncclient_binary: Path, work_dir: Path) -> Path:
    stage = work_dir / "nebula-commander-client"
    bin_dir = stage / "usr" / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    dest_bin = bin_dir / "ncclient"
    shutil.copy2(ncclient_binary, dest_bin)
    dest_bin.chmod(0o755)
    return stage


def stage_service(work_dir: Path) -> Path:
    stage = work_dir / "nebula-commander-service"
    copy_tree(DEB_DIR / "service" / "payload", stage)

    (stage / "usr" / "lib" / "nebula-commander" / "ncclient-run.sh").chmod(0o755)
    (stage / "usr" / "lib" / "systemd" / "system" / "ncclient.service").chmod(0o644)
    (stage / "usr" / "lib" / "systemd" / "system" / "ncclient-update.service").chmod(0o644)
    (stage / "usr" / "lib" / "systemd" / "system" / "ncclient-update.timer").chmod(0o644)
    (stage / "etc" / "default" / "ncclient").chmod(0o644)
    (stage / "usr" / "share" / "polkit-1" / "rules.d" / "org.nixrtr.nebulacommander.rules").chmod(0o644)
    (stage / "usr" / "share" / "polkit-1" / "actions" / "org.beardedtek.NebulaCommander1.policy").chmod(0o644)
    (stage / "usr" / "share" / "dbus-1" / "system.d" / "org.beardedtek.NebulaCommander1.conf").chmod(0o644)
    (stage / "usr" / "lib" / "tmpfiles.d" / "ncclient.conf").chmod(0o644)
    return stage


def stage_desktop(work_dir: Path) -> Path:
    stage = work_dir / "nebula-commander-desktop"
    copy_tree(DEB_DIR / "desktop" / "payload", stage)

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
    ap = argparse.ArgumentParser(description="Build the nebula-commander-desktop .rpm")
    ap.add_argument("--version", help="Package version (default: git describe)")
    args = ap.parse_args()

    if shutil.which("rpmbuild") is None:
        print(
            "rpmbuild not found - install the 'rpm' package (Debian/Ubuntu can "
            "cross-build via `apt-get install rpm`; Fedora/RHEL/openSUSE: 'rpm-build').",
            file=sys.stderr,
        )
        return 1

    version = get_version(args.version)
    print(f"Building nebula-commander-desktop .rpm: version={version}")

    with tempfile.TemporaryDirectory(prefix="nc-rpm-") as tmp:
        work_dir = Path(tmp)
        stage = stage_desktop(work_dir)
        filelist = work_dir / "desktop.filelist"
        write_filelist(stage, filelist, owned_dirs=("/usr/share/nebula-commander-desktop",))
        build_rpm(
            HERE / "desktop.spec",
            stage,
            filelist,
            version,
            post_script=HERE / "desktop" / "post.sh",
            postun_script=HERE / "desktop" / "postun.sh",
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
