from dataclasses import dataclass, field
from enum import Enum
from typing import Optional, Tuple
import pytest

from pykit.autolog import autolog, autologgable_output, autolog_output, AutoLogOutputManager, AutoLogInputManager
from pykit.logtable import LogTable
from pykit.logvalue import LogValue


class RobotMode(Enum):
    DISABLED = 0
    TELEOP = 1
    AUTO = 2


@autolog
@dataclass
class SubSystemInputs:
    sensor_val: float = 12.34
    active: bool = True
    mode: RobotMode = RobotMode.TELEOP


@autolog
@dataclass
class ComplexInputs:
    voltage: float = 12.5
    currents: list[float] = field(default_factory=lambda: [1.1, 2.2, 3.3])
    counts: list[int] = field(default_factory=lambda: [100, 200])
    flags: list[bool] = field(default_factory=lambda: [True, False])
    labels: list[str] = field(default_factory=lambda: ["A", "B"])
    optional_speed: Optional[float] = 4.5
    coords: Tuple[float, float] = (10.0, 20.0)
    sub: SubSystemInputs = field(default_factory=SubSystemInputs)


@autologgable_output
class MockDriveSubsystem:
    def __init__(self):
        self.inputs = ComplexInputs()
        self.speed = 5.5

    @autolog_output(key="Drive/Speed", unit="m/s")
    def get_speed(self) -> float:
        return self.speed

    @autolog_output(key="Drive/IsActive")
    def is_active(self) -> bool:
        return self.speed > 0.0


def test_autolog_to_from_log_roundtrip():
    table = LogTable(1000, "/")
    original = ComplexInputs()
    original.voltage = 13.8
    original.optional_speed = 9.9
    original.sub.sensor_val = 99.9
    original.sub.mode = RobotMode.AUTO

    original.toLog(table, "/Inputs")

    # Verify table contents
    assert table.getDouble("/Inputs/voltage", 0.0) == 13.8
    assert table.getDouble("/Inputs/optional_speed", 0.0) == 9.9
    assert table.getDouble("/Inputs/sub/sensor_val", 0.0) == 99.9
    assert table.getString("/Inputs/sub/mode", "") == "AUTO"

    # Restore into fresh instance
    restored = ComplexInputs()
    restored.voltage = 0.0
    restored.optional_speed = None
    restored.sub.sensor_val = 0.0
    restored.sub.mode = RobotMode.DISABLED

    restored.fromLog(table, "/Inputs")

    assert restored.voltage == 13.8
    assert restored.optional_speed == 9.9
    assert restored.sub.sensor_val == 99.9
    assert restored.sub.mode == RobotMode.AUTO
    assert restored.currents == [1.1, 2.2, 3.3]
    assert restored.flags == [True, False]
    assert restored.coords == (10.0, 20.0)


def test_autolog_output_manager():
    table = LogTable(1000, "/RealOutputs")
    drive = MockDriveSubsystem()
    drive.speed = 7.2

    AutoLogOutputManager.publish_all(table)

    assert table.getDouble("/RealOutputs/Drive/Speed", 0.0) == 7.2
    assert table.getBoolean("/RealOutputs/Drive/IsActive", False) is True
