import json
import socket
import struct
import threading
import urllib.error
import urllib.request

from wpilib import Notifier, RobotBase

from pykit.logtable import LogTable


def _get_status_url() -> str | None:
    """Resolves the VH-109 radio status URL from a 10.x.y.* interface without team config."""
    try:
        import fcntl  # pylint: disable=import-outside-toplevel
    except ImportError:
        return None
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            ifaces = sorted(
                (name for _, name in socket.if_nameindex() if name != "lo"),
                key=lambda name: (name != "eth0", name),
            )
            for iface_name in ifaces:
                try:
                    packed = fcntl.ioctl(
                        sock.fileno(),
                        0x8915,  # SIOCGIFADDR
                        struct.pack("256s", iface_name[:15].encode("utf-8")),
                    )
                    ip_bytes = packed[20:24]
                except OSError:
                    continue
                b0, b1, b2, _ = ip_bytes
                if b0 == 10 and b2 < 100 and (b1 > 0 or b2 > 0):
                    team_number = b1 * 100 + b2
                    return (
                        f"http://10.{team_number // 100}.{team_number % 100}.1/status"
                    )
        finally:
            sock.close()
    except OSError:
        pass
    return None


class RadioLogger:
    """Periodically polls the robot radio status endpoint on real hardware."""

    _request_period_secs: float = 5.0
    _timeout_secs: float = 0.5

    _notifier: Notifier | None = None
    _status_url: str | None = None
    _lock = threading.Lock()
    _is_connected: bool = False
    _status_json: str = ""

    @classmethod
    def _poll(cls) -> None:
        with cls._lock:
            status_url = cls._status_url
        if status_url is None:
            status_url = _get_status_url()
            if status_url is None:
                return
            with cls._lock:
                if cls._status_url is None:
                    cls._status_url = status_url
                else:
                    status_url = cls._status_url

        response_str = ""
        try:
            with urllib.request.urlopen(status_url, timeout=cls._timeout_secs) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                response_str = json.dumps(json.loads(raw), separators=(",", ":"))
        except (urllib.error.URLError, OSError, TimeoutError, ValueError):
            pass

        with cls._lock:
            cls._is_connected = len(response_str) > 0
            cls._status_json = response_str

    @classmethod
    def start(cls) -> None:
        """Starts the 5s background notifier polling radio status."""
        if cls._notifier is None:
            cls._notifier = Notifier(cls._poll)
            cls._notifier.set_name("PyKit_RadioLogger")
            cls._notifier.start_periodic(cls._request_period_secs)

    @classmethod
    def end(cls) -> None:
        """Stops the radio polling notifier if running and resets cached state."""
        if cls._notifier is not None:
            cls._notifier.stop()
            cls._notifier = None
        with cls._lock:
            cls._status_url = None
            cls._is_connected = False
            cls._status_json = ""

    @classmethod
    def periodic(cls, table: LogTable) -> None:
        """Records latest radio connectivity and JSON status into `table`."""
        if cls._notifier is None and RobotBase.is_real():
            cls.start()

        if table.get_metadata("Connected") is None:
            table.set_metadata(
                "Connected",
                "detail",
                "Whether the VH-109 robot radio responded to the most recent HTTP status poll (~every 5 seconds).",
            )
            table.set_metadata(
                "Status",
                "detail",
                "Raw JSON status payload returned by the VH-109 robot radio "
                "(connection state, link quality, bandwidth, etc.).",
            )

        with cls._lock:
            table.put("Connected", cls._is_connected)
            table.put("Status", cls._status_json, type_str="json")
