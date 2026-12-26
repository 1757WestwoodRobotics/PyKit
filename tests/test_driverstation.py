import hal
import hal.simulation as hsim
from wpilib import DriverStationBackend, MatchState, POVDirection, RobotState
from wpilib.simulation import DriverStationSim

from pykit.inputs.loggableds import LoggedDriverStation
from pykit.logtable import LogTable


def test_driverstation_save_and_load():
    DriverStationSim.reset_data()
    RobotState.observe_user_program_starting()
    DriverStationSim.set_match_number(42)
    DriverStationSim.set_event_name("NE District Championship")
    DriverStationSim.set_game_data("LRL")
    DriverStationSim.set_enabled(True)
    DriverStationSim.set_robot_mode(hal.RobotMode.TELEOPERATED)
    DriverStationSim.set_ds_attached(True)
    DriverStationSim.set_joystick_buttons_available(0, 0xFF)
    hsim.set_joystick_buttons_value(0, 5)
    DriverStationSim.set_joystick_axes_available(0, 0x3)
    DriverStationSim.set_joystick_axis(0, 0, 0.75)
    DriverStationSim.set_joystick_axis(0, 1, -0.5)
    DriverStationSim.set_joystick_povs_available(0, 0x1)
    DriverStationSim.set_joystick_pov(0, 0, POVDirection.RIGHT)
    DriverStationSim.notify_new_data()

    table = LogTable(2_000_000, "/")
    LoggedDriverStation.save_to_table(table)

    assert table.get_integer("MatchNumber", 0) == 42
    assert table.get_string("EventName", "") == "NE District Championship"
    assert table.get_string("GameData", "") == "LRL"
    assert table.get_boolean("Enabled", False) is True
    assert table.get_string("RobotMode", "") == hal.RobotMode.TELEOPERATED.name
    assert table.get_boolean("DSAttached", False) is True

    assert table.get_integer("Joystick0/ButtonValues", 0) == 5
    assert table.get_integer("Joystick0/ButtonsAvailable", 0) == 0xFF
    assert table.get_float_array("Joystick0/AxisValues", [])[:2] == [0.75, -0.5]
    assert len(table.get_integer_array("Joystick0/AxisRawValues", [])) >= 2
    assert table.get_integer_array("Joystick0/POVValues", [])[:1] == [
        POVDirection.RIGHT.value
    ]
    # Disconnected port 5 must log cleanly without raising
    assert table.get_integer("Joystick5/ButtonsAvailable", -1) == 0

    # Clear simulation state and restore from table
    DriverStationSim.reset_data()
    DriverStationSim.notify_new_data()

    LoggedDriverStation.load_from_table(table)

    assert MatchState.get_match_number() == 42
    assert MatchState.get_event_name() == "NE District Championship"
    assert MatchState.get_game_data() == "LRL"
    assert RobotState.is_enabled() is True
    assert RobotState.get_robot_mode() == hal.RobotMode.TELEOPERATED
    assert RobotState.is_ds_attached() is True
    assert DriverStationBackend.get_stick_buttons(0) == 5
    assert DriverStationBackend.get_stick_axis(0, 0) == 0.75
    assert DriverStationBackend.get_stick_pov(0, 0) == POVDirection.RIGHT


def test_driverstation_touchpads_roundtrip_and_zeroing():
    DriverStationSim.reset_data()
    RobotState.observe_user_program_starting()
    hsim.set_joystick_touchpad_counts(0, 1, 2)
    hsim.set_joystick_touchpad_finger(0, 0, 0, True, 0.25, 0.75)
    hsim.set_joystick_touchpad_finger(0, 0, 1, False, 0.0, 0.0)
    DriverStationSim.notify_new_data()

    table = LogTable(2_000_000, "/")
    LoggedDriverStation.save_to_table(table)
    assert table.get_integer("Joystick0/TouchpadCount", 0) == 1
    assert table.get_integer("Joystick0/Touchpad/0/FingerCount", 0) == 2
    assert table.get_boolean("Joystick0/Touchpad/0/Finger/0/Down", False) is True

    DriverStationSim.reset_data()
    DriverStationSim.notify_new_data()
    LoggedDriverStation.load_from_table(table)
    assert DriverStationBackend.get_stick_touchpad_finger_available(0, 0, 0) is True
    finger0 = DriverStationBackend.get_stick_touchpad_finger(0, 0, 0)
    assert finger0.down is True
    assert abs(finger0.x - 0.25) < 1e-5

    # Loading an empty touchpad log table must clear prior touchpad counts
    empty_table = LogTable(3_000_000, "/")
    empty_table.put("DSAttached", True)
    LoggedDriverStation.load_from_table(empty_table)
    assert DriverStationBackend.get_stick_touchpad_finger_available(0, 0, 0) is False


def test_driverstation_uint64_buttons_bit63():
    DriverStationSim.reset_data()
    RobotState.observe_user_program_starting()
    high_bit_mask = (1 << 63) | (1 << 0)
    avail_mask = 0xFFFF_FFFF_FFFF_FFFF
    DriverStationSim.set_joystick_buttons_available(0, avail_mask)
    hsim.set_joystick_buttons_value(0, high_bit_mask)
    DriverStationSim.notify_new_data()

    table = LogTable(2_000_000, "/")
    LoggedDriverStation.save_to_table(table)

    logged_buttons = table.get_integer("Joystick0/ButtonValues", 0)
    logged_avail = table.get_integer("Joystick0/ButtonsAvailable", 0)
    assert -(1 << 63) <= logged_buttons < (1 << 63)
    assert -(1 << 63) <= logged_avail < (1 << 63)

    DriverStationSim.reset_data()
    DriverStationSim.notify_new_data()
    LoggedDriverStation.load_from_table(table)

    assert DriverStationBackend.get_stick_buttons(0) == high_bit_mask


def test_driverstation_clears_disconnected_joystick_metadata():
    DriverStationSim.reset_data()
    RobotState.observe_user_program_starting()
    DriverStationSim.set_ds_attached(True)
    DriverStationSim.set_joystick_name(0, "Gamepad F310")
    DriverStationSim.set_joystick_is_gamepad(0, True)
    DriverStationSim.notify_new_data()

    disconnected_table = LogTable(3_000_000, "/")
    disconnected_table.put("DSAttached", True)
    disconnected_table.put("Joystick0/Connected", False)
    disconnected_table.put("Joystick0/Name", "Gamepad F310")
    disconnected_table.put("Joystick0/IsGamepad", True)
    LoggedDriverStation.load_from_table(disconnected_table)

    assert DriverStationBackend.get_joystick_name(0) == ""
    assert DriverStationBackend.get_joystick_is_gamepad(0) is False
