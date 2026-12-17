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
    def save_to_table(cls, table: LogTable) -> None:
        """Saves SystemCore and NetworkTables diagnostic metrics into `table`."""
        table.put(
            "BatteryVoltage", float(RobotController.get_battery_voltage()), unit="volts"
        )
        table.put(
            "InputVoltage", float(RobotController.get_input_voltage()), unit="volts"
        )
        table.put("3v3Voltage", float(RobotController.get_voltage_3v3()), unit="volts")
        table.put("3v3Current", float(RobotController.get_current_3v3()), unit="amps")
        table.put("3v3Enabled", bool(RobotController.get_enabled_3v3()))
        table.put("3v3FaultCount", int(RobotController.get_fault_count_3v3()))
        table.put(
            "CPU/Temperature", float(RobotController.get_cpu_temp()), unit="celsius"
        )

        table.put("SerialNumber", RobotController.get_serial_number())
        table.put("Comments", RobotController.get_comments())
        table.put("TeamNumber", RobotController.get_team_number())

        epoch_valid = bool(RobotController.is_system_time_valid())
        table.put("EpochTimeValid", epoch_valid)
        table.put("SystemTimeValid", epoch_valid)

        table.put("Faults/Brownout", hal.get_browned_out()[0] != 0)
        table.put("SystemActive", hal.get_system_active()[0] != 0)
        table.put("RSLState", hal.get_rsl_state()[0] != 0)
        table.put("CommsDisabledCount", hal.get_comms_disable_count()[0])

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
                client_table.put("Connected", True)
                client_table.put("IPAddress", conn.remote_ip)
                client_table.put("RemotePort", conn.remote_port)
                client_table.put("ProtocolVersion", conn.protocol_version)

            for remote_id in cls._last_nt_remote_ids:
                nt_clients_table.put(remote_id + "/Connected", False)

            cls._last_nt_remote_ids = nt_remote_ids
