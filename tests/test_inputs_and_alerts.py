import hal
from wpilib import CANPort, PowerDistribution
from wpilib.simulation import AlertSim
import wpilib.version
from wpiutil import Alert

from pykit.alertlogger import AlertLogger
from pykit.inputs.loggablepowerdistribution import LoggedPowerDistribution
from pykit.inputs.loggablesystemstats import LoggedSystemStats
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
    assert root.get_string_array("RealOutputs/Alerts/infos", []) == []

    assert root.get_string("RealOutputs/AlertGroups/Vision/.type", "") == "Alerts"
    assert root.get_string_array("RealOutputs/AlertGroups/Vision/infos", []) == [
        "Camera ready"
    ]


def test_alert_logger_merges_default_and_resets_across_logger_restart():
    from pykit.logger import Logger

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


def test_logged_system_stats_and_radio_logger():
    hal.initialize()
    root = LogTable(1_000_000, "/")
    table = root.get_subtable("SystemStats")
    LoggedSystemStats.save_to_table(table)

    assert root.get_string("SystemStats/Versions/WPILib", "") == wpilib.version.version
    assert root.get_string("SystemStats/Versions/PyKit", "") != ""
    assert "/SystemStats/BatteryVoltage" in root.get_all(False)
    assert "/SystemStats/EpochTimeValid" in root.get_all(False)
    assert "/SystemStats/Faults/Brownout" in root.get_all(False)

    radio_table = root.get_subtable("RadioStatus")
    RadioLogger.periodic(radio_table)
    assert root.get_boolean("RadioStatus/Connected", True) is False
    assert root.get_all(False)["/RadioStatus/Status"].custom_type == "json"
