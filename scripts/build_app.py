#!/usr/bin/env python3
"""Build the app people download, for the system this runs on, and test the result.

    python -m pip install --require-hashes -r requirements-build.lock
    python scripts/build_app.py

Puts a zip (Mac) or an installer (Windows, needs Inno Setup 6) in dist/release/. The test opens the packaged app with
a simulated TV and fails if any part is missing.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import sysconfig
import tempfile
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RELEASE = ROOT / "dist" / "release"
NAME = "TV Home Manager"
VERSION = re.search(r'__version__ = "([^"]+)"', (ROOT / "src/tvmanager/__init__.py").read_text("utf-8"))[1]
# Packages that name their licence but don't include its text.
MIT_WITHOUT_TEXT = {
    "proxy-tools": "Copyright (c) Jonathan Tushman",
    "pyobjc-core": "Copyright (c) Ronald Oussoren and the PyObjC contributors",
    "pyobjc-framework-security": "Copyright (c) Ronald Oussoren and the PyObjC contributors",
    "pyobjc-framework-uniformtypeidentifiers": "Copyright (c) Ronald Oussoren and the PyObjC contributors",
}


def _package_licence(name: str) -> str:
    package = metadata.distribution(name)
    texts = [
        package.locate_file(file).read_text("utf-8", "replace")
        for file in package.files or []
        if ".dist-info" in str(file) and re.match(r"(LICEN[CS]E|COPYING|NOTICE)", file.name, re.I)
    ]
    if not texts:
        if name not in MIT_WITHOUT_TEXT:
            sys.exit(f"{name} has no licence text. Find out why before releasing it.")
        mit = (ROOT / "LICENSE").read_text("utf-8")
        texts = [re.sub(r"Copyright \(c\).*", MIT_WITHOUT_TEXT[name], mit, count=1)]
    return "\n\n".join(texts)


def write_licences() -> None:
    vendor = ROOT / "vendor/cleanyourtv"
    python = [Path(sysconfig.get_path("stdlib")) / "LICENSE.txt", Path(sys.base_prefix) / "LICENSE.txt"]
    parts = {
        "TV Home Manager": (ROOT / "LICENSE").read_text("utf-8"),
        "Third-party notices": (ROOT / "THIRD_PARTY_NOTICES.md").read_text("utf-8"),
        "Outfit typeface": (ROOT / "src/tvmanager/ui/OUTFIT-LICENSE-OFL.txt").read_text("utf-8"),
        "In the launcher: Outfit typeface": (vendor / "launcher/FONT-LICENSE-OFL.txt").read_text("utf-8"),
        "In the launcher: Fluent Emoji": (vendor / "launcher/ICONS-LICENSE-FLUENT-EMOJI.txt").read_text("utf-8"),
        "In the launcher: AndroidX, by The Android Open Source Project (Apache-2.0)": metadata.distribution(
            "cryptography"
        )
        .locate_file(f"cryptography-{metadata.version('cryptography')}.dist-info/licenses/LICENSE.APACHE")
        .read_text("utf-8"),
        f"Python {sys.version.split()[0]}": next(p for p in python if p.is_file()).read_text("utf-8", "replace"),
        "PyInstaller": _package_licence("pyinstaller"),
    }
    if sys.platform == "win32":
        parts["Microsoft Edge WebView2"] = (ROOT / "packaging/WEBVIEW2-LICENSE.txt").read_text("utf-8")
    for name in re.findall(r"^([a-z0-9-]+)==", (ROOT / "requirements.lock").read_text("utf-8"), re.M):
        try:
            version = metadata.version(name)
        except metadata.PackageNotFoundError:
            continue  # for the other system
        parts[f"{name} {version}"] = _package_licence(name)
    for file in sorted((vendor / "themes").glob("*/CREDITS.md")):
        parts[f"Home screen pictures: {file.parent.name}"] = file.read_text("utf-8")
    line = "=" * 78
    text = "\n\n".join(f"{line}\n{title}\n{line}\n\n{body.strip()}" for title, body in parts.items())
    (ROOT / "build").mkdir(exist_ok=True)
    (ROOT / "build/LICENCES.txt").write_text(text + "\n", "utf-8")


def self_test(program: Path) -> None:
    with tempfile.TemporaryDirectory() as folder:
        result = Path(folder) / "result.json"
        environment = os.environ | {"TVMANAGER_HOME": str(Path(folder) / "home")}
        subprocess.run([str(program), "--self-test", str(result)], env=environment, timeout=180, check=False)
        found = json.loads(result.read_text("utf-8")) if result.exists() else {"failures": ["it didn't start"]}
    if found["failures"]:
        sys.exit(f"The packaged app failed its test: {found['failures']}")
    print("The packaged app passed its test.")


def main() -> None:
    write_licences()
    shutil.rmtree(ROOT / "dist", ignore_errors=True)
    RELEASE.mkdir(parents=True)
    subprocess.run(
        [sys.executable, "-m", "PyInstaller", "--noconfirm", "--log-level", "WARN", "--distpath", str(ROOT / "dist"),
         "--workpath", str(ROOT / "build/pyinstaller"), str(ROOT / "packaging/tv-home-manager.spec")],
        check=True,
    )  # fmt: skip
    if sys.platform == "darwin":
        app = ROOT / "dist" / f"{NAME}.app"
        subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)], check=True)
        machine = "apple-silicon" if os.uname().machine == "arm64" else "intel"
        zipped = RELEASE / f"TV-Home-Manager-{VERSION}-mac-{machine}.zip"
        subprocess.run(["ditto", "-c", "-k", "--sequesterRsrc", "--keepParent", str(app), str(zipped)], check=True)
        with tempfile.TemporaryDirectory() as folder:  # test what people get, not the folder it came from
            subprocess.run(["ditto", "-x", "-k", str(zipped), folder], check=True)
            self_test(Path(folder) / app.name / "Contents/MacOS" / NAME)
    elif sys.platform == "win32":
        inno = shutil.which("iscc") or str(Path(os.environ["ProgramFiles(x86)"]) / "Inno Setup 6/ISCC.exe")
        subprocess.run(
            [inno, "/Qp", f"/DVersion={VERSION}", f"/DSource={ROOT / 'dist' / NAME}", f"/DOutput={RELEASE}",
             str(ROOT / "packaging/installer.iss")],
            check=True,
        )  # fmt: skip
        setup = next(RELEASE.glob("*.exe"))
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / NAME
            subprocess.run([str(setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", f"/DIR={target}"], check=True, timeout=180)
            self_test(target / f"{NAME}.exe")
            subprocess.run([str(target / "unins000.exe"), "/VERYSILENT", "/SUPPRESSMSGBOXES"], check=True, timeout=120)
    else:
        self_test(ROOT / "dist" / NAME / NAME)
    for file in RELEASE.iterdir():
        print(f"{file.name}: {file.stat().st_size / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
