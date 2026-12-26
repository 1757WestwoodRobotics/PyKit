from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version as pkg_version

import hal
from ntcore import (
    DoubleArraySubscriber,
    DoubleSubscriber,
    IntegerSubscriber,
    NetworkTable,
    NetworkTableInstance,
    StringSubscriber,
    StructArraySubscriber,
    StructSubscriber,
)
from wpilib import CANBusMode, CANPort, OnboardIMU, RobotController, SystemServer
import wpilib.version
import wpiutil
import wpiutil.wpistruct

from pykit.logtable import LogTable

try:
    _PYKIT_VERSION = pkg_version("robotpy-pykit")
except PackageNotFoundError:
    _PYKIT_VERSION = "dev"


_NUM_CAN_BUSES = 5
_CAN_PORTS = (
    CANPort.CAN_S0,
    CANPort.CAN_S1,
    CANPort.CAN_S2,
    CANPort.CAN_S3,
    CANPort.CAN_S4,
)

_RUNTIME_TYPE_NAMES = {
    hal.RuntimeType.SYSTEMCORE: "Systemcore",
    hal.RuntimeType.SIMULATION: "Simulation",
}

_CAN_MODE_NAMES = {
    CANBusMode.CLASSIC: "Classic",
    CANBusMode.FD_5M: "FD_5M",
    CANBusMode.OTHER: "Other",
    CANBusMode.UNKNOWN: "Unknown",
}

_EMMC_PRE_EOL_NAMES = {
    1: "Normal",
    2: "Warning",
    3: "Urgent",
}


@wpiutil.wpistruct.make_wpistruct(name="IOFaults")
@dataclass
class _IOFaults:
    brownout: bool = False
    io: bool = False
    rsl: bool = False
    usb: bool = False
    display: bool = False
    imu: bool = False
    brownoutCount: int = 0
    ioCount: int = 0
    rslCount: int = 0
    usbCount: int = 0
    displayCount: int = 0
    imuCount: int = 0


@wpiutil.wpistruct.make_wpistruct(name="CanBusInfoEntry")
@dataclass
class _CanBusInfoEntry:
    nominalMbps: float = 0.0
    dataMbps: float = 0.0
    samplePoint: float = 0.0
    dataSamplePoint: float = 0.0
    fd: bool = False
    avail: bool = False
    up: bool = False


def _format_emmc_wear(lifetime: int) -> str:
    if 1 <= lifetime <= 10:
        return f"{(lifetime - 1) * 10}-{lifetime * 10}%"
    if lifetime == 11:
        return ">100%"
    return "Unknown"


def _format_emmc_spare_block_health(pre_eol: int) -> str:
    return _EMMC_PRE_EOL_NAMES.get(pre_eol, "Unknown")


def _log_network_direction_status(table: LogTable, values: list[float]) -> None:
    if len(values) < 10:
        values = list(values) + [0.0] * (10 - len(values))
    rx = table.get_subtable("RX")
    rx.put("Bandwidth", float(values[8] * 1.0e-3), unit="megabits per second")
    rx.put("Kilobytes", float(values[0] / 1024.0), unit="kilobytes")
    rx.put("Dropped", int(values[6]))
    rx.put("Errors", int(values[4]))
    rx.put("Packets", int(values[2]))

    tx = table.get_subtable("TX")
    tx.put("Bandwidth", float(values[9] * 1.0e-3), unit="megabits per second")
    tx.put("Kilobytes", float(values[1] / 1024.0), unit="kilobytes")
    tx.put("Dropped", int(values[7]))
    tx.put("Errors", int(values[5]))
    tx.put("Packets", int(values[3]))


def _log_vector3(table: LogTable, x: float, y: float, z: float, unit: str) -> None:
    table.put("X", float(x), unit=unit)
    table.put("Y", float(y), unit=unit)
    table.put("Z", float(z), unit=unit)


