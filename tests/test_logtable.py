import pytest
from pykit.logtable import LogTable
from pykit.logvalue import LogValue


def test_logtable_put_and_get():
    table = LogTable(5000, "/RealOutputs")
    table.put("BatteryVoltage", 12.6)
    table.put("Enabled", True)
    table.put("LoopCount", 100)
    table.put("Status", "RUNNING")
    table.put("RawData", b"\x01\x02\x03\x04")
    table.put("Speeds", [1.0, 2.0, 3.0])

    assert table.getDouble("BatteryVoltage", 0.0) == 12.6
    assert table.getBoolean("Enabled", False) is True
    assert table.getInteger("LoopCount", 0) == 100
    assert table.getString("Status", "") == "RUNNING"
    assert table.getRaw("RawData", b"") == b"\x01\x02\x03\x04"
    assert table.getDoubleArray("Speeds", []) == [1.0, 2.0, 3.0]


def test_logtable_subtable():
    root = LogTable(1000, "/")
    drive_table = root.getSubTable("Drive")
    gyro_table = drive_table.getSubTable("Gyro")

    drive_table.put("Velocity", 4.2)
    gyro_table.put("Yaw", 180.0)

    assert root.getDouble("Drive/Velocity", 0.0) == 4.2
    assert root.getDouble("Drive/Gyro/Yaw", 0.0) == 180.0
    assert drive_table.getDouble("Velocity", 0.0) == 4.2
    assert gyro_table.getDouble("Yaw", 0.0) == 180.0


def test_logtable_clone():
    original = LogTable(3000, "/Outputs")
    original.put("Heading", 90.0)
    original.put("Ready", True)

    cloned = LogTable.clone(original)
    assert cloned.getTimestamp() == 3000
    assert cloned.prefix == "/Outputs"
    assert cloned.getDouble("Heading", 0.0) == 90.0
    assert cloned.getBoolean("Ready", False) is True

    # Mutate cloned without mutating original dictionary structure
    cloned.put("NewKey", "Val")
    assert "NewKey" not in original.getAll(False)
