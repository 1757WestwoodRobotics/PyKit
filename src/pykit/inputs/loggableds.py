import hal
import hal.simulation as hsim
from wpilib import (
    Alliance,
    DriverStationBackend,
    MatchState,
    MatchType,
    POVDirection,
    RobotState,
)
from wpilib.simulation import DriverStationSim

from pykit.logtable import LogTable
from pykit.logvalue import LogValue

_JOYSTICK_PREFIXES = tuple(
    f"Joystick{i}/" for i in range(DriverStationBackend.JOYSTICK_PORTS)
)
_ALLIANCE_STATIONS = (
    hal.AllianceStationID.UNKNOWN,
    hal.AllianceStationID.RED_1,
    hal.AllianceStationID.RED_2,
    hal.AllianceStationID.RED_3,
    hal.AllianceStationID.BLUE_1,
    hal.AllianceStationID.BLUE_2,
    hal.AllianceStationID.BLUE_3,
)
_MATCH_TYPES = (
    MatchType.NONE,
    MatchType.PRACTICE,
    MatchType.QUALIFICATION,
    MatchType.ELIMINATION,
)

# Pre-allocated HAL joystick buffers to avoid per-cycle allocations on SystemCore
_AXES_BUF = hal.JoystickAxes()
_POVS_BUF = hal.JoystickPOVs()
_BUTTONS_BUF = hal.JoystickButtons()
_TOUCHPADS_BUF = hal.JoystickTouchpads()

_UINT64_SIGN_BIT = 1 << 63
_UINT64_MOD = 1 << 64
_UINT64_MASK = _UINT64_MOD - 1


def _uint64_to_int64(value: int) -> int:
    """Packs an unsigned 64-bit bitmask into signed int64 range for log/NT4 storage."""
    masked = value & _UINT64_MASK
    return masked - _UINT64_MOD if masked >= _UINT64_SIGN_BIT else masked


def _int64_to_uint64(value: int) -> int:
    """Restores a signed int64 bitmask back to unsigned 64-bit for HAL."""
    return value & _UINT64_MASK


