from dataclasses import dataclass, field
from enum import Enum
from typing import Optional, Tuple

from wpimath import Pose2d, Rotation2d

from pykit.autolog import (
    AutoLogInputManager,
    AutoLogOutputManager,
    autolog,
    autolog_output,
    autologgable_output,
)
from pykit.logtable import LogTable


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
    optional_pep604: float | None = 1.5
    coords: Tuple[float, float] = (10.0, 20.0)
    pose: Pose2d = field(default_factory=lambda: Pose2d(1.0, 2.0, Rotation2d(0.25)))
    waypoints: list[Pose2d] = field(
        default_factory=lambda: [Pose2d(0.5, 0.5, Rotation2d(0.0))]
    )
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
    table = LogTable(1_000_000, "/")
    original = ComplexInputs()
    original.voltage = 13.8
    original.optional_speed = 9.9
    original.optional_pep604 = 8.8
    original.pose = Pose2d(4.0, 5.0, Rotation2d(1.0))
    original.waypoints = [Pose2d(1.0, 1.0, Rotation2d(0.5))]
    original.sub.sensor_val = 99.9
    original.sub.mode = RobotMode.AUTO

    original.to_log(table, "/Inputs")

    assert table.get_double("/Inputs/voltage", 0.0) == 13.8
    assert table.get_double("/Inputs/optional_speed", 0.0) == 9.9
    assert table.get_double("/Inputs/sub/sensor_val", 0.0) == 99.9
    assert table.get_string("/Inputs/sub/mode", "") == "AUTO"

    restored = ComplexInputs()
    restored.voltage = 0.0
    restored.optional_speed = None
    restored.optional_pep604 = None
    restored.pose = Pose2d()
    restored.waypoints = []
    restored.sub.sensor_val = 0.0
    restored.sub.mode = RobotMode.DISABLED

    restored.from_log(table, "/Inputs")

    assert restored.voltage == 13.8
    assert restored.optional_speed == 9.9
    assert restored.optional_pep604 == 8.8
    assert original in AutoLogInputManager.get_inputs()
    assert restored.pose == original.pose
    assert restored.waypoints == original.waypoints
    assert restored.sub.sensor_val == 99.9
    assert restored.sub.mode == RobotMode.AUTO
    assert restored.currents == [1.1, 2.2, 3.3]
    assert restored.flags == [True, False]
    assert restored.coords == (10.0, 20.0)


def test_autolog_output_manager():
    root = LogTable(1_000_000, "/")
    table = root.get_subtable("RealOutputs")
    drive = MockDriveSubsystem()
    drive.speed = 7.2

    AutoLogOutputManager.publish_all(table)

    assert table.get_double("Drive/Speed", 0.0) == 7.2
    assert table.get_boolean("Drive/IsActive", False) is True
    assert "/RealOutputs/Drive/Speed" in root.data
    assert "/RealOutputs//RealOutputs/Drive/Speed" not in root.data
    assert "/RealOutputs/RealOutputs/Drive/Speed" not in root.data
