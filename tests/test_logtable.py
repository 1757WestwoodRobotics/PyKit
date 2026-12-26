from enum import Enum, IntEnum

import hal
import telemetry
import wpilib
from wpimath import Pose2d, Rotation2d
from wpiutil import Color, Color8Bit

from pykit import logtable
from pykit.logdatareceiver import LogDataReceiver
from pykit.logreplaysource import LogReplaySource
from pykit.logtable import LogTable
from pykit.logvalue import LogValue


class _IntakeMode(Enum):
    OFF = 0
    IN = 1
    OUT = 2


class _Priority(IntEnum):
    LOW = 1
    HIGH = 2


class _CustomTelemetry(telemetry.TelemetryLoggable):
    def get_telemetry_type(self) -> str:
        return "CustomTelem"

    def log_to(self, table: telemetry.TelemetryTable) -> None:
        table.log_unit("Velocity", 4.5, "meters per second")
        table.log("Active", True)


def test_logtable_put_and_get():
    table = LogTable(5_000_000, "/RealOutputs")
    table.put("BatteryVoltage", 12.6, unit="volts")
    table.put("Enabled", True)
    table.put("LoopCount", 100)
    table.put("Status", "RUNNING")
    table.put("RawData", b"\x01\x02\x03\x04")
    table.put("Speeds", [1.0, 2.0, 3.0])

    assert table.get_double("BatteryVoltage", 0.0) == 12.6
    assert table.get_boolean("Enabled", False) is True
    assert table.get_integer("LoopCount", 0) == 100
    assert table.get_string("Status", "") == "RUNNING"
    assert table.get_raw("RawData", b"") == b"\x01\x02\x03\x04"
    assert table.get_double_array("Speeds", []) == [1.0, 2.0, 3.0]


def test_logtable_subtable_and_wpistruct():
    root = LogTable(1_000_000, "/")
    drive_table = root.get_subtable("Drive")
    gyro_table = drive_table.get_subtable("Gyro")

    drive_table.put("Velocity", 4.2)
    gyro_table.put("Yaw", 180.0)
    pose = Pose2d(1.5, 2.5, Rotation2d(0.5))
    drive_table.put("Pose", pose)
    drive_table.put("Path", [pose, Pose2d(3.0, 4.0, Rotation2d(1.0))])

    assert root.get_double("Drive/Velocity", 0.0) == 4.2
    assert root.get_double("Drive/Gyro/Yaw", 0.0) == 180.0
    assert drive_table.get_double("Velocity", 0.0) == 4.2
    assert gyro_table.get_double("Yaw", 0.0) == 180.0
    assert "/.schema/struct:Pose2d" in root.get_all(False)
    assert root.get_raw("Drive/Pose", b"") != b""
    assert root.get_all(False)["/Drive/Path"].custom_type == "struct:Pose2d[]"


def test_logtable_clone_and_io_traits():
    original = LogTable(3_000_000, "/Outputs")
    original.put("Heading", 90.0)
    original.put("Ready", True)

    cloned = LogTable.clone(original)
    assert cloned.get_timestamp() == 3_000_000
    assert cloned.prefix == "/Outputs"
    assert cloned.get_double("Heading", 0.0) == 90.0
    assert cloned.get_boolean("Ready", False) is True

    cloned.put("NewKey", "Val")
    assert "NewKey" not in original.get_all(False)

    class _DummyReceiver(LogDataReceiver):
        def put_table(self, table: LogTable) -> None:
            pass

    assert _DummyReceiver().get_file_fault() is False
    assert LogReplaySource.timestamp_key == "/Timestamp"


def test_logtable_insert_failure_throttled_with_traceback(capsys, monkeypatch):
    logtable._last_insert_failure_times.clear()
    now = [100.0]
    monkeypatch.setattr(logtable.time, "monotonic", lambda: now[0])

    table = LogTable(1_000_000, "/")
    table.put("Val", 0)
    table.put("Val", 0.0)
    first_out = capsys.readouterr().out
    assert "Failed to insert 0.0 for /Val" in first_out
    assert "test_logtable_insert_failure_throttled_with_traceback" in first_out

    now[0] = 104.9
    table.put("Val", 0.0)
    assert capsys.readouterr().out == ""

    now[0] = 105.0
    table.put("Val", 0.0)
    assert "Failed to insert 0.0 for /Val" in capsys.readouterr().out


