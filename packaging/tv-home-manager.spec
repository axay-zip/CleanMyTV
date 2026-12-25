# PyInstaller recipe. Use scripts/build_app.py, which prepares the licences and tests the result.
import re
import sys
from pathlib import Path

root = Path(SPECPATH).parent
version = re.search(r'__version__ = "([^"]+)"', (root / "src/tvmanager/__init__.py").read_text("utf-8"))[1]
themes = root / "vendor/cleanyourtv/themes"

analysis = Analysis(
    [str(root / "packaging/start.py")],
    pathex=[str(root / "src")],
    datas=[
        (str(root / "src/tvmanager/ui"), "tvmanager/ui"),
        (str(root / "src/tvmanager/data"), "tvmanager/data"),
        (str(root / "build/LICENCES.txt"), "tvmanager/data"),
        (str(themes), "vendor/cleanyourtv/themes"),
    ],
    excludes=["tkinter", "pytest", "setuptools", "pip", "PIL", "numpy"],
)
exe = EXE(
    PYZ(analysis.pure),
    analysis.scripts,
    exclude_binaries=True,
    name="TV Home Manager",
    icon=str(root / "packaging" / ("icon.icns" if sys.platform == "darwin" else "icon.ico")),
    console=False,
    upx=False,
)
files = COLLECT(exe, analysis.binaries, analysis.datas, name="TV Home Manager", upx=False)
if sys.platform == "darwin":
    number = version.split("-")[0]
    BUNDLE(
        files,
        name="TV Home Manager.app",
        icon=str(root / "packaging/icon.icns"),
        bundle_identifier="io.github.axay-zip.tv-home-manager",
        version=number,
        info_plist={
            "CFBundleVersion": number,
            "LSMinimumSystemVersion": "12.0",
            "NSHighResolutionCapable": True,
            "NSLocalNetworkUsageDescription": "TV Home Manager connects to the TV address you type in.",
            "NSHumanReadableCopyright": "MIT licence. Not made or endorsed by cleanyourtv, Google or any TV maker.",
        },
    )