def _init_network_metadata(table: LogTable) -> None:
    rx = table.get_subtable("RX")
    rx.set_metadata(
        "Bandwidth", "detail", "Current receive throughput on this interface."
    )
    rx.set_metadata(
        "Kilobytes", "detail", "Cumulative data received on this interface since boot."
    )
    rx.set_metadata(
        "Packets",
        "detail",
        "Cumulative packets/frames received on this interface since boot.",
    )
    rx.set_metadata(
        "Errors", "detail", "Cumulative receive errors on this interface since boot."
    )
    rx.set_metadata(
        "Dropped",
        "detail",
        "Cumulative received packets/frames dropped due to full buffers or driver congestion.",
    )

    tx = table.get_subtable("TX")
    tx.set_metadata(
        "Bandwidth", "detail", "Current transmit throughput on this interface."
    )
    tx.set_metadata(
        "Kilobytes",
        "detail",
        "Cumulative data transmitted on this interface since boot.",
    )
    tx.set_metadata(
        "Packets",
        "detail",
        "Cumulative packets/frames transmitted on this interface since boot.",
    )
    tx.set_metadata(
        "Errors", "detail", "Cumulative transmit errors on this interface since boot."
    )
    tx.set_metadata(
        "Dropped",
        "detail",
        "Cumulative transmitted packets/frames dropped due to full buffers or driver congestion.",
    )


def _init_can_metadata(table: LogTable) -> None:
    table.set_metadata("Utilization", "detail", "Estimated CAN bus load.")
    table.set_metadata(
        "Framerate",
        "detail",
        "Current CAN frame rate on this bus (frames per second).",
    )
    table.set_metadata(
        "MaxBandwidth", "detail", "Configured maximum bitrate of this CAN bus."
    )
    table.set_metadata(
        "FD",
        "detail",
        "Whether this CAN bus is operating in CAN FD mode (true) or standard CAN 2.0 (false).",
    )
    table.set_metadata(
        "Available",
        "detail",
        "Whether this CAN hardware interface is available to the system.",
    )
    table.set_metadata(
        "InterfaceUp",
        "detail",
        "Whether this CAN interface is currently up and active (false if bus-off or brought down).",
    )
    table.set_metadata(
        "Mode",
        "detail",
        'Configured CAN bus mode ("Classic", "FD_5M", "Other", or "Unknown").',
    )
    table.set_metadata(
        "Owner",
        "detail",
        "Name of the device or vendor library currently owning this CAN bus (empty if unowned).",
    )


