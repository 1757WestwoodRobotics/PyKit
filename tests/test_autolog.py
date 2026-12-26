from dataclasses import dataclass, field
from enum import Enum
import gc
from typing import Optional, Tuple, Union

from wpimath import Pose2d, Rotation2d
from wpiutil import Color, Color8Bit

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
    led_color: Color = field(default_factory=lambda: Color.from_string("#7F3FBF"))
    led_color8: Color8Bit = field(default_factory=lambda: Color8Bit(10, 20, 30))
    raw_blob: bytes = b"\x01\x02"
    modes: list[RobotMode] = field(default_factory=lambda: [RobotMode.TELEOP])
    packets: list[bytes] = field(default_factory=lambda: [b"a", b"bb"])
    matrix: list[list[float]] = field(default_factory=lambda: [[1.0, 2.0], [3.0]])
    pose_grid: list[list[Pose2d]] = field(
        default_factory=lambda: [[Pose2d(1.0, 2.0, Rotation2d(0.0))], []]
    )


@autologgable_output
class MockDriveSubsystem:
    def __init__(self):
        self.inputs = ComplexInputs()
        self.speed = 5.5
        self.color = Color.RED

    @autolog_output(key="Drive/Speed", unit="m/s")
    def get_speed(self) -> float:
        return self.speed

    @autolog_output(key="Drive/IsActive")
    def is_active(self) -> bool:
        return self.speed > 0.0

    @autolog_output(key="Drive/Mode")
    def get_mode(self) -> RobotMode:
        return RobotMode.AUTO

    @autolog_output(key="Drive/StatusColor")
    def get_color(self) -> Color:
        return self.color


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
    original.led_color = Color(0.25, 0.5, 0.75)
    original.led_color8 = Color8Bit(64, 128, 192)
    original.raw_blob = b"\xaa\xbb"
    original.modes = [RobotMode.DISABLED, RobotMode.AUTO]
    original.packets = [b"x", b"yz"]
    original.matrix = [[4.0], [5.0, 6.0]]
    original.pose_grid = [[Pose2d(2.0, 3.0, Rotation2d(0.5))], []]

    original.to_log(table, "/Inputs")  # pylint: disable=no-member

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
    restored.led_color = Color.BLACK
    restored.led_color8 = Color8Bit()
    restored.raw_blob = b""
    restored.modes = []
    restored.packets = []
    restored.matrix = []
    restored.pose_grid = []

    restored.from_log(table, "/Inputs")  # pylint: disable=no-member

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
    assert restored.led_color.hex_string() == original.led_color.hex_string()
    assert restored.led_color8.hex_string() == original.led_color8.hex_string()
    assert restored.raw_blob == b"\xaa\xbb"
    assert restored.modes == [RobotMode.DISABLED, RobotMode.AUTO]
    assert restored.packets == [b"x", b"yz"]
    assert restored.matrix == [[4.0], [5.0, 6.0]]
    assert restored.pose_grid == original.pose_grid


def test_autolog_output_manager():
    root = LogTable(1_000_000, "/")
    table = root.get_subtable("RealOutputs")
    drive = MockDriveSubsystem()
    drive.speed = 7.2

    AutoLogOutputManager.publish_all(table)

    assert table.get_double("Drive/Speed", 0.0) == 7.2
    assert table.get_boolean("Drive/IsActive", False) is True
    assert table.get_string("Drive/Mode", "") == "AUTO"
    assert table.get_string("Drive/StatusColor", "") == Color.RED.hex_string()
    assert "/RealOutputs/Drive/Speed" in root.data
    assert "/RealOutputs//RealOutputs/Drive/Speed" not in root.data
    assert "/RealOutputs/RealOutputs/Drive/Speed" not in root.data


def test_autolog_output_manager_does_not_double_publish_nested_subsystem():
    @autologgable_output
    class _ChildSubsystem:
        def __init__(self) -> None:
            self.calls = 0

        @autolog_output(key="Child/Value")
        def get_value(self) -> float:
            self.calls += 1
            return 4.2

    @autologgable_output
    class _ParentContainer:
        def __init__(self) -> None:
            self.child = _ChildSubsystem()

    table = LogTable(1_000_000, "/RealOutputs/")
    parent = _ParentContainer()
    parent.child.calls = 0

    AutoLogOutputManager.publish_all(table)

    assert table.get_double("Child/Value", 0.0) == 4.2
    assert parent.child.calls == 1


def test_autolog_optional_primitives_presence_and_reset():
    @autolog
    @dataclass
    class OptionalPrimitives:
        opt_bool: Optional[bool] = None
        opt_int: Optional[int] = None
        opt_float: float | None = None
        opt_str: str | None = None

    empty_table = LogTable(1_000_000, "/")
    target = OptionalPrimitives()
    target.from_log(empty_table, "/Inputs")  # pylint: disable=no-member
    assert target.opt_bool is None
    assert target.opt_int is None
    assert target.opt_float is None
    assert target.opt_str is None

    populated = OptionalPrimitives(
        opt_bool=True, opt_int=42, opt_float=3.5, opt_str="hi"
    )
    populated_table = LogTable(2_000_000, "/")
    populated.to_log(populated_table, "/Inputs")  # pylint: disable=no-member
    target.from_log(populated_table, "/Inputs")  # pylint: disable=no-member
    assert target.opt_bool is True
    assert target.opt_int == 42
    assert target.opt_float == 3.5
    assert target.opt_str == "hi"

    # Becoming None (absent from table.data) must reset non-None fields back to None
    target.from_log(empty_table, "/Inputs")  # pylint: disable=no-member
    assert target.opt_bool is None
    assert target.opt_int is None
    assert target.opt_float is None
    assert target.opt_str is None


