import hal
import pytest
from wpilib import CANPort, PowerDistribution
from wpilib.simulation import AlertSim
import wpilib.version
from wpiutil import Alert

from pykit.alertlogger import AlertLogger
from pykit.inputs.loggablepowerdistribution import LoggedPowerDistribution
from pykit.inputs.loggablesystemstats import LoggedSystemStats
from pykit.logger import Logger
from pykit.logtable import LogTable
from pykit.radiologger import RadioLogger


def test_alert_logger_groups():
    AlertSim.reset_data()
    AlertLogger.reset()

    default_err = Alert("err-1", "Battery low", Alert.Level.HIGH)
    default_warn = Alert("warn-1", "Loop slow", Alert.Level.MEDIUM)
    custom_info = Alert("Vision", "cam-ok", "Camera ready", Alert.Level.LOW)
    default_err.set(True)
    default_warn.set(True)
    custom_info.set(True)

    root = LogTable(1_000_000, "/")
    table = root.get_subtable("RealOutputs")
    AlertLogger.periodic(table)

    assert root.get_string("RealOutputs/Alerts/.type", "") == "Alerts"
    assert root.get_string_array("RealOutputs/Alerts/errors", []) == ["Battery low"]
    assert root.get_string_array("RealOutputs/Alerts/warnings", []) == ["Loop slow"]
    assert not root.get_string_array("RealOutputs/Alerts/infos", [])

    assert root.get_string("RealOutputs/AlertGroups/Vision/.type", "") == "Alerts"
    assert root.get_string_array("RealOutputs/AlertGroups/Vision/infos", []) == [
        "Camera ready"
    ]


def test_alert_logger_skips_redundant_writes_until_state_changes():
    AlertSim.reset_data()
    AlertLogger.reset()

    alert = Alert("err-1", "Fault active", Alert.Level.HIGH)
    alert.set(True)

    table = LogTable(1_000_000, "/RealOutputs/")
    AlertLogger.periodic(table)
    assert table.get_string_array("Alerts/errors", []) == ["Fault active"]

    # Mutate table externally; unchanged alert state short-circuits before writing again
    table.data.clear()
    AlertLogger.periodic(table)
    assert not table.data

    # Toggling alert triggers a fresh update
    alert.set(False)
    AlertLogger.periodic(table)
    assert not table.get_string_array("Alerts/errors", [])


def test_alert_logger_merges_default_and_resets_across_logger_restart():
    AlertSim.reset_data()
    Logger.end()
    Logger.reset()
    Logger.AdvancedHooks.disable_robot_base_check()

    a_empty = Alert("", "id-empty", "Msg empty", Alert.Level.HIGH)
    a_alerts = Alert("Alerts", "id-alerts", "Msg alerts", Alert.Level.HIGH)
    a_empty.set(True)
    a_alerts.set(True)

    Logger.start()
    Logger.periodic_after_user()
    assert sorted(Logger.output_table.get_string_array("Alerts/errors", [])) == [
        "Msg alerts",
        "Msg empty",
    ]
    Logger.end()

    # Restart Logger with unchanged alerts -> fresh LogTable must still receive Alerts
    Logger.start()
    Logger.periodic_after_user()
    assert sorted(Logger.output_table.get_string_array("Alerts/errors", [])) == [
        "Msg alerts",
        "Msg empty",
    ]
    Logger.end()
    Logger.reset()


def test_logged_power_distribution_default_and_explicit():
    LoggedPowerDistribution.instance = None
    pd_default = LoggedPowerDistribution()
    assert pd_default.bus_id == CANPort.CAN_S0
    assert LoggedPowerDistribution.get_instance() is pd_default

    root = LogTable(1_000_000, "/")
    table = root.get_subtable("PowerDistribution")
    pd_default.save_to_table(table)
    assert (
        "/PowerDistribution/ChannelCurrent" in root.get_all(False)
        or pd_default.distribution is None
    )

    pd_explicit = LoggedPowerDistribution(
        CANPort.CAN_D0, 1, PowerDistribution.ModuleType.REV
    )
    assert pd_explicit.bus_id == CANPort.CAN_D0
    assert LoggedPowerDistribution.get_instance() is pd_explicit

    LoggedPowerDistribution.reset()
    assert LoggedPowerDistribution.get_instance() is None


