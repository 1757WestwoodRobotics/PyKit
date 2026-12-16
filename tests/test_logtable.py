from wpimath import Pose2d, Rotation2d

from pykit.logdatareceiver import LogDataReceiver
from pykit.logreplaysource import LogReplaySource
from pykit.logtable import LogTable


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
    assert LogDataReceiver().get_file_fault() is False
    assert LogReplaySource.timestamp_key == "/Timestamp"


def test_logtable_insert_failure_throttled_with_traceback(capsys, monkeypatch):
    from pykit import logtable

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