def test_autolog_multi_type_union():
    @autolog
    @dataclass
    class UnionInputs:
        num: int | float = 0
        mixed: Union[int, str, None] = None
        color_or_text: Color | str = ""

    # int variant
    t1 = LogTable(1_000_000, "/")
    src = UnionInputs(num=7, mixed=99, color_or_text=Color.RED)
    src.to_log(t1, "/Inputs")  # pylint: disable=no-member

    dst = UnionInputs(num=0.0, mixed="old", color_or_text="old")
    dst.from_log(t1, "/Inputs")  # pylint: disable=no-member
    assert dst.num == 7 and isinstance(dst.num, int)
    assert dst.mixed == 99 and isinstance(dst.mixed, int)
    assert isinstance(dst.color_or_text, Color)
    assert dst.color_or_text.hex_string() == Color.RED.hex_string()

    # float / str / None variants
    t2 = LogTable(2_000_000, "/")
    src2 = UnionInputs(num=2.5, mixed="hello", color_or_text="plain")
    src2.to_log(t2, "/Inputs")  # pylint: disable=no-member
    dst.from_log(t2, "/Inputs")  # pylint: disable=no-member
    assert dst.num == 2.5 and isinstance(dst.num, float)
    assert dst.mixed == "hello"
    assert dst.color_or_text == "plain"

    t3 = LogTable(3_000_000, "/")
    src3 = UnionInputs(num=1, mixed=None, color_or_text="x")
    src3.to_log(t3, "/Inputs")  # pylint: disable=no-member
    dst.from_log(t3, "/Inputs")  # pylint: disable=no-member
    assert dst.mixed is None


def test_autolog_nested_none_field():
    @autolog
    @dataclass
    class ParentWithOptionalNested:
        sub: SubSystemInputs | None = None

    table = LogTable(1_000_000, "/")
    src = ParentWithOptionalNested(
        sub=SubSystemInputs(sensor_val=77.7, active=False, mode=RobotMode.AUTO)
    )
    src.to_log(table, "/Inputs")  # pylint: disable=no-member

    dst = ParentWithOptionalNested(sub=None)
    dst.from_log(table, "/Inputs")  # pylint: disable=no-member
    assert dst.sub is not None
    assert dst.sub.sensor_val == 77.7
    assert dst.sub.active is False
    assert dst.sub.mode == RobotMode.AUTO

    # Reset back to None when absent in log
    empty_table = LogTable(2_000_000, "/")
    dst.from_log(empty_table, "/Inputs")  # pylint: disable=no-member
    assert dst.sub is None


def test_autologgable_output_mro_and_stacked_property():
    @autologgable_output
    class BaseOutput:
        @autolog_output(key="MRO/BaseVal")
        def get_base(self) -> int:
            return 10

        @property
        @autolog_output(key="MRO/PropAbove", unit="meters")
        def prop_above(self) -> float:
            return 2.5

        @autolog_output(key="MRO/PropBelow")
        @property
        def prop_below(self) -> float:
            return 3.5

    class UndecoratedSubclass(BaseOutput):
        def get_base(self) -> int:
            return 20

    sub = UndecoratedSubclass()
    root = LogTable(1_000_000, "/")
    table = root.get_subtable("RealOutputs")
    AutoLogOutputManager.publish_all(table, [sub])

    assert table.get_integer("MRO/BaseVal", 0) == 20
    assert table.get_double("MRO/PropAbove", 0.0) == 2.5
    assert root.get_all(False)["/RealOutputs/MRO/PropAbove"].unit == "meters"
    assert table.get_double("MRO/PropBelow", 0.0) == 3.5


def test_autolog_output_manager_weak_identity_tracking():
    eq_calls = 0

    @autologgable_output
    class EqHostileOutput:
        __hash__ = None

        def __init__(self, val: int) -> None:
            self.val = val

        def __eq__(self, other: object) -> bool:
            nonlocal eq_calls
            eq_calls += 1
            raise AssertionError("__eq__ must not be called for registration")

        @autolog_output(key="Weak/Val")
        def get_val(self) -> int:
            return self.val

    AutoLogOutputManager.registered_instances.clear()
    obj = EqHostileOutput(5)
    obj_id = id(obj)
    assert eq_calls == 0
    assert obj_id in AutoLogOutputManager.registered_instances

    del obj
    gc.collect()
    assert obj_id not in AutoLogOutputManager.registered_instances