def test_logged_power_distribution_units():
    class _FakeFaults:
        brownout = False
        can_warning = False
        hardware_fault = False

        @staticmethod
        def get_breaker_fault(_ch: int) -> bool:
            return False

    class _FakePD:
        @staticmethod
        def get_num_channels() -> int:
            return 2

        @staticmethod
        def get_temperature() -> float:
            return 30.5

        @staticmethod
        def get_voltage() -> float:
            return 12.4

        @staticmethod
        def get_all_currents() -> list[float]:
            return [1.0, 2.0]

        @staticmethod
        def get_total_current() -> float:
            return 3.0

        @staticmethod
        def get_total_power() -> float:
            return 37.2

        @staticmethod
        def get_total_energy() -> float:
            return 100.0

        @staticmethod
        def get_faults() -> _FakeFaults:
            return _FakeFaults()

        @staticmethod
        def get_sticky_faults() -> _FakeFaults:
            return _FakeFaults()

    LoggedPowerDistribution.reset()
    pd = LoggedPowerDistribution()
    pd.distribution = _FakePD()

    root = LogTable(1_000_000, "/")
    pd.save_to_table(root.get_subtable("PowerDistribution"))
    entries = root.get_all(False)

    assert entries["/PowerDistribution/Temperature"].unit == "celsius"
    assert entries["/PowerDistribution/Voltage"].unit == "volts"
    assert entries["/PowerDistribution/ChannelCurrent"].unit == "amps"
    assert entries["/PowerDistribution/TotalCurrent"].unit == "amps"
    assert entries["/PowerDistribution/TotalPower"].unit == "watts"
    assert entries["/PowerDistribution/TotalEnergy"].unit == "joules"
    LoggedPowerDistribution.reset()


def test_logged_system_stats_and_radio_logger():
    hal.initialize()
    LoggedSystemStats.reset()
    root = LogTable(1_000_000, "/")
    table = root.get_subtable("SystemStats")
    LoggedSystemStats.save_to_table(table)

    assert root.get_string("SystemStats/Versions/WPILib", "") == wpilib.version.version
    assert root.get_string("SystemStats/Versions/PyKit", "") != ""
    assert "/SystemStats/BatteryVoltage" in root.get_all(False)
    assert "/SystemStats/EpochTimeValid" in root.get_all(False)
    assert "/SystemStats/Faults/Brownout" in root.get_all(False)

    LoggedSystemStats.reset()
    assert (
        LoggedSystemStats._nt_listener_handle is None
    )  # pylint: disable=protected-access
    assert (
        LoggedSystemStats._last_nt_remote_ids == set()
    )  # pylint: disable=protected-access
    assert (
        LoggedSystemStats._nt_clients_dirty is True
    )  # pylint: disable=protected-access

    radio_table = root.get_subtable("RadioStatus")
    RadioLogger.periodic(radio_table)
    assert root.get_boolean("RadioStatus/Connected", True) is False
    assert root.get_all(False)["/RadioStatus/Status"].custom_type == "json"


