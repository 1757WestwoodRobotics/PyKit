import json
from pathlib import Path

import wpilog

from pykit.loggedrobot import LoggedRobot
from pykit.logger import Logger
from pykit.logtable import LogTable
from pykit.wpilog.wpilogreader import WPILOGReader
from pykit.wpilog.wpilogwriter import WPILOGWriter


def test_logtable_metadata_and_subtable() -> None:
    table = LogTable(1000)
    table.set_metadata("Console", "clearEmpty", True)
    table.set_metadata("Speed", "unit", "m/s")
    table.set_metadata("Invalid", "nan", float("nan"))
    assert table.get_metadata("Console") == {"clearEmpty": True}
    assert table.get_metadata("Invalid") is None

    sub = table.get_subtable("Drive")
    sub.set_metadata("Velocity", "unit", "rad/s")
    assert table.get_metadata("Drive/Velocity") == {"unit": "rad/s"}
    assert sub.get_all_metadata(True) == {"Velocity": {"unit": "rad/s"}}

    cloned = LogTable.clone(table)
    cloned.set_metadata("Console", "extra", 1)
    assert table.get_metadata("Console") == {"clearEmpty": True}
    assert cloned.get_metadata("Console") == {"clearEmpty": True, "extra": 1}


def test_wpilog_writer_generic_metadata(tmp_path: Path) -> None:
    log_path = tmp_path / "meta.wpilog"
    writer = WPILOGWriter(str(log_path))
    writer.start()

    t1 = LogTable(1_000_000)
    t1.put("Console", "hello")
    t1.set_metadata("Console", "clearEmpty", True)
    writer.put_table(t1)

    t2 = LogTable(2_000_000)
    t2.put("Console", "")
    t2.set_metadata("Console", "clearEmpty", True)
    writer.put_table(t2)

    t3 = LogTable(3_000_000)
    t3.put("Console", "hello")
    t3.set_metadata("Console", "clearEmpty", True)
    writer.put_table(t3)

    writer.end()

    reader = wpilog.DataLogReader(str(log_path))
    console_metadata = None
    console_values: list[str] = []
    console_id = None
    for record in reader:
        if record.is_start():
            start_data = record.get_start_data()
            if start_data.name == "/Console":
                console_id = start_data.entry
                console_metadata = json.loads(start_data.metadata)
        elif console_id is not None and record.get_entry() == console_id:
            console_values.append(record.get_string())

    assert console_metadata == {"source": "PyKit", "clearEmpty": True}
    assert console_values == ["hello", "", "hello"]


def test_logger_lossless_console_metadata() -> None:
    class _DummyRobot(LoggedRobot):
        def start_logger(self) -> None:
            Logger.start()

    Logger.reset()
    robot = _DummyRobot()
    robot.start_logger()
    try:
        assert Logger.output_table is not None
        meta = Logger.output_table.get_metadata("Console")
        assert meta is not None
        assert meta["clearEmpty"] is True
        assert isinstance(meta["detail"], str) and meta["detail"]
    finally:
        Logger.end()
        Logger.reset()


def test_wpilog_writer_and_reader_preserve_metadata(tmp_path: Path) -> None:
    log_path = tmp_path / "metadata_test.wpilog"

    writer = WPILOGWriter(str(log_path))
    writer.start()

    cycle1 = LogTable(1_000_000)
    cycle1.put("SystemStats/BatteryVoltage", 12.5, unit="volts")
    cycle1.set_metadata(
        "SystemStats/BatteryVoltage",
        "detail",
        "Main input voltage measured by Systemcore.",
    )
    cycle1.put("PowerDistribution/ChannelCurrent", [1.0, 2.0])
    cycle1.set_metadata("PowerDistribution/ChannelCurrent", "unit", "amps")
    cycle1.set_metadata(
        "PowerDistribution/ChannelCurrent",
        "detail",
        "Output current drawn on each power distribution channel.",
    )
    cycle1.put("RealOutputs/Console", "hello")
    cycle1.set_metadata("RealOutputs/Console", "clearEmpty", True)
    cycle1.set_metadata("RealOutputs/Console", "detail", "Captured console output.")
    cycle1.put("ReplayOutputs/Ignored", 42)
    cycle1.set_metadata("ReplayOutputs/Ignored", "detail", "Should not be replayed.")
    writer.put_table(LogTable.clone(cycle1))

    cycle2 = LogTable(2_000_000)
    cycle2.put("SystemStats/BatteryVoltage", 12.4, unit="volts")
    cycle2.set_metadata("SystemStats/BatteryVoltage", "detail", "Updated detail.")
    writer.put_table(LogTable.clone(cycle2))

    writer.end()

    raw_reader = wpilog.DataLogReader(str(log_path))
    timestamp_metadata = None
    for record in raw_reader:
        if record.is_start() and record.get_start_data().name == "/Timestamp":
            timestamp_metadata = json.loads(record.get_start_data().metadata)
            break

    assert timestamp_metadata is not None
    assert timestamp_metadata["unit"] == "nanoseconds"
    assert (
        timestamp_metadata["detail"]
        == "Monotonic timestamp at the start of each robot loop cycle (synchronized across robot code and replay)."
    )

    reader = WPILOGReader(str(log_path))
    reader.start()

    replayed = LogTable(0)
    assert reader.update_table(replayed)

    battery_meta = replayed.get_metadata("SystemStats/BatteryVoltage")
    assert battery_meta is not None
    assert battery_meta["detail"] == "Main input voltage measured by Systemcore."
    assert battery_meta["unit"] == "volts"
    assert "source" not in battery_meta

    channel_current_meta = replayed.get_metadata("PowerDistribution/ChannelCurrent")
    assert channel_current_meta is not None
    assert channel_current_meta["unit"] == "amps"
    assert (
        channel_current_meta["detail"]
        == "Output current drawn on each power distribution channel."
    )

    console_meta = replayed.get_metadata("RealOutputs/Console")
    assert console_meta is not None
    assert console_meta["clearEmpty"] is True
    assert console_meta["detail"] == "Captured console output."

    assert replayed.get_metadata("ReplayOutputs/Ignored") is None

    reader.update_table(replayed)
    updated_battery_meta = replayed.get_metadata("SystemStats/BatteryVoltage")
    assert updated_battery_meta is not None
    assert updated_battery_meta["detail"] == "Updated detail."

    reader.end()