def test_autolog_optional_empty_2d_and_bytes_lists_replay():
    @autolog
    @dataclass
    class Optional2DInputs:
        matrix: Optional[list[list[float]]] = field(default_factory=list)
        packets: Optional[list[bytes]] = field(default_factory=list)

    t1 = LogTable(1_000_000, "/")
    src = Optional2DInputs(matrix=[], packets=[])
    src.to_log(t1, "/Inputs")  # pylint: disable=no-member
    assert t1.get_integer("/Inputs/matrix/length", -1) == 0
    assert t1.get_integer("/Inputs/packets/length", -1) == 0

    dst = Optional2DInputs(matrix=[[1.0]], packets=[b"a"])
    dst.from_log(t1, "/Inputs")  # pylint: disable=no-member
    assert dst.matrix == []
    assert dst.packets == []

    # Absent from table resets Optional fields back to None
    empty_table = LogTable(2_000_000, "/")
    dst.from_log(empty_table, "/Inputs")  # pylint: disable=no-member
    assert dst.matrix is None
    assert dst.packets is None


def test_autolog_input_manager_releases_dropped_instances():
    @autolog
    @dataclass
    class EphemeralInputs:
        val: int = 1

    AutoLogInputManager.logged_classes.clear()
    AutoLogInputManager._unweakrefable_classes.clear()

    kept = EphemeralInputs(10)
    dropped = EphemeralInputs(20)
    dropped_id = id(dropped)
    assert id(kept) in AutoLogInputManager.logged_classes
    assert dropped_id in AutoLogInputManager.logged_classes
    assert kept in AutoLogInputManager.get_inputs()

    del dropped
    gc.collect()
    assert dropped_id not in AutoLogInputManager.logged_classes
    assert AutoLogInputManager.get_inputs() == [kept]


def test_autolog_int_logged_into_float_and_list_float_fields():
    @autolog
    @dataclass
    class FloatInputs:
        speed: float = 9.5
        gains: list[float] = field(default_factory=lambda: [1.5])
        opt_speed: float | str = "unset"

    table = LogTable(1_000_000, "/")
    src = FloatInputs(speed=0, gains=[0, 2], opt_speed=3)
    src.to_log(table, "/Inputs")  # pylint: disable=no-member

    dst = FloatInputs()
    dst.from_log(table, "/Inputs")  # pylint: disable=no-member
    assert dst.speed == 0.0 and isinstance(dst.speed, float)
    assert dst.gains == [0.0, 2.0]
    assert dst.opt_speed == 3.0 and isinstance(dst.opt_speed, float)


def test_autolog_output_default_keys_template_and_staticmethod():
    @autologgable_output
    class ModuleOutput:
        def __init__(self, name: str, value: float) -> None:
            self.name = name
            self.value = value

        @autolog_output
        def get_wheel_speed(self) -> float:
            return self.value

        @autolog_output(unit="meters")
        @property
        def position(self) -> float:
            return self.value * 2.0

        @autolog_output(key="Module/{name}/Active")
        def is_active(self) -> bool:
            return self.value > 0.0

        @autolog_output(key="Module/StaticCount")
        @staticmethod
        def get_count() -> int:
            return 4

        @staticmethod
        @autolog_output(key="Module/StaticBelow")
        def get_below() -> int:
            return 7

    m0 = ModuleOutput("FL", 1.5)
    m1 = ModuleOutput("FR", 0.0)
    root = LogTable(1_000_000, "/")
    table = root.get_subtable("RealOutputs")
    AutoLogOutputManager.publish_all(table, [m0, m1])

    assert table.get_double("ModuleOutput/WheelSpeed", 0.0) == 0.0
    assert table.get_double("ModuleOutput/Position", 0.0) == 0.0
    assert root.get_all(False)["/RealOutputs/ModuleOutput/Position"].unit == "meters"
    assert table.get_boolean("Module/FL/Active", False) is True
    assert table.get_boolean("Module/FR/Active", True) is False
    assert table.get_integer("Module/StaticCount", 0) == 4
    assert table.get_integer("Module/StaticBelow", 0) == 7


def test_autolog_nested_lookup_avoids_full_table_scan(monkeypatch):
    @autolog
    @dataclass
    class Leaf:
        x: float = 0.0

    @autolog
    @dataclass
    class Branch:
        leaf: Optional[Leaf] = None

    table = LogTable(1_000_000, "/")
    Branch(leaf=Leaf(x=2.5)).to_log(table, "/Inputs")  # pylint: disable=no-member
    table.put("/Unrelated/Other", 123)

    class _NoIterDict(dict):
        def __iter__(self):
            raise AssertionError("nested from_log must not iterate table.data")

    monkeypatch.setattr(table, "data", _NoIterDict(table.data))

    dst = Branch()
    dst.from_log(table, "/Inputs")  # pylint: disable=no-member
    assert dst.leaf is not None
    assert dst.leaf.x == 2.5

    # Absent nested fields still reset Optional nested object back to None
    empty_no_iter = _NoIterDict()
    monkeypatch.setattr(table, "data", empty_no_iter)
    dst.from_log(table, "/Inputs")  # pylint: disable=no-member
    assert dst.leaf is None
