import json
from pathlib import Path

import wpilog

from pykit.loggedrobot import LoggedRobot
from pykit.logger import Logger
from pykit.logtable import LogTable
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
        assert Logger.output_table.get_metadata("Console") == {"clearEmpty": True}
    finally:
        Logger.end()
        Logger.reset()
