"""Answers "which computer am I on?".

Standard library only, so it also runs on its own, before any setup:

    uv run --no-project server/app/machine.py
"""

import os
import platform
import socket
import subprocess
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class MachineInfo:
    name: str
    os: str
    arch: str
    hostname: str
    lan_ip: str

    def as_dict(self) -> dict:
        return asdict(self)


def _mac_model() -> str:
    try:
        output = subprocess.run(
            ["system_profiler", "SPHardwareDataType"],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return "Mac"
    for line in output.splitlines():
        key, _, value = line.strip().partition(":")
        if key == "Model Name" and value.strip():
            return value.strip()
    return "Mac"


def detect_name(override: str = "") -> str:
    """The override wins, otherwise "Windows PC", "MacBook Pro" and so on."""
    if override.strip():
        return override.strip()
    system = platform.system()
    if system == "Windows":
        return "Windows PC"
    if system == "Darwin":
        return _mac_model()
    return system or "Unknown machine"


def _os_description() -> str:
    system = platform.system()
    if system == "Darwin":
        return f"macOS {platform.mac_ver()[0]}"
    if system == "Windows":
        # platform.release() reports "10" on some Windows 11 Python builds.
        build = platform.version()
        major = "11" if int(build.split(".")[-1]) >= 22000 else platform.release()
        return f"Windows {major} ({build})"
    return f"{system} {platform.release()}"


def lan_ip() -> str:
    """Address of the interface that carries the default route, or "".

    Connecting a UDP socket sends no packets. It only asks the OS which local
    address it would use.
    """
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("192.0.2.1", 9))
            return sock.getsockname()[0]
    except OSError:
        return ""


def describe(name_override: str = "") -> MachineInfo:
    return MachineInfo(
        name=detect_name(name_override),
        os=_os_description(),
        arch=platform.machine(),
        hostname=socket.gethostname(),
        lan_ip=lan_ip(),
    )


def format_banner(info: MachineInfo) -> str:
    return "\n".join(
        [
            f"MACHINE : {info.name}",
            f"OS      : {info.os} ({info.arch})",
            f"Host    : {info.hostname}",
            f"LAN IP  : {info.lan_ip or 'not connected'}",
        ]
    )


if __name__ == "__main__":
    print(format_banner(describe(os.environ.get("APP_MACHINE_NAME", ""))))
