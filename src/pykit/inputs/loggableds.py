from hal import AllianceStationID
from wpilib import DriverStation
from wpilib.simulation import DriverStationSim

from pykit.logtable import LogTable
from pykit.logvalue import LogValue

_JOYSTICK_PREFIXES = tuple(f"Joystick{i}/" for i in range(6))


class LoggedDriverStation:
    """A utility class for logging and replaying Driver Station data."""

    @classmethod
    def saveToTable(cls, table: LogTable) -> None:
        """
        Saves the current state of the `DriverStation` to a `LogTable`.

        :param table: The `LogTable` to which the Driver Station data will be saved.
        """
        try:
            alliance = DriverStation.getAlliance()
            location = DriverStation.getLocation()
        except Exception:
            alliance = None
            location = None

        # Encode alliance station as single integer (0=none, 1-3=red, 4-6=blue)
        station = (
            0
            if location is None or alliance is None
            else (location + (3 if alliance == DriverStation.Alliance.kBlue else 0))
        )
        table.put("AllianceStation", station)
        table.put("EventName", DriverStation.getEventName() or "")
        table.put("GameSpecificMessage", DriverStation.getGameSpecificMessage() or "")
        table.put("MatchNumber", DriverStation.getMatchNumber() or 0)
        table.put("ReplayNumber", DriverStation.getReplayNumber() or 0)

        try:
            match_type = DriverStation.getMatchType()
            table.put("MatchType", match_type.value if match_type is not None else 0)
        except Exception:
            table.put("MatchType", 0)

        table.put("MatchTime", DriverStation.getMatchTime() or -1.0)

        table.put("Enabled", DriverStation.isEnabled())
        table.put("Autonomous", DriverStation.isAutonomous())
        table.put("Test", DriverStation.isTest())
        table.put("EmergencyStop", DriverStation.isEStopped())
        table.put("FMSAttached", DriverStation.isFMSAttached())
        table.put("DSAttached", DriverStation.isDSAttached())

        # Log all joystick data for each port
        for i in range(DriverStation.kJoystickPorts):
            pref = _JOYSTICK_PREFIXES[i]
            connected = DriverStation.isJoystickConnected(i)
            table.put(pref + "Connected", connected)

            if connected:
                table.put(pref + "Name", DriverStation.getJoystickName(i).strip())
                table.put(pref + "Type", DriverStation.getJoystickType(i))
                table.put(pref + "Xbox", DriverStation.getJoystickIsXbox(i))
                table.put(pref + "ButtonCount", DriverStation.getStickButtonCount(i))
                table.put(pref + "ButtonValues", DriverStation.getStickButtons(i))

                povCount = DriverStation.getStickPOVCount(i)
                povValues = [DriverStation.getStickPOV(i, j) for j in range(povCount)]
                table.putValue(
                    pref + "POVs",
                    LogValue.withType(LogValue.LoggableType.IntegerArray, povValues),
                )

                axisCount = DriverStation.getStickAxisCount(i)
                axisValues = [DriverStation.getStickAxis(i, j) for j in range(axisCount)]
                axisTypes = [DriverStation.getJoystickAxisType(i, j) for j in range(axisCount)]

                table.putValue(
                    pref + "AxisValues",
                    LogValue.withType(LogValue.LoggableType.DoubleArray, axisValues),
                )
                table.put(pref + "AxisTypes", axisTypes)
            else:
                table.put(pref + "Name", "")
                table.put(pref + "Type", -1)
                table.put(pref + "Xbox", False)
                table.put(pref + "ButtonCount", 0)
                table.put(pref + "ButtonValues", 0)
                table.putValue(
                    pref + "POVs",
                    LogValue.withType(LogValue.LoggableType.IntegerArray, []),
                )
                table.putValue(
                    pref + "AxisValues",
                    LogValue.withType(LogValue.LoggableType.DoubleArray, []),
                )
                table.put(pref + "AxisTypes", [])

    @classmethod
    def loadFromTable(cls, table: LogTable) -> None:
        """
        Loads the state of the `DriverStation` from a `LogTable` for simulation.

        :param table: The `LogTable` from which to load the Driver Station data.
        """
        station_id = table.get("AllianceStation", 0)
        try:
            DriverStationSim.setAllianceStationId(AllianceStationID(station_id))
        except (ValueError, TypeError):
            pass

        DriverStationSim.setEventName(table.get("EventName", ""))
        DriverStationSim.setGameSpecificMessage(table.get("GameSpecificMessage", ""))
        DriverStationSim.setMatchNumber(table.get("MatchNumber", 0))
        DriverStationSim.setReplayNumber(table.get("ReplayNumber", 0))

        match_type_val = table.get("MatchType", 0)
        try:
            DriverStationSim.setMatchType(DriverStation.MatchType(match_type_val))
        except (ValueError, TypeError):
            pass

        DriverStationSim.setMatchTime(table.get("MatchTime", -1.0))

        DriverStationSim.setEnabled(table.get("Enabled", False))
        DriverStationSim.setAutonomous(table.get("Autonomous", False))
        DriverStationSim.setTest(table.get("Test", False))
        DriverStationSim.setEStop(table.get("EmergencyStop", False))
        DriverStationSim.setFmsAttached(table.get("FMSAttached", False))
        dsAttached = table.get("DSAttached", False)
        DriverStationSim.setDsAttached(dsAttached)

        # Restore joystick data for each port
        for i in range(DriverStation.kJoystickPorts):
            pref = _JOYSTICK_PREFIXES[i]
            connected = table.get(pref + "Connected", False)
            try:
                DriverStationSim.setJoystickIsConnected(i, connected)
            except AttributeError:
                pass

            if connected:
                buttonValues = table.get(pref + "ButtonValues", 0)
                DriverStationSim.setJoystickButtons(i, buttonValues)

                povValues = table.get(pref + "POVs", [])
                DriverStationSim.setJoystickPOVCount(i, len(povValues))
                for j, pov in enumerate(povValues):
                    DriverStationSim.setJoystickPOV(i, j, pov)

                axisValues = table.get(pref + "AxisValues", [])
                axisTypes = table.get(pref + "AxisTypes", [])

                DriverStationSim.setJoystickAxisCount(i, len(axisValues))
                for j, (axis_val, axis_type) in enumerate(zip(axisValues, axisTypes)):
                    DriverStationSim.setJoystickAxis(i, j, axis_val)
                    DriverStationSim.setJoystickAxisType(i, j, axis_type)

        # Notify driver station of updated data
        if dsAttached:
            DriverStationSim.notifyNewData()