def test_logtable_extended_types_and_2d_arrays():
    root = LogTable(2_000_000, "/")
    table = root.get_subtable("RealOutputs")
    table.put("IgnoredNone", None)
    assert "/RealOutputs/IgnoredNone" not in root.get_all(False)

    table.put("Mode", _IntakeMode.IN)
    table.put("ModeList", [_IntakeMode.OFF, _IntakeMode.OUT])
    table.put("HalMode", hal.RobotMode.TELEOPERATED)
    assert table.get_string("Mode", "") == "IN"
    assert table.get_string("HalMode", "") == "TELEOPERATED"
    assert table.get_typed_list("ModeList", _IntakeMode, []) == [
        _IntakeMode.OFF,
        _IntakeMode.OUT,
    ]

    color = Color(0.5, 0.25, 0.75)
    color8 = Color8Bit(127, 63, 191)
    table.put("Color", color)
    table.put("Color8", color8)
    assert table.get_color("Color", Color.BLACK).hex_string() == color.hex_string()
    assert (
        table.get_color8bit("Color8", Color8Bit()).hex_string() == color8.hex_string()
    )
    table.put("ColorList", [color, Color.RED])
    assert [c.hex_string() for c in table.get_typed_list("ColorList", Color, [])] == [
        color.hex_string(),
        Color.RED.hex_string(),
    ]

    pose = Pose2d(1.0, 2.0, Rotation2d(0.5))
    table.put("RobotPose", pose)
    assert table.get_struct("RobotPose", Pose2d, Pose2d()) == pose
    table.put("PoseArray", (pose, Pose2d(3.0, 4.0, Rotation2d(1.0))))
    assert len(table.get_struct_array("PoseArray", Pose2d, [])) == 2

    # 2D arrays including byte[][] and leading/trailing empty rows
    table.put("RawPackets", [b"\x01\x02", b"\x03"])
    assert table.get_2d("RawPackets", bytes, []) == [b"\x01\x02", b"\x03"]

    table.put("Matrix", [[], [1.0, 2.5]])
    assert table.get_integer("Matrix/length", 0) == 2
    assert (
        root.get_all(False)["/RealOutputs/Matrix/0"].log_type
        == LogValue.LoggableType.DOUBLE_ARRAY
    )
    assert table.get_2d("Matrix", float, []) == [[], [1.0, 2.5]]

    table.put("PoseGrid", [[pose], []])
    assert table.get_2d("PoseGrid", Pose2d, []) == [[pose], []]


def test_logtable_clearing_2d_and_bytes_arrays():
    table = LogTable(1_000_000, "/RealOutputs")
    table.put("RawPackets", [b"\x01\x02", b"\x03"])
    table.put("RawPackets", [])
    assert table.get_2d("RawPackets", bytes, []) == []

    table.put("Matrix", [[1.0, 2.0], [3.0]])
    table.put("Matrix", [])
    assert table.get_2d("Matrix", float, []) == []

    table.put("Matrix", [[1.0, 2.0], [3.0]])
    table.put("Matrix", [[], []])
    assert table.get_2d("Matrix", float, []) == [[], []]


def test_logtable_int_enum_list_roundtrip():
    table = LogTable(1_000_000, "/")
    table.put("Priorities", [_Priority.LOW, _Priority.HIGH])
    assert table.get_typed_list("Priorities", _Priority, []) == [
        _Priority.LOW,
        _Priority.HIGH,
    ]


