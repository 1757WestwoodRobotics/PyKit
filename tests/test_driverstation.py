from pykit.inputs.loggableds import LoggedDriverStation
from pykit.logtable import LogTable
from wpilib import DriverStation
from wpilib.simulation import DriverStationSim


def test_driverstation_save_and_load():
    # Setup DriverStationSim mock inputs
    DriverStationSim.setMatchNumber(42)
    DriverStationSim.setEventName("NE District Championship")
    DriverStationSim.setGameSpecificMessage("LRL")
    DriverStationSim.setEnabled(True)
    DriverStationSim.setAutonomous(False)
    DriverStationSim.setDsAttached(True)
    DriverStationSim.setJoystickButtons(0, 5)
    DriverStationSim.setJoystickAxisCount(0, 2)
    DriverStationSim.setJoystickAxis(0, 0, 0.75)
    DriverStationSim.setJoystickAxis(0, 1, -0.5)

    DriverStationSim.notifyNewData()

    table = LogTable(2000, "/")
    LoggedDriverStation.saveToTable(table)

    # Verify table logged DriverStation data
    assert table.getInteger("MatchNumber", 0) == 42
    assert table.getString("EventName", "") == "NE District Championship"
    assert table.getString("GameSpecificMessage", "") == "LRL"
    assert table.getBoolean("Enabled", False) is True
    assert table.getBoolean("DSAttached", False) is True

    assert table.getBoolean("Joystick0/Connected", False) is True
    assert table.getInteger("Joystick0/ButtonValues", 0) == 5
    assert table.getDoubleArray("Joystick0/AxisValues", []) == [0.75, -0.5]

    # Clear simulation state and load from table
    DriverStationSim.setMatchNumber(0)
    DriverStationSim.setEventName("")
    DriverStationSim.setEnabled(False)
    DriverStationSim.notifyNewData()

    LoggedDriverStation.loadFromTable(table)

    assert DriverStation.getMatchNumber() == 42
    assert DriverStation.getEventName() == "NE District Championship"
    assert DriverStation.getGameSpecificMessage() == "LRL"
    assert DriverStation.isEnabled() is True
    assert DriverStation.isDSAttached() is True
    assert DriverStation.getStickButtons(0) == 5