def test_logged_system_stats_parity_and_system_server(monkeypatch):
    from ntcore import NetworkTableInstance  # pylint: disable=import-outside-toplevel
    from wpilib import SystemServer  # pylint: disable=import-outside-toplevel
    from pykit.inputs.loggablesystemstats import (  # pylint: disable=import-outside-toplevel
        _CanBusInfoEntry,
        _IOFaults,
        _format_emmc_spare_block_health,
        _format_emmc_wear,
    )

    assert _format_emmc_wear(1) == "0-10%"
    assert _format_emmc_wear(10) == "90-100%"
    assert _format_emmc_wear(11) == ">100%"
    assert _format_emmc_wear(0) == "Unknown"
    assert _format_emmc_spare_block_health(1) == "Normal"
    assert _format_emmc_spare_block_health(2) == "Warning"
    assert _format_emmc_spare_block_health(3) == "Urgent"
    assert _format_emmc_spare_block_health(0) == "Unknown"

    hal.initialize()
    LoggedSystemStats.reset()

    sys_inst = NetworkTableInstance.create()
    monkeypatch.setattr(SystemServer, "get_system_server", lambda: sys_inst)
    try:
        sys_table = sys_inst.get_table("sys")
        diag_table = sys_inst.get_table("diagnostics")
        canbus_table = sys_inst.get_table("canbus")

        fault_pub = (
            sys_table.get_sub_table("faults")
            .get_struct_topic("data", _IOFaults)
            .publish()
        )
        fault_pub.set(_IOFaults(io=True, usb=True, ioCount=3, usbCount=5))
        undervolt_pub = sys_table.get_integer_topic("undervolt").publish()
        undervolt_pub.set(1)
        can_down_count_pub = (
            sys_table.get_sub_table("faultcounts")
            .get_integer_topic("canbus_down")
            .publish()
        )
        can_down_count_pub.set(7)

        ram_pub = sys_table.get_integer_topic("ram").publish()
        ram_pub.set(500_000_000)
        emmc_a_pub = (
            sys_table.get_sub_table("emmc").get_integer_topic("lifetime_a").publish()
        )
        emmc_a_pub.set(2)
        emmc_eol_pub = (
            sys_table.get_sub_table("emmc").get_integer_topic("pre_eol").publish()
        )
        emmc_eol_pub.set(2)
        os_ver_pub = sys_table.get_string_topic("osver").publish()
        os_ver_pub.set("2027.1.0")

        eth_pub = diag_table.get_double_array_topic("eth0").publish()
        eth_pub.set([2048.0, 4096.0, 10.0, 20.0, 1.0, 2.0, 3.0, 4.0, 500.0, 1000.0])
        usb0_pub = diag_table.get_double_array_topic("usb0").publish()
        usb0_pub.set([1024.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 100.0, 0.0])
        usb1_pub = diag_table.get_double_array_topic("usb1").publish()
        usb1_pub.set([1024.0, 0.0, 2.0, 0.0, 0.0, 0.0, 0.0, 0.0, 200.0, 0.0])
        can_info_pub = diag_table.get_struct_array_topic(
            "canbusinfo", _CanBusInfoEntry
        ).publish()
        can_info_pub.set(
            [
                _CanBusInfoEntry(
                    nominalMbps=1.0, dataMbps=5.0, fd=True, avail=True, up=True
                )
            ]
        )
        can_owner_pub = (
            canbus_table.get_sub_table("s0").get_string_topic("owner").publish()
        )
        can_owner_pub.set("phoenix6")

        root = LogTable(1_000_000, "/")
        table = root.get_subtable("SystemStats")
        LoggedSystemStats.save_to_table(table)

        entries = root.get_all(False)
        assert entries["/SystemStats/EpochTime"].unit == "microseconds"
        assert root.get_double("SystemStats/EpochTime", 0.0) > 1_000_000_000.0

        assert root.get_boolean("SystemStats/Faults/IO", False) is True
        assert root.get_boolean("SystemStats/Faults/USB", False) is True
        assert root.get_boolean("SystemStats/Faults/Undervoltage", False) is True
        assert root.get_integer("SystemStats/FaultCounts/IO", 0) == 3
        assert root.get_integer("SystemStats/FaultCounts/USB", 0) == 5
        assert root.get_integer("SystemStats/FaultCounts/CANBusDown", 0) == 7

        assert root.get_double("SystemStats/Memory/Usage", 0.0) == pytest.approx(500.0)
        assert root.get_string("SystemStats/Storage/eMMC/WearTypeA", "") == "10-20%"
        assert (
            root.get_string("SystemStats/Storage/eMMC/SpareBlockHealth", "")
            == "Warning"
        )
        assert root.get_string("SystemStats/Versions/OS/Version", "") == "2027.1.0"

        assert root.get_double(
            "SystemStats/Network/Ethernet/RX/Kilobytes", 0.0
        ) == pytest.approx(2.0)
        assert root.get_double(
            "SystemStats/Network/Ethernet/TX/Bandwidth", 0.0
        ) == pytest.approx(1.0)
        assert root.get_integer("SystemStats/Network/Ethernet/RX/Packets", 0) == 10
        assert root.get_double(
            "SystemStats/Network/USBTether/RX/Kilobytes", 0.0
        ) == pytest.approx(2.0)
        assert root.get_integer("SystemStats/Network/USBTether/RX/Packets", 0) == 3

        # Single active USB interface (usb1 unpublished/empty) must still preserve usb0
        usb1_pub.close()
        usb1_empty = diag_table.get_double_array_topic("usb1").publish()
        usb1_empty.set([])
        sys_inst.flush_local()
        LoggedSystemStats.save_to_table(root.get_subtable("SystemStats"))
        assert root.get_double(
            "SystemStats/Network/USBTether/RX/Kilobytes", 0.0
        ) == pytest.approx(1.0)
        assert root.get_integer("SystemStats/Network/USBTether/RX/Packets", 0) == 1
        usb1_empty.close()

        assert root.get_double(
            "SystemStats/Network/CAN0/MaxBandwidth", 0.0
        ) == pytest.approx(5.0)
        assert root.get_boolean("SystemStats/Network/CAN0/FD", False) is True
        assert root.get_boolean("SystemStats/Network/CAN0/Available", False) is True
        assert root.get_boolean("SystemStats/Network/CAN0/InterfaceUp", False) is True
        assert root.get_string("SystemStats/Network/CAN0/Owner", "") == "phoenix6"
        assert "/SystemStats/Network/CAN4/Mode" in entries

        assert "/SystemStats/CPU/Utilization" in entries
        assert "/SystemStats/IMU/AccelRaw/X" in entries
        assert "/SystemStats/IMU/GyroRates/Z" in entries
        assert "/SystemStats/IMU/GyroEuler/Flat/X" in entries
        assert "/SystemStats/IMU/GyroEuler/Landscape/Y" in entries
        assert "/SystemStats/IMU/GyroEuler/Portrait/Z" in entries
        assert "/SystemStats/IMU/Gyro3d" in entries
        assert "/SystemStats/IMU/GyroYaw/Flat" in entries
        assert "/SystemStats/IMU/GyroYaw/Landscape" in entries
        assert "/SystemStats/IMU/GyroYaw/Portrait" in entries
    finally:
        LoggedSystemStats.reset()
        NetworkTableInstance.destroy(sys_inst)