def test_logtable_telemetry_loggable_mechanism2d_and_field2d():
    mech = wpilib.Mechanism2d(2.0, 3.0)
    arm_root = mech.get_root("Pivot", 1.0, 0.5)
    arm_root.append_ligament("Arm", 0.8, 45.0)

    field = wpilib.Field2d()
    field.set_robot_pose(Pose2d(2.0, 3.0, Rotation2d(1.0)))

    custom = _CustomTelemetry()

    for table in (LogTable(1_000_000, "/"), LogTable(2_000_000, "/")):
        out = table.get_subtable("RealOutputs")
        out.put("Mech", mech)
        out.put("Field", field)
        out.put("Custom", custom)

        assert table.get_string("RealOutputs/Mech/.type", "") == "Mechanism2d"
        assert table.get_double_array("RealOutputs/Mech/dims", []) == [2.0, 3.0]
        assert table.get_string("RealOutputs/Mech/Pivot/Arm/.type", "") == "line"
        assert table.get_double("RealOutputs/Mech/Pivot/Arm/angle", 0.0) == 45.0

        assert table.get_string("RealOutputs/Field/.type", "") == "Field2d"
        assert "/.schema/struct:Pose2d" in table.get_all(False)
        assert len(out.get_struct_array("Field/Robot", Pose2d, [])) == 1

        assert table.get_string("RealOutputs/Custom/.type", "") == "CustomTelem"
        assert table.get_double("RealOutputs/Custom/Velocity", 0.0) == 4.5
        assert (
            table.get_all(False)["/RealOutputs/Custom/Velocity"].unit
            == "meters per second"
        )
        assert table.get_boolean("RealOutputs/Custom/Active", False) is True


def test_logtable_get_array_returns_shallow_copy():
    table = LogTable(1_000_000, "/")
    table.put("Bools", [True, False])
    table.put("Ints", [1, 2])
    table.put_value(
        "Floats", LogValue.with_type(LogValue.LoggableType.FLOAT_ARRAY, [1.5, 2.5])
    )
    table.put("Doubles", [3.5, 4.5])
    table.put("Strings", ["a", "b"])

    bools = table.get_boolean_array("Bools", [])
    bools.append(True)
    assert table.get_boolean_array("Bools", []) == [True, False]

    ints = table.get_integer_array("Ints", [])
    ints[0] = 99
    assert table.get_integer_array("Ints", []) == [1, 2]

    floats = table.get_float_array("Floats", [])
    floats.clear()
    assert table.get_float_array("Floats", []) == [1.5, 2.5]

    doubles = table.get_double_array("Doubles", [])
    doubles.append(9.9)
    assert table.get_double_array("Doubles", []) == [3.5, 4.5]

    strings = table.get_string_array("Strings", [])
    strings[0] = "z"
    assert table.get_string_array("Strings", []) == ["a", "b"]


def test_logtable_get_typed_list_type_mismatch_and_bytes():
    table = LogTable(1_000_000, "/")
    table.put("Num", 42)
    table.put("RawData", b"\x01\x02")
    table.put("RawPackets", [b"\x01\x02", b"\x03"])

    assert table.get_typed_list("Num", int, [99]) == [99]
    assert table.get_typed_list("Num", bool, [True]) == [True]
    assert table.get_typed_list("Num", float, [1.5]) == [1.5]
    assert table.get_typed_list("Num", str, ["fallback"]) == ["fallback"]
    assert table.get_typed_list("Num", Color, [Color.BLACK]) == [Color.BLACK]
    assert table.get_typed_list("Num", _IntakeMode, [_IntakeMode.OFF]) == [
        _IntakeMode.OFF
    ]
    pose = Pose2d()
    assert table.get_typed_list("Num", Pose2d, [pose]) == [pose]

    assert table.get_typed_list("RawData", bytes, [b"\xff"]) == [b"\xff"]
    assert table.get_typed_list("RawPackets", bytes, []) == [b"\x01\x02", b"\x03"]


def test_logtable_telemetry_set_property_does_not_mutate_cloned_snapshot():
    table = LogTable(1_000_000, "/")
    table.put("Custom", _CustomTelemetry())
    snapshot = LogTable.clone(table)

    backend = logtable._bridge_backend
    assert backend is not None
    entry = logtable._LogTableTelemetryEntry("Velocity", backend)
    entry.full_key = "/Custom/Velocity"
    backend.active_table = table
    try:
        entry.set_property("unit", '"radians"')
    finally:
        backend.active_table = None

    assert snapshot.get_all(False)["/Custom/Velocity"].unit == "meters per second"
    assert table.get_all(False)["/Custom/Velocity"].unit == "radians"


def test_logtable_put_value_mismatch_message_includes_types(capsys):
    LogTable.clear_caches()
    table = LogTable(1_000_000, "/")
    table.put("Val", 0)
    table.put("Val", 0.0)
    out = capsys.readouterr().out
    assert "Failed to insert 0.0 for /Val" in out
    assert "attempted LoggableType.DOUBLE" in out
    assert "type is LoggableType.INTEGER" in out


