from importlib.metadata import PackageNotFoundError, version as pkg_version

import hal
from ntcore import NetworkTableInstance
from wpilib import RobotController
import wpilib.version

from pykit.logtable import LogTable

try:
    _PYKIT_VERSION = pkg_version("robotpy-pykit")
except PackageNotFoundError:
    _PYKIT_VERSION = "dev"


_RUNTIME_TYPE_NAMES = {
    hal.RuntimeType.SYSTEMCORE: "Systemcore",
    hal.RuntimeType.SIMULATION: "Simulation",
}


class LoggedSystemStats:
    """Logs SystemCore controller diagnostics, framework versions, and NT4 clients."""

    _last_nt_remote_ids: set[str] = set()
    _nt_clients_dirty: bool = True
    _nt_listener_handle: int | None = None

    @classmethod
    def _on_nt_connection(cls, _event) -> None:
        cls._nt_clients_dirty = True

    @classmethod
    def end(cls) -> None:
        """Removes the NetworkTables connection listener on shutdown."""
        if cls._nt_listener_handle is not None:
            NetworkTableInstance.get_default().remove_listener(cls._nt_listener_handle)
            cls._nt_listener_handle = None
            cls._nt_clients_dirty = True

    @classmethod
    def reset(cls) -> None:
        """Resets cached NetworkTables listener state for test isolation."""
        cls.end()
        cls._last_nt_remote_ids = set()
        cls._nt_clients_dirty = True

    @classmethod
    def _init_metadata(cls, table: LogTable) -> None:
        table.set_metadata(
            "BatteryVoltage", "detail", "Main input voltage measured by Systemcore."
        )
        table.set_metadata(
            "SystemActive",
            "detail",
            "Whether Systemcore's hardware outputs are enabled "
            "(robot enabled, not e-stopped, not browned out, watchdog active).",
        )
        table.set_metadata(
            "3v3Current",
            "detail",
            "Current drawn from Systemcore's regulated 3.3 V user rail.",
        )
        table.set_metadata(
            "CPU/Temperature", "detail", "Systemcore processor temperature."
        )
        table.set_metadata(
            "TeamNumber", "detail", "Configured FIRST team number on Systemcore."
        )
        table.set_metadata(
            "SerialNumber",
            "detail",
            "Hardware serial number of Systemcore (empty in simulation).",
        )
        table.set_metadata(
            "RuntimeType",
            "detail",
            'HAL runtime environment ("Systemcore" or "Simulation").',
        )
        table.set_metadata(
            "CommsDisableCount",
            "detail",
            "Cumulative number of times outputs were disabled due to Driver Station communication loss.",
        )
        table.set_metadata(
            "EpochTimeValid",
            "detail",
            "Whether EpochTime is synchronized to a valid date/time (used by WPILOGWriter for log filenames).",
        )
        table.set_metadata(
            "Faults/Brownout",
            "detail",
            "Whether input voltage is currently below Systemcore's brownout threshold.",
        )
        table.set_metadata(
            "Versions/WPILib",
            "detail",
            "WPILib version compiled into the robot program.",
        )
        table.set_metadata(
            "Versions/PyKit",
            "detail",
            "PyKit version compiled into the robot program.",
        )

    @classmethod
    def save_to_table(cls, table: LogTable) -> None:
        """Saves SystemCore and NetworkTables diagnostic metrics into `table`."""
        if table.get_metadata("BatteryVoltage") is None:
            cls._init_metadata(table)
        table.put(
            "BatteryVoltage", float(RobotController.get_battery_voltage()), unit="volts"
        )
        table.put("SystemActive", bool(RobotController.is_sys_active()))
        table.put("3v3Current", float(RobotController.get_current_3v3()), unit="amps")
        table.put(
            "CPU/Temperature", float(RobotController.get_cpu_temp()), unit="celsius"
        )

        table.put("TeamNumber", RobotController.get_team_number())
        table.put("SerialNumber", RobotController.get_serial_number())
        table.put(
            "RuntimeType",
            _RUNTIME_TYPE_NAMES.get(hal.get_runtime_type(), "Unknown"),
        )
        table.put("CommsDisableCount", RobotController.get_comms_disable_count())
        table.put("EpochTimeValid", bool(RobotController.is_system_time_valid()))
        table.put("Faults/Brownout", hal.get_browned_out()[0] != 0)

        table.put("Versions/WPILib", wpilib.version.version)
        table.put("Versions/PyKit", _PYKIT_VERSION)

        inst = NetworkTableInstance.get_default()
        if cls._nt_listener_handle is None:
            cls._nt_listener_handle = inst.add_connection_listener(
                True, cls._on_nt_connection
            )
            cls._nt_clients_dirty = True

        if cls._nt_clients_dirty:
            cls._nt_clients_dirty = False
            nt_clients_table = table.get_subtable("NTClients")
            nt_connections = inst.get_connections()

            nt_remote_ids: set[str] = set()
            for conn in nt_connections:
                cls._last_nt_remote_ids.discard(conn.remote_id)
                nt_remote_ids.add(conn.remote_id)

                client_table = nt_clients_table.get_subtable(conn.remote_id)
                if client_table.get_metadata("Connected") is None:
                    client_table.set_metadata(
                        "Connected",
                        "detail",
                        "Whether this NetworkTables client is currently connected.",
                    )
                    client_table.set_metadata(
                        "IPAddress",
                        "detail",
                        "IP address of this NetworkTables client.",
                    )
                    client_table.set_metadata(
                        "RemotePort",
                        "detail",
                        "TCP port number of this NetworkTables client.",
                    )
                    client_table.set_metadata(
                        "ProtocolVersion",
                        "detail",
                        "NetworkTables protocol version used by this client.",
                    )
                client_table.put("Connected", True)
                client_table.put("IPAddress", conn.remote_ip)
                client_table.put("RemotePort", conn.remote_port)
                client_table.put("ProtocolVersion", conn.protocol_version)

            for remote_id in cls._last_nt_remote_ids:
                nt_clients_table.put(remote_id + "/Connected", False)

            cls._last_nt_remote_ids = nt_remote_ids
