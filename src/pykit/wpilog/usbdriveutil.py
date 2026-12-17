import os
from pathlib import Path
from typing import Optional

from wpilib import RobotBase

_USB_DRIVE_PREFIXES = ("/U", "/V", "/W", "/X", "/Y", "/Z")


class USBDriveUtil:
    """Helpers for SystemCore USB drive detection and path normalization."""

    @staticmethod
    def get_usb_drive_prefix(path: Optional[str]) -> Optional[str]:
        """Returns the uppercase USB drive prefix (`/U`..`/Z`) on real hardware, else None."""
        if RobotBase.is_real() and path is not None:
            upper_path = path.upper()
            for prefix in _USB_DRIVE_PREFIXES:
                if upper_path == prefix or upper_path.startswith(prefix + "/"):
                    return prefix
        return None

    @staticmethod
    def normalize_usb_path(path: str) -> str:
        """Normalizes `/u/...` symlinks to uppercase `/U/...` on SystemCore."""
        prefix = USBDriveUtil.get_usb_drive_prefix(path)
        if prefix is not None:
            return prefix + path[len(prefix) :]
        return path

    @staticmethod
    def is_usb_mounted(prefix: str) -> bool:
        """Returns True if `prefix` is a writable mounted filesystem in `/proc/mounts`."""
        if not os.path.isdir(prefix) or not os.access(prefix, os.W_OK):
            return False
        try:
            with Path("/proc/mounts").open(encoding="utf-8") as f:
                for line in f:
                    parts = line.split()
                    if len(parts) >= 2 and parts[1].lower() == prefix.lower():
                        return True
        except OSError:
            return False
        return False