def test_logtable_clear_caches():
    table = LogTable(1_000_000, "/")
    table.put("CustomCacheTest", _CustomTelemetry())
    field = wpilib.Field2d()
    field.set_robot_pose(Pose2d(1.0, 2.0, Rotation2d(0.5)))
    table.put("FieldCacheTest", field)
    table.put("Val", 0)
    table.put("Val", 0.0)

    assert logtable._last_insert_failure_times
    assert logtable._bridge_backend is not None
    assert logtable._bridge_backend.type_cache
    assert logtable._bridge_backend.schema_cache

    LogTable.clear_caches()
    assert not logtable._last_insert_failure_times
    assert not logtable._bridge_backend.type_cache
    assert not logtable._bridge_backend.schema_cache

    # Re-logging at the same key after clear_caches must still emit .type and schemas
    t2 = LogTable(2_000_000, "/")
    t2.put("FieldCacheTest", field)
    assert t2.get_string("FieldCacheTest/.type", "") == "Field2d"
    assert "/.schema/struct:Pose2d" in t2.data
    assert t2.get_struct_array("FieldCacheTest/Robot", Pose2d, []) == [
        Pose2d(1.0, 2.0, Rotation2d(0.5))
    ]


def test_logtable_get_typed_list_float_array():
    table = LogTable(1_000_000, "/")
    table.put_value(
        "Floats", LogValue.with_type(LogValue.LoggableType.FLOAT_ARRAY, [1.5, 2.5])
    )
    assert table.get_typed_list("Floats", float, []) == [1.5, 2.5]


def test_logtable_persistent_reuse_and_type_safety(capsys):
    LogTable.clear_caches()
    table = LogTable(1_000_000, "/")
    table.put("Num", 1.5, unit="m")
    table.put("Arr", [1.0, 2.0])
    table.put("NaN", float("nan"))
    table.put("Pose", Pose2d(1.0, 2.0, Rotation2d(0.5)))
    table.put("IntFlag", 0)

    first_num = table.data["/Num"]
    first_arr = table.data["/Arr"]
    first_nan = table.data["/NaN"]
    first_pose = table.data["/Pose"]

    # Unchanged values reuse the exact LogValue instance; cloned snapshots stay safe.
    table.put("Num", 1.5, unit="m")
    table.put("Arr", [1.0, 2.0])
    table.put("NaN", float("nan"))
    table.put("Pose", Pose2d(1.0, 2.0, Rotation2d(0.5)))
    assert table.data["/Num"] is first_num
    assert table.data["/Arr"] is first_arr
    assert table.data["/NaN"] is first_nan
    assert table.data["/Pose"] is first_pose

    # Unit change with identical value creates a new LogValue without mutating old snapshot.
    table.put("Num", 1.5, unit="ft")
    assert table.data["/Num"] is not first_num
    assert first_num.unit == "m"
    assert table.data["/Num"].unit == "ft"

    # bool vs int (0 vs False) must still report type mismatch.
    table.put("IntFlag", False)
    assert "Failed to insert False for /IntFlag" in capsys.readouterr().out
    assert table.data["/IntFlag"].log_type == LogValue.LoggableType.INTEGER


def test_logtable_int_to_float_widening_empty_typed_list_and_corrupt_struct():
    table = LogTable(1_000_000, "/")
    table.put("ScalarInt", 7)
    table.put("IntList", [1, 2])
    assert table.get_double("ScalarInt", 0.0) == 7.0
    assert table.get_double_array("IntList", []) == [1.0, 2.0]
    assert table.get_typed_list("IntList", float, []) == [1.0, 2.0]

    # Explicit typed empty list via put_value is preserved on first frame
    table.put_value(
        "EmptyFloats", LogValue.with_type(LogValue.LoggableType.DOUBLE_ARRAY, [])
    )
    assert "/EmptyFloats" in table.data
    assert table.get_double_array("EmptyFloats", [9.0]) == []

    # Corrupt struct payload falls back to default instead of crashing
    table.put_value(
        "BadPose",
        LogValue.with_type(LogValue.LoggableType.RAW, b"\x01\x02", "struct:Pose2d"),
    )
    fallback = Pose2d(3.0, 4.0, Rotation2d())
    assert table.get_struct("BadPose", Pose2d, fallback) == fallback