class LoggedDriverStation:
    """Logs and replays 2027 Driver Station, OpMode, and SDL joystick state."""

    @classmethod
    def _init_metadata(cls, table: LogTable) -> None:
        table.set_metadata(
            "AllianceStation",
            "detail",
            "Assigned alliance station ID (0 = Unknown, 1-3 = Red 1-3, 4-6 = Blue 1-3).",
        )
        table.set_metadata(
            "EventName",
            "detail",
            "Name of the current FMS competition event (empty when not connected to FMS).",
        )
        table.set_metadata(
            "GameData",
            "detail",
            "Game-specific message sent by the FMS or Driver Station for the current match.",
        )
        table.set_metadata(
            "MatchNumber",
            "detail",
            "Current match number reported by the FMS or Driver Station.",
        )
        table.set_metadata(
            "ReplayNumber",
            "detail",
            "Match replay counter reported by the FMS (0 for the initial play of a match).",
        )
        table.set_metadata(
            "MatchType",
            "detail",
            "Current match type (0 = None, 1 = Practice, 2 = Qualification, 3 = Elimination).",
        )
        table.set_metadata(
            "MatchTime",
            "detail",
            "Approximate time remaining in the current match period (-1 when not in a match or disconnected).",
        )
        table.set_metadata(
            "Enabled",
            "detail",
            "Whether the robot is currently enabled by the Driver Station.",
        )
        table.set_metadata(
            "RobotMode",
            "detail",
            "Current operating mode of the robot (Disabled, Autonomous, Teleop, Test, etc.).",
        )
        table.set_metadata(
            "OpModeId",
            "detail",
            "Hashed numeric identifier of the selected OpMode (derived from its robot mode and name; used for replay).",
        )
        table.set_metadata(
            "OpMode",
            "detail",
            "Name of the currently selected OpMode (diagnostics only; OpModeId is used for replay).",
        )
        table.set_metadata(
            "EmergencyStop",
            "detail",
            "Whether the robot is currently emergency-stopped (E-stopped).",
        )
        table.set_metadata(
            "FMSAttached",
            "detail",
            "Whether the Driver Station is connected to a Field Management System (FMS).",
        )
        table.set_metadata(
            "DSAttached",
            "detail",
            "Whether the robot is connected to a Driver Station.",
        )

        for port in range(DriverStationBackend.JOYSTICK_PORTS):
            joy = table.get_subtable(f"Joystick{port}")
            joy.set_metadata(
                "Connected",
                "detail",
                "Whether a joystick or gamepad is currently connected to this port.",
            )
            joy.set_metadata(
                "Name", "detail", "USB device name reported for this joystick port."
            )
            joy.set_metadata(
                "Type",
                "detail",
                "WPILib HID/gamepad type identifier for this joystick.",
            )
            joy.set_metadata(
                "IsGamepad",
                "detail",
                "Whether the Driver Station recognizes this controller as a standard gamepad.",
            )
            joy.set_metadata(
                "SupportedOutputs",
                "detail",
                "Bitmask of feedback outputs (rumble, LEDs, etc.) supported by this controller.",
            )
            joy.set_metadata(
                "ButtonsAvailable",
                "detail",
                "Bitmask indicating which button indices are present on this controller.",
            )
            joy.set_metadata(
                "ButtonValues",
                "detail",
                "Bitmask of currently pressed button states on this controller.",
            )
            joy.set_metadata(
                "POVsAvailable",
                "detail",
                "Bitmask indicating which POV (D-pad) indices are present on this controller.",
            )
            joy.set_metadata(
                "POVValues",
                "detail",
                "Current direction value for each POV (D-pad) on this controller.",
            )
            joy.set_metadata(
                "AxesAvailable",
                "detail",
                "Bitmask indicating which analog axis indices are present on this controller.",
            )
            joy.set_metadata(
                "AxisValues",
                "detail",
                "Normalized values (-1.0 to 1.0) for each analog axis on this controller.",
            )
            joy.set_metadata(
                "AxisRawValues",
                "detail",
                "Raw integer values for each analog axis on this controller.",
            )
            joy.set_metadata(
                "TouchpadCount",
                "detail",
                "Number of touchpads present on this controller.",
            )

    @classmethod
    def save_to_table(cls, table: LogTable) -> None:
        """Saves the current Driver Station state into `table`."""
        if table.get_metadata("AllianceStation") is None:
            cls._init_metadata(table)
        try:
            alliance = MatchState.get_alliance()
            location = MatchState.get_location()
        except (RuntimeError, ValueError, TypeError):
            alliance = None
            location = None

        station = (
            0
            if location is None or alliance is None
            else (location + (3 if alliance == Alliance.BLUE else 0))
        )
        table.put("AllianceStation", station)
        table.put("EventName", MatchState.get_event_name() or "")
        table.put("GameData", MatchState.get_game_data() or "")
        table.put("MatchNumber", MatchState.get_match_number() or 0)
        table.put("ReplayNumber", MatchState.get_replay_number() or 0)
        table.put("MatchType", MatchState.get_match_type().value)
        table.put("MatchTime", float(MatchState.get_match_time()), unit="seconds")

        table.put("Enabled", RobotState.is_enabled())
        table.put("RobotMode", RobotState.get_robot_mode().name)
        table.put("OpModeId", RobotState.get_opmode_id())
        table.put("OpMode", RobotState.get_opmode() or "")
        table.put("EmergencyStop", RobotState.is_e_stopped())
        table.put("FMSAttached", RobotState.is_fms_attached())
        table.put("DSAttached", RobotState.is_ds_attached())

        for port in range(DriverStationBackend.JOYSTICK_PORTS):
            pref = _JOYSTICK_PREFIXES[port]
            connected = DriverStationBackend.is_joystick_connected(port)
            table.put(pref + "Connected", connected)

            if connected:
                table.put(
                    pref + "Name", DriverStationBackend.get_joystick_name(port).strip()
                )
                table.put(
                    pref + "Type", DriverStationBackend.get_joystick_gamepad_type(port)
                )
                table.put(
                    pref + "IsGamepad",
                    DriverStationBackend.get_joystick_is_gamepad(port),
                )
                table.put(
                    pref + "SupportedOutputs",
                    DriverStationBackend.get_joystick_supported_outputs(port),
                )

            hal.get_all_joystick_data(
                port, _AXES_BUF, _POVS_BUF, _BUTTONS_BUF, _TOUCHPADS_BUF
            )

            table.put(
                pref + "ButtonsAvailable", _uint64_to_int64(_BUTTONS_BUF.available)
            )
            table.put(pref + "ButtonValues", _uint64_to_int64(_BUTTONS_BUF.buttons))

            povs_avail = _POVS_BUF.available
            pov_count = povs_avail.bit_length()
            pov_vals = list(_POVS_BUF.povs[:pov_count]) if pov_count > 0 else []
            table.put(pref + "POVsAvailable", povs_avail)
            table.put_value(
                pref + "POVValues",
                LogValue.with_type(LogValue.LoggableType.INTEGER_ARRAY, pov_vals),
            )

            axes_avail = _AXES_BUF.available
            axis_count = axes_avail.bit_length()
            axis_vals = list(_AXES_BUF.axes[:axis_count]) if axis_count > 0 else []
            axis_raw_vals = list(_AXES_BUF.raw[:axis_count]) if axis_count > 0 else []
            table.put(pref + "AxesAvailable", axes_avail)
            table.put_value(
                pref + "AxisValues",
                LogValue.with_type(LogValue.LoggableType.FLOAT_ARRAY, axis_vals),
            )
            table.put_value(
                pref + "AxisRawValues",
                LogValue.with_type(LogValue.LoggableType.INTEGER_ARRAY, axis_raw_vals),
            )

            tp_count = _TOUCHPADS_BUF.count
            table.put(pref + "TouchpadCount", tp_count)
            for t in range(tp_count):
                finger_count = int(_TOUCHPADS_BUF.touchpads[t])
                finger_count_key = f"{pref}Touchpad/{t}/FingerCount"
                if table.get_metadata(finger_count_key) is None:
                    table.set_metadata(
                        finger_count_key,
                        "detail",
                        "Number of simultaneous touch points supported on this touchpad.",
                    )
                table.put(finger_count_key, finger_count)
                for f in range(finger_count):
                    finger = DriverStationBackend.get_stick_touchpad_finger(port, t, f)
                    finger_prefix = f"{pref}Touchpad/{t}/Finger/{f}/"
                    if table.get_metadata(finger_prefix + "Down") is None:
                        table.set_metadata(
                            finger_prefix + "Down",
                            "detail",
                            f"Whether finger {f} is currently touching this touchpad.",
                        )
                        table.set_metadata(
                            finger_prefix + "X",
                            "detail",
                            f"Horizontal position of finger {f} on this touchpad.",
                        )
                        table.set_metadata(
                            finger_prefix + "Y",
                            "detail",
                            f"Vertical position of finger {f} on this touchpad.",
                        )
                    table.put(finger_prefix + "Down", finger.down)
                    table.put_value(
                        finger_prefix + "X",
                        LogValue.with_type(
                            LogValue.LoggableType.FLOAT, float(finger.x)
                        ),
                    )
                    table.put_value(
                        finger_prefix + "Y",
                        LogValue.with_type(
                            LogValue.LoggableType.FLOAT, float(finger.y)
                        ),
                    )

    @classmethod
    def load_from_table(cls, table: LogTable) -> None:
        """Restores Driver Station state from `table` into `DriverStationSim`."""
        station_idx = table.get_integer("AllianceStation", 0)
        if 0 <= station_idx < len(_ALLIANCE_STATIONS):
            DriverStationSim.set_alliance_station_id(_ALLIANCE_STATIONS[station_idx])

        DriverStationSim.set_event_name(table.get_string("EventName", ""))
        DriverStationSim.set_game_data(table.get_string("GameData", ""))
        DriverStationSim.set_match_number(table.get_integer("MatchNumber", 0))
        DriverStationSim.set_replay_number(table.get_integer("ReplayNumber", 0))

        match_type_idx = table.get_integer("MatchType", 0)
        if 0 <= match_type_idx < len(_MATCH_TYPES):
            DriverStationSim.set_match_type(_MATCH_TYPES[match_type_idx])

        DriverStationSim.set_match_time(table.get_double("MatchTime", -1.0))

        DriverStationSim.set_enabled(table.get_boolean("Enabled", False))
        robot_mode_name = table.get_string("RobotMode", hal.RobotMode.UNKNOWN.name)
        DriverStationSim.set_robot_mode(
            hal.RobotMode.__members__.get(robot_mode_name, hal.RobotMode.UNKNOWN)
        )
        DriverStationSim.set_opmode(table.get_integer("OpModeId", 0))
        DriverStationSim.set_e_stop(table.get_boolean("EmergencyStop", False))
        DriverStationSim.set_fms_attached(table.get_boolean("FMSAttached", False))
        ds_attached = table.get_boolean("DSAttached", False)
        DriverStationSim.set_ds_attached(ds_attached)

        for port in range(DriverStationBackend.JOYSTICK_PORTS):
            pref = _JOYSTICK_PREFIXES[port]
            if table.get_boolean(pref + "Connected", False):
                DriverStationSim.set_joystick_name(
                    port, table.get_string(pref + "Name", "")
                )
                DriverStationSim.set_joystick_gamepad_type(
                    port, table.get_integer(pref + "Type", 0)
                )
                DriverStationSim.set_joystick_is_gamepad(
                    port, table.get_boolean(pref + "IsGamepad", False)
                )
                DriverStationSim.set_joystick_supported_outputs(
                    port, table.get_integer(pref + "SupportedOutputs", 0)
                )
            else:
                DriverStationSim.set_joystick_name(port, "")
                DriverStationSim.set_joystick_gamepad_type(port, 0)
                DriverStationSim.set_joystick_is_gamepad(port, False)
                DriverStationSim.set_joystick_supported_outputs(port, 0)

            buttons_avail = _int64_to_uint64(
                table.get_integer(pref + "ButtonsAvailable", 0)
            )
            DriverStationSim.set_joystick_buttons_available(port, buttons_avail)
            hsim.set_joystick_buttons_value(
                port, _int64_to_uint64(table.get_integer(pref + "ButtonValues", 0))
            )

            povs_avail = table.get_integer(pref + "POVsAvailable", 0)
            DriverStationSim.set_joystick_povs_available(port, povs_avail)
            pov_vals = table.get_integer_array(pref + "POVValues", [])
            for idx, pov in enumerate(pov_vals):
                try:
                    DriverStationSim.set_joystick_pov(port, idx, POVDirection(pov))
                except ValueError:
                    pass

            axes_avail = table.get_integer(pref + "AxesAvailable", 0)
            DriverStationSim.set_joystick_axes_available(port, axes_avail)
            axis_vals = table.get_float_array(pref + "AxisValues", [])
            for idx, axis_val in enumerate(axis_vals):
                DriverStationSim.set_joystick_axis(port, idx, axis_val)

            tp_count = table.get_integer(pref + "TouchpadCount", 0)
            if tp_count == 0:
                hsim.set_joystick_touchpad_counts(port, 0, 0)
            else:
                finger_counts = [
                    table.get_integer(f"{pref}Touchpad/{t}/FingerCount", 0)
                    for t in range(tp_count)
                ]
                hsim.set_joystick_touchpad_counts(
                    port, tp_count, max(finger_counts, default=0)
                )
                for t, finger_count in enumerate(finger_counts):
                    for f in range(finger_count):
                        down = table.get_boolean(
                            f"{pref}Touchpad/{t}/Finger/{f}/Down", False
                        )
                        x = table.get_float(f"{pref}Touchpad/{t}/Finger/{f}/X", 0.0)
                        y = table.get_float(f"{pref}Touchpad/{t}/Finger/{f}/Y", 0.0)
                        hsim.set_joystick_touchpad_finger(port, t, f, down, x, y)

        if ds_attached:
            DriverStationSim.notify_new_data()
