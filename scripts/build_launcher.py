#!/usr/bin/env python3
"""Build cleanyourtv's launcher from the pinned source and sign it with this project's own key.

    python scripts/build_launcher.py

Needs Java 17, the Android SDK (build-tools and platform 34) and ANDROID_HOME. The result goes to
src/tvmanager/data/, where the app looks for it. Commit it only when it is signed with the project's own key.

Android only updates an app when the new version is signed with the same key. The key is made on first use, in
a folder outside this repository. Back that folder up: without it, no TV that has this launcher can be updated.
Set TVMANAGER_SIGNING to use another folder.
"""

import hashlib
import io
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "vendor" / "cleanyourtv"
WORK = ROOT / "build" / "launcher-source"
DATA = ROOT / "src" / "tvmanager" / "data"


def signing_folder() -> Path:
    if os.environ.get("TVMANAGER_SIGNING"):
        return Path(os.environ["TVMANAGER_SIGNING"])
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "TV Home Manager Signing Key"
    return Path.home() / ".tv-home-manager-signing-key"


def run(*command, **options) -> str:
    return subprocess.run(
        [str(part) for part in command], check=True, stdout=subprocess.PIPE, text=True, **options
    ).stdout


def signing_key() -> tuple[Path, Path]:
    folder = signing_folder()
    key, password = folder / "launcher.p12", folder / "password.txt"
    if key.exists() != password.exists():
        sys.exit(f"The signing key or its password is missing from {folder}. Restore the folder from your backup.")
    if not key.exists():
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        password.touch(mode=0o600)
        password.write_text(secrets.token_urlsafe(32))
        try:
            run("keytool", "-genkeypair", "-keystore", key, "-storetype", "PKCS12", "-storepass:file", password,
                "-alias", "launcher", "-keyalg", "RSA", "-keysize", "4096", "-validity", "18250",
                "-dname", "CN=TV Home Manager")  # fmt: skip
        except BaseException:
            key.unlink(missing_ok=True)
            password.unlink(missing_ok=True)
            raise
        key.chmod(0o600)
        print(f"Made a new signing key. Back up this folder: {folder}")
    return key, password


def main() -> None:
    sdk = Path(os.environ.get("ANDROID_HOME") or sys.exit("Set ANDROID_HOME to your Android SDK."))
    tools = max((sdk / "build-tools").iterdir(), key=lambda path: [int(n) for n in re.findall(r"\d+", path.name)])
    suffix = ".bat" if os.name == "nt" else ""

    shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir(parents=True)
    # From the commit, not the folder, so local edits can't end up in the launcher.
    archive = subprocess.run(["git", "-C", str(SOURCE), "archive", "HEAD", "launcher"], check=True, capture_output=True)
    with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as files:
        files.extractall(WORK, filter="data") if hasattr(tarfile, "data_filter") else files.extractall(WORK)  # noqa: S202
    project = WORK / "launcher"
    run(
        project / f"gradlew{'.bat' if os.name == 'nt' else ''}", "assembleRelease", "-q", "--console=plain", cwd=project
    )

    key, password = signing_key()
    apk = DATA / "launcher.apk"
    run(tools / f"apksigner{suffix}", "sign", "--ks", key, "--ks-pass", f"file:{password}", "--v4-signing-enabled",
        "false", "--out", apk, project / "app/build/outputs/apk/release/app-release.apk")  # fmt: skip
    signed_by = run(tools / f"apksigner{suffix}", "verify", "--print-certs", apk)
    badging = run(tools / "aapt2", "dump", "badging", apk)
    package, code, name = re.search(r"name='([^']+)' versionCode='(\d+)' versionName='([^']+)'", badging).groups()
    if package != "com.gathin.tvhome":
        sys.exit(f"Built the wrong app: {package}")
    about = {
        "version": name,
        "version_code": int(code),
        "min_sdk": int(re.search(r"(?:minSdkVersion|sdkVersion):'(\d+)'", badging)[1]),
        "sha256": hashlib.sha256(apk.read_bytes()).hexdigest(),
        "signed_by": re.search(r"certificate SHA-256 digest: ([0-9a-f]{64})", signed_by)[1],
        "source": run("git", "-C", SOURCE, "rev-parse", "HEAD").strip(),
    }
    (DATA / "launcher.json").write_text(json.dumps(about, indent=2) + "\n", "utf-8")
    print(json.dumps(about, indent=2))


if __name__ == "__main__":
    main()