class LoggedSystemStats:
    """Logs SystemCore controller diagnostics, framework versions, and NT4 clients."""

    _last_nt_remote_ids: set[str] = set()
    _nt_clients_dirty: bool = True
    _nt_listener_handle: int | None = None

    _nt_sys_instance: NetworkTableInstance | None = None
    _nt_sys_table: NetworkTable | None = None
    _nt_diagnostics_table: NetworkTable | None = None
    _nt_canbus_table: NetworkTable | None = None

    _fault_data_sub: StructSubscriber | None = None
    _fault_canbus_down_sub: IntegerSubscriber | None = None
    _fault_canbus_unavail_sub: IntegerSubscriber | None = None
    _fault_emmc_sub: IntegerSubscriber | None = None
    _fault_undervoltage_sub: IntegerSubscriber | None = None
    _fault_undervoltage_sticky_sub: IntegerSubscriber | None = None
    _fault_count_canbus_down_sub: IntegerSubscriber | None = None
    _fault_count_canbus_unavail_sub: IntegerSubscriber | None = None

    _network_ethernet_sub: DoubleArraySubscriber | None = None
    _network_wifi_sub: DoubleArraySubscriber | None = None
    _network_usb0_sub: DoubleArraySubscriber | None = None
    _network_usb1_sub: DoubleArraySubscriber | None = None
    _network_can_subs: list[DoubleArraySubscriber] = []
    _network_can_owner_subs: list[StringSubscriber] = []
    _network_can_info_sub: StructArraySubscriber | None = None
    _network_can_util_sub: DoubleArraySubscriber | None = None
    _network_can_fps_sub: DoubleArraySubscriber | None = None

    _os_hash_sub: StringSubscriber | None = None
    _os_slot_sub: StringSubscriber | None = None
    _os_version_sub: StringSubscriber | None = None

    _memory_usage_bytes_sub: IntegerSubscriber | None = None
    _memory_total_bytes_sub: IntegerSubscriber | None = None
    _memory_percent_sub: DoubleSubscriber | None = None

    _storage_usage_bytes_sub: IntegerSubscriber | None = None
    _storage_total_bytes_sub: IntegerSubscriber | None = None
    _storage_percent_sub: DoubleSubscriber | None = None

    _emmc_status_sub: StringSubscriber | None = None
    _emmc_lifetime_a_sub: IntegerSubscriber | None = None
    _emmc_lifetime_b_sub: IntegerSubscriber | None = None
    _emmc_pre_eol_sub: IntegerSubscriber | None = None

    _imu_flat: OnboardIMU | None = None
    _imu_landscape: OnboardIMU | None = None
    _imu_portrait: OnboardIMU | None = None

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
        """Resets cached NetworkTables listener and SystemServer state for test isolation."""
        cls.end()
        cls._last_nt_remote_ids = set()
        cls._nt_clients_dirty = True
        cls._nt_sys_instance = None
        cls._network_can_subs = []
        cls._network_can_owner_subs = []
        cls._imu_flat = None
        cls._imu_landscape = None
        cls._imu_portrait = None

    @classmethod
    def _init_sys_server(cls) -> None:
        cls._nt_sys_instance = SystemServer.get_system_server()
        cls._nt_sys_table = cls._nt_sys_instance.get_table("sys")
        cls._nt_diagnostics_table = cls._nt_sys_instance.get_table("diagnostics")
        cls._nt_canbus_table = cls._nt_sys_instance.get_table("canbus")

        faults_table = cls._nt_sys_table.get_sub_table("faults")
        cls._fault_data_sub = faults_table.get_struct_topic(
            "data", _IOFaults
        ).subscribe(_IOFaults())
        cls._fault_canbus_down_sub = faults_table.get_integer_topic(
            "canbus_down"
        ).subscribe(0)
        cls._fault_canbus_unavail_sub = faults_table.get_integer_topic(
            "canbus_unavail"
        ).subscribe(0)
        cls._fault_emmc_sub = faults_table.get_integer_topic("emmcstate").subscribe(0)
        cls._fault_undervoltage_sub = cls._nt_sys_table.get_integer_topic(
            "undervolt"
        ).subscribe(0)
        cls._fault_undervoltage_sticky_sub = cls._nt_sys_table.get_integer_topic(
            "undervolt_seen"
        ).subscribe(0)

        fault_counts_table = cls._nt_sys_table.get_sub_table("faultcounts")
        cls._fault_count_canbus_down_sub = fault_counts_table.get_integer_topic(
            "canbus_down"
        ).subscribe(0)
        cls._fault_count_canbus_unavail_sub = fault_counts_table.get_integer_topic(
            "canbus_unavail"
        ).subscribe(0)

        cls._network_ethernet_sub = cls._nt_diagnostics_table.get_double_array_topic(
            "eth0"
        ).subscribe([])
        cls._network_wifi_sub = cls._nt_diagnostics_table.get_double_array_topic(
            "wlan0"
        ).subscribe([])
        cls._network_usb0_sub = cls._nt_diagnostics_table.get_double_array_topic(
            "usb0"
        ).subscribe([])
        cls._network_usb1_sub = cls._nt_diagnostics_table.get_double_array_topic(
            "usb1"
        ).subscribe([])
        cls._network_can_subs = [
            cls._nt_diagnostics_table.get_double_array_topic(f"can_s{bus}").subscribe(
                []
            )
            for bus in range(_NUM_CAN_BUSES)
        ]
        cls._network_can_owner_subs = [
            cls._nt_canbus_table.get_sub_table(f"s{bus}")
            .get_string_topic("owner")
            .subscribe("")
            for bus in range(_NUM_CAN_BUSES)
        ]
        cls._network_can_info_sub = cls._nt_diagnostics_table.get_struct_array_topic(
            "canbusinfo", _CanBusInfoEntry
        ).subscribe([])
        cls._network_can_util_sub = cls._nt_diagnostics_table.get_double_array_topic(
            "canbusutil"
        ).subscribe([])
        cls._network_can_fps_sub = cls._nt_diagnostics_table.get_double_array_topic(
            "canbusfps"
        ).subscribe([])

        cls._os_hash_sub = cls._nt_sys_table.get_string_topic("oshash").subscribe("")
        cls._os_slot_sub = cls._nt_sys_table.get_string_topic("osslot").subscribe("")
        cls._os_version_sub = cls._nt_sys_table.get_string_topic("osver").subscribe("")

        cls._memory_usage_bytes_sub = cls._nt_sys_table.get_integer_topic(
            "ram"
        ).subscribe(0)
        cls._memory_total_bytes_sub = cls._nt_sys_table.get_integer_topic(
            "ramtotal"
        ).subscribe(0)
        cls._memory_percent_sub = cls._nt_sys_table.get_double_topic(
            "ramutil"
        ).subscribe(0.0)

        cls._storage_usage_bytes_sub = cls._nt_sys_table.get_integer_topic(
            "storage"
        ).subscribe(0)
        cls._storage_total_bytes_sub = cls._nt_sys_table.get_integer_topic(
            "storagetotal"
        ).subscribe(0)
        cls._storage_percent_sub = cls._nt_sys_table.get_double_topic(
            "storageutil"
        ).subscribe(0.0)

        emmc_table = cls._nt_sys_table.get_sub_table("emmc")
        cls._emmc_status_sub = emmc_table.get_string_topic("status").subscribe("")
        cls._emmc_lifetime_a_sub = emmc_table.get_integer_topic("lifetime_a").subscribe(
            0
        )
        cls._emmc_lifetime_b_sub = emmc_table.get_integer_topic("lifetime_b").subscribe(
            0
        )
        cls._emmc_pre_eol_sub = emmc_table.get_integer_topic("pre_eol").subscribe(0)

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
            "EpochTime",
            "detail",
            "Wall-clock Unix timestamp reported by Systemcore.",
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
            "Faults/CANBusDown",
            "detail",
            "Whether one or more CAN bus interfaces are currently down.",
        )
        table.set_metadata(
            "Faults/CANBusUnavail",
            "detail",
            "Whether a CAN bus interface is currently unavailable.",
        )
        table.set_metadata(
            "Faults/Display",
            "detail",
            "Whether Systemcore's onboard status display is not responding.",
        )
        table.set_metadata(
            "Faults/IMU",
            "detail",
            "Whether a fault is active when reading Systemcore's onboard IMU.",
        )
        table.set_metadata(
            "Faults/IO",
            "detail",
            "Whether a short is detected on Systemcore's Smart IO or I2C pins.",
        )
        table.set_metadata(
            "Faults/RSL",
            "detail",
            "Whether a fault is active driving the Robot Signal Light output.",
        )
        table.set_metadata(
            "Faults/USB",
            "detail",
            "Whether a fault is active on Systemcore's USB controller or port power (e.g., overcurrent).",
        )
        table.set_metadata(
            "Faults/Undervoltage",
            "detail",
            "Whether the Systemcore SoC is currently experiencing undervoltage.",
        )
        table.set_metadata(
            "Faults/UndervoltageSticky",
            "detail",
            "Whether the Systemcore SoC has experienced undervoltage at any point since boot.",
        )
        table.set_metadata(
            "Faults/eMMC",
            "detail",
            "Whether a fault is reported by Systemcore's internal eMMC flash storage.",
        )

        table.set_metadata(
            "FaultCounts/Brownout",
            "detail",
            "Cumulative count of brownout faults since Systemcore boot.",
        )
        table.set_metadata(
            "FaultCounts/CANBusDown",
            "detail",
            "Cumulative count of CAN bus down faults since Systemcore boot.",
        )
        table.set_metadata(
            "FaultCounts/CANBusUnavail",
            "detail",
            "Cumulative count of CAN bus unavailable faults since Systemcore boot.",
        )
        table.set_metadata(
            "FaultCounts/Display",
            "detail",
            "Cumulative count of onboard status display non-responsive faults since Systemcore boot.",
        )
        table.set_metadata(
            "FaultCounts/IMU",
            "detail",
            "Cumulative count of onboard IMU faults since Systemcore boot.",
        )
        table.set_metadata(
            "FaultCounts/IO",
            "detail",
            "Cumulative count of Smart IO or I2C short faults since Systemcore boot.",
        )
        table.set_metadata(
            "FaultCounts/RSL",
            "detail",
            "Cumulative count of Robot Signal Light faults since Systemcore boot.",
        )
        table.set_metadata(
            "FaultCounts/USB",
            "detail",
            "Cumulative count of USB controller/power faults since Systemcore boot.",
        )

        _init_network_metadata(table.get_subtable("Network/Ethernet"))
        _init_network_metadata(table.get_subtable("Network/WiFi"))
        _init_network_metadata(table.get_subtable("Network/USBTether"))
        for bus in range(_NUM_CAN_BUSES):
            can_table = table.get_subtable(f"Network/CAN{bus}")
            _init_network_metadata(can_table)
            _init_can_metadata(can_table)

        table.set_metadata(
            "CPU/Utilization",
            "detail",
            "Overall Systemcore CPU utilization across all cores.",
        )
        table.set_metadata(
            "CPU/Temperature", "detail", "Systemcore processor temperature."
        )

        table.set_metadata("Memory/Usage", "detail", "Systemcore RAM currently in use.")
        table.set_metadata(
            "Memory/Total", "detail", "Total available RAM on Systemcore."
        )
        table.set_metadata(
            "Memory/Utilization",
            "detail",
            "Percentage of total Systemcore RAM currently in use.",
        )

        table.set_metadata(
            "Storage/Usage", "detail", "Internal Systemcore storage currently used."
        )
        table.set_metadata(
            "Storage/Total", "detail", "Total internal Systemcore storage capacity."
        )
        table.set_metadata(
            "Storage/Utilization",
            "detail",
            "Percentage of internal Systemcore storage currently used.",
        )
        table.set_metadata(
            "Storage/eMMC/Status",
            "detail",
            'Overall eMMC flash health status reported by Systemcore (e.g., "good").',
        )
        table.set_metadata(
            "Storage/eMMC/WearTypeA",
            "detail",
            "Estimated write endurance used for the eMMC type A (boot/SLC) area (JEDEC 10% bands).",
        )
        table.set_metadata(
            "Storage/eMMC/WearTypeB",
            "detail",
            "Estimated write endurance used for the eMMC type B (main storage) area (JEDEC 10% bands).",
        )
        table.set_metadata(
            "Storage/eMMC/SpareBlockHealth",
            "detail",
            'Reserved eMMC spare-block health ("Normal" <80% used, "Warning" 80%, "Urgent" 90%).',
        )

        table.set_metadata(
            "Versions/OS/Version", "detail", "Systemcore OS image version string."
        )
        table.set_metadata(
            "Versions/OS/Hash", "detail", "Git/build hash of the Systemcore OS image."
        )
        table.set_metadata(
            "Versions/OS/Slot", "detail", "Active A/B boot slot on Systemcore."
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

        for axis in ("X", "Y", "Z"):
            table.set_metadata(
                f"IMU/AccelRaw/{axis}",
                "detail",
                f"Raw {axis}-axis linear acceleration from Systemcore's onboard accelerometer "
                "(diagnostics only; use an IO layer for replay).",
            )
            table.set_metadata(
                f"IMU/GyroRates/{axis}",
                "detail",
                f"Angular velocity around the {axis} axis from Systemcore's onboard gyroscope "
                "(diagnostics only).",
            )
            for orientation in ("Flat", "Landscape", "Portrait"):
                table.set_metadata(
                    f"IMU/GyroEuler/{orientation}/{axis}",
                    "detail",
                    f"{axis}-axis Euler angle from Systemcore's onboard IMU assuming "
                    f"{orientation} mounting (diagnostics only).",
                )
        table.set_metadata(
            "IMU/Gyro3d",
            "detail",
            "Full 3D orientation (Rotation3d) from Systemcore's onboard IMU (diagnostics only).",
        )
        for orientation in ("Flat", "Landscape", "Portrait"):
            table.set_metadata(
                f"IMU/GyroYaw/{orientation}",
                "detail",
                f"Single-axis yaw heading (Rotation2d) from Systemcore's onboard IMU "
                f"assuming {orientation} mounting (diagnostics only).",
            )

    @classmethod
    def save_to_table(cls, table: LogTable) -> None:
        """Saves SystemCore and NetworkTables diagnostic metrics into `table`."""
        if table.get_metadata("BatteryVoltage") is None:
            cls._init_metadata(table)
        if cls._nt_sys_instance is None:
            cls._init_sys_server()
        if cls._imu_flat is None:
            cls._imu_flat = OnboardIMU(OnboardIMU.MountOrientation.FLAT)
            cls._imu_landscape = OnboardIMU(OnboardIMU.MountOrientation.LANDSCAPE)
            cls._imu_portrait = OnboardIMU(OnboardIMU.MountOrientation.PORTRAIT)

        assert cls._fault_data_sub is not None
        assert cls._fault_canbus_down_sub is not None
        assert cls._fault_canbus_unavail_sub is not None
        assert cls._fault_emmc_sub is not None
        assert cls._fault_undervoltage_sub is not None
        assert cls._fault_undervoltage_sticky_sub is not None
        assert cls._fault_count_canbus_down_sub is not None
        assert cls._fault_count_canbus_unavail_sub is not None
        assert cls._network_ethernet_sub is not None
        assert cls._network_wifi_sub is not None
        assert cls._network_usb0_sub is not None
        assert cls._network_usb1_sub is not None
        assert cls._network_can_info_sub is not None
        assert cls._network_can_util_sub is not None
        assert cls._network_can_fps_sub is not None
        assert cls._os_hash_sub is not None
        assert cls._os_slot_sub is not None
        assert cls._os_version_sub is not None
        assert cls._memory_usage_bytes_sub is not None
        assert cls._memory_total_bytes_sub is not None
        assert cls._memory_percent_sub is not None
        assert cls._storage_usage_bytes_sub is not None
        assert cls._storage_total_bytes_sub is not None
        assert cls._storage_percent_sub is not None
        assert cls._emmc_status_sub is not None
        assert cls._emmc_lifetime_a_sub is not None
        assert cls._emmc_lifetime_b_sub is not None
        assert cls._emmc_pre_eol_sub is not None
        assert cls._imu_flat is not None
        assert cls._imu_landscape is not None
        assert cls._imu_portrait is not None

        table.put(
            "BatteryVoltage", float(RobotController.get_battery_voltage()), unit="volts"
        )
        table.put("SystemActive", bool(RobotController.is_sys_active()))
        table.put("TeamNumber", RobotController.get_team_number())
        table.put("SerialNumber", RobotController.get_serial_number())
        table.put(
            "RuntimeType",
            _RUNTIME_TYPE_NAMES.get(hal.get_runtime_type(), "Unknown"),
        )
        table.put("CommsDisableCount", RobotController.get_comms_disable_count())
        table.put("EpochTime", wpiutil.get_system_time() / 1000.0, unit="microseconds")
        table.put("EpochTimeValid", bool(RobotController.is_system_time_valid()))

        fault_data = cls._fault_data_sub.get()
        table.put("Faults/Brownout", bool(RobotController.is_browned_out()))
        table.put("Faults/CANBusDown", cls._fault_canbus_down_sub.get() != 0)
        table.put("Faults/CANBusUnavail", cls._fault_canbus_unavail_sub.get() != 0)
        table.put("Faults/Display", bool(fault_data.display))
        table.put("Faults/IMU", bool(fault_data.imu))
        table.put("Faults/IO", bool(fault_data.io))
        table.put("Faults/RSL", bool(fault_data.rsl))
        table.put("Faults/USB", bool(fault_data.usb))
        table.put("Faults/Undervoltage", cls._fault_undervoltage_sub.get() != 0)
        table.put(
            "Faults/UndervoltageSticky", cls._fault_undervoltage_sticky_sub.get() != 0
        )
        table.put("Faults/eMMC", cls._fault_emmc_sub.get() != 0)

        table.put("FaultCounts/Brownout", RobotController.get_brownout_count())
        table.put("FaultCounts/CANBusDown", cls._fault_count_canbus_down_sub.get())
        table.put(
            "FaultCounts/CANBusUnavail", cls._fault_count_canbus_unavail_sub.get()
        )
        table.put("FaultCounts/Display", int(fault_data.displayCount))
        table.put("FaultCounts/IMU", int(fault_data.imuCount))
        table.put("FaultCounts/IO", int(fault_data.ioCount))
        table.put("FaultCounts/RSL", int(fault_data.rslCount))
        table.put("FaultCounts/USB", int(fault_data.usbCount))

        _log_network_direction_status(
            table.get_subtable("Network/Ethernet"), cls._network_ethernet_sub.get()
        )
        _log_network_direction_status(
            table.get_subtable("Network/WiFi"), cls._network_wifi_sub.get()
        )
        usb0 = cls._network_usb0_sub.get()
        usb1 = cls._network_usb1_sub.get()
        usb_status = [
            (usb0[i] if i < len(usb0) else 0.0) + (usb1[i] if i < len(usb1) else 0.0)
            for i in range(max(len(usb0), len(usb1)))
        ]
        _log_network_direction_status(
            table.get_subtable("Network/USBTether"), usb_status
        )

        can_info = cls._network_can_info_sub.get()
        can_util = cls._network_can_util_sub.get()
        can_fps = cls._network_can_fps_sub.get()
        for bus in range(_NUM_CAN_BUSES):
            can_table = table.get_subtable(f"Network/CAN{bus}")
            _log_network_direction_status(can_table, cls._network_can_subs[bus].get())
            if bus < len(can_info):
                entry = can_info[bus]
                max_bw = float(entry.dataMbps if entry.fd else entry.nominalMbps)
                is_fd = bool(entry.fd)
                is_avail = bool(entry.avail)
                is_up = bool(entry.up)
            else:
                max_bw = 0.0
                is_fd = False
                is_avail = False
                is_up = False
            can_table.put("MaxBandwidth", max_bw, unit="megabits per second")
            can_table.put("FD", is_fd)
            can_table.put("Available", is_avail)
            can_table.put("InterfaceUp", is_up)
            can_table.put(
                "Utilization",
                float(can_util[bus]) if bus < len(can_util) else 0.0,
                unit="percent",
            )
            can_table.put(
                "Framerate", float(can_fps[bus]) if bus < len(can_fps) else 0.0
            )
            can_table.put(
                "Mode",
                _CAN_MODE_NAMES.get(
                    RobotController.get_can_bus_mode(_CAN_PORTS[bus]), "Unknown"
                ),
            )
            can_table.put("Owner", cls._network_can_owner_subs[bus].get())

        table.put(
            "CPU/Utilization",
            float(RobotController.get_cpu_utilization()),
            unit="percent",
        )
        table.put(
            "CPU/Temperature", float(RobotController.get_cpu_temp()), unit="celsius"
        )

        table.put(
            "Memory/Usage",
            float(cls._memory_usage_bytes_sub.get() * 1.0e-6),
            unit="megabytes",
        )
        table.put(
            "Memory/Total",
            float(cls._memory_total_bytes_sub.get() * 1.0e-6),
            unit="megabytes",
        )
        table.put(
            "Memory/Utilization",
            float(cls._memory_percent_sub.get()),
            unit="percent",
        )

        table.put(
            "Storage/Usage",
            float(cls._storage_usage_bytes_sub.get() * 1.0e-6),
            unit="megabytes",
        )
        table.put(
            "Storage/Total",
            float(cls._storage_total_bytes_sub.get() * 1.0e-6),
            unit="megabytes",
        )
        table.put(
            "Storage/Utilization",
            float(cls._storage_percent_sub.get()),
            unit="percent",
        )
        table.put("Storage/eMMC/Status", cls._emmc_status_sub.get())
        table.put(
            "Storage/eMMC/WearTypeA",
            _format_emmc_wear(cls._emmc_lifetime_a_sub.get()),
        )
        table.put(
            "Storage/eMMC/WearTypeB",
            _format_emmc_wear(cls._emmc_lifetime_b_sub.get()),
        )
        table.put(
            "Storage/eMMC/SpareBlockHealth",
            _format_emmc_spare_block_health(cls._emmc_pre_eol_sub.get()),
        )

        table.put("3v3Current", float(RobotController.get_current_3v3()), unit="amps")
        table.put("Versions/OS/Hash", cls._os_hash_sub.get())
        table.put("Versions/OS/Slot", cls._os_slot_sub.get())
        table.put("Versions/OS/Version", cls._os_version_sub.get())
        table.put("Versions/WPILib", wpilib.version.version)
        table.put("Versions/PyKit", _PYKIT_VERSION)

        _log_vector3(
            table.get_subtable("IMU/AccelRaw"),
            cls._imu_flat.get_accel_x(),
            cls._imu_flat.get_accel_y(),
            cls._imu_flat.get_accel_z(),
            "mps2",
        )
        _log_vector3(
            table.get_subtable("IMU/GyroRates"),
            cls._imu_flat.get_gyro_rate_x(),
            cls._imu_flat.get_gyro_rate_y(),
            cls._imu_flat.get_gyro_rate_z(),
            "radians per second",
        )
        _log_vector3(
            table.get_subtable("IMU/GyroEuler/Flat"),
            cls._imu_flat.get_angle_x(),
            cls._imu_flat.get_angle_y(),
            cls._imu_flat.get_angle_z(),
            "radians",
        )
        _log_vector3(
            table.get_subtable("IMU/GyroEuler/Landscape"),
            cls._imu_landscape.get_angle_x(),
            cls._imu_landscape.get_angle_y(),
            cls._imu_landscape.get_angle_z(),
            "radians",
        )
        _log_vector3(
            table.get_subtable("IMU/GyroEuler/Portrait"),
            cls._imu_portrait.get_angle_x(),
            cls._imu_portrait.get_angle_y(),
            cls._imu_portrait.get_angle_z(),
            "radians",
        )
        table.put("IMU/Gyro3d", cls._imu_flat.get_rotation3d())
        table.put("IMU/GyroYaw/Flat", cls._imu_flat.get_rotation2d())
        table.put("IMU/GyroYaw/Landscape", cls._imu_landscape.get_rotation2d())
        table.put("IMU/GyroYaw/Portrait", cls._imu_portrait.get_rotation2d())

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
