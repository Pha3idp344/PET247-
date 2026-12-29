"""Fixed, user-initiated launchers for the supplied Windows driver and tracker tool.

Nothing is downloaded, installed or run in the background. Every action has an
allow-listed name and a fixed path inside the Pet247 folder.
"""
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DRIVER_INF = ROOT / "drivers" / "unisoc-4g" / "sprdvcom.inf"
DRIVER_INSTALLER = ROOT / "Install 4G USB driver.bat"
DRIVER_PACK = ROOT / "device_tools" / "DriversForWin10" / "DriverSetup.exe"
CONFIG_DIR = ROOT / "device_tools" / "TrackerConfig"
CONFIG_EXE = CONFIG_DIR / "三基同创配置工具_v6.9.exe"


def catalog():
    """What this copy contains. Paths stay on the laptop and are not exposed."""
    return {
        "windows": os.name == "nt",
        "driver": DRIVER_INF.is_file() and DRIVER_INSTALLER.is_file(),
        "driver_pack": DRIVER_PACK.is_file(),
        "config": CONFIG_EXE.is_file(),
    }


def launch(name):
    """Open one visible Windows action after the user presses its button."""
    if os.name != "nt":
        raise ValueError("These helper programs run on Windows 10 or 11.")
    if name == "driver":
        if not DRIVER_INSTALLER.is_file():
            raise ValueError("The driver installer is missing from this copy.")
        os.startfile(str(DRIVER_INSTALLER))  # noqa: S606 - fixed local batch file
        return "The driver installer opened. Accept the Windows permission prompt, then reconnect the tracker."
    if name == "config":
        if not CONFIG_EXE.is_file():
            raise ValueError("The manufacturer configuration tool is missing from this copy.")
        subprocess.Popen([str(CONFIG_EXE)], cwd=str(CONFIG_DIR))
        return "The manufacturer tool opened. Close Pet247's USB port before using the same COM port there."
    if name == "drivers":
        folder = DRIVER_PACK.parent if DRIVER_PACK.is_file() else DRIVER_INF.parent
        if not folder.is_dir():
            raise ValueError("The driver folder is missing from this copy.")
        os.startfile(str(folder))  # noqa: S606 - fixed local folder
        return "The supplied driver folder opened."
    raise ValueError("Unknown hardware tool.")
