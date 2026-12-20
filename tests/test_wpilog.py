import tempfile
from pathlib import Path

import pytest
import wpilog
from wpilib import RobotBase

from pykit.logtable import LogTable
from pykit.wpilog.usbdriveutil import USBDriveUtil
from pykit.wpilog.wpilogconstants import extra_header
from pykit.wpilog.wpilogreader import WPILOGReader, _parse_unit
from pykit.wpilog.wpilogwriter import AdvantageScopeOpenBehavior, WPILOGWriter


def test_wpilog_writer_and_reader_roundtrip():
    with tempfile.TemporaryDirectory() as tmpdir:
        log_path = str(Path(tmpdir) / "test.wpilog")
        writer = WPILOGWriter(log_path).with_advantage_scope_open_behavior(
            AdvantageScopeOpenBehavior.NEVER
        )
        writer.start()
        assert writer.get_file_fault() is False

        table1 = LogTable(1_000_000_000, "/")
        table1.put("BatteryVoltage", 12.6, unit="volts")
        table1.put("RobotEnabled", True)
        table1.put("MatchName", "Qualification 1")
        table1.put("RadioStatus", '{"rssi":-50}', type_str="json")
        writer.put_table(table1)

        table2 = LogTable(2_000_000_000, "/")
        table2.put("BatteryVoltage", 12.4, unit="volts")
        table2.put("RobotEnabled", True)
        table2.put("Drive/LeftEncoder", 1024)
        writer.put_table(table2)

        writer.close()

        reader = WPILOGReader(log_path)
        reader.start()

        read_table = LogTable(0, "/")
        assert reader.update_table(read_table) is True
        assert read_table.get_timestamp() == 1_000_000_000
        assert read_table.get_double("BatteryVoltage", 0.0) == 12.6
        assert read_table.get_all(False)["/BatteryVoltage"].unit == "volts"
        assert read_table.get_boolean("RobotEnabled", False) is True
        assert read_table.get_string("MatchName", "") == "Qualification 1"
        assert read_table.get_string("RadioStatus", "") == '{"rssi":-50}'
        assert read_table.get_all(False)["/RadioStatus"].custom_type == "json"

        assert reader.update_table(read_table) is True
        assert read_table.get_timestamp() == 2_000_000_000
        assert read_table.get_double("BatteryVoltage", 0.0) == 12.4
        assert read_table.get_integer("Drive/LeftEncoder", 0) == 1024
        assert reader.update_table(read_table) is False


def test_wpilog_reader_rejects_non_nanosecond_timestamp_unit():
    with tempfile.TemporaryDirectory() as tmpdir:
        log_path = str(Path(tmpdir) / "legacy_us.wpilog")
        raw_writer = wpilog.DataLogWriter(log_path, extra_header)
        ts_id = raw_writer.start("/Timestamp", "int64", '{"source":"PyKit"}', 0)
        raw_writer.append_integer(ts_id, 1000, 1000)
        raw_writer.flush()
        raw_writer.stop()

        reader = WPILOGReader(log_path)
        reader.start()
        with pytest.raises(RuntimeError, match="timestamp unit"):
            reader.update_table(LogTable(0, "/"))


def test_usb_drive_util_and_writer_mount_fault(monkeypatch):
    monkeypatch.setattr(RobotBase, "is_real", staticmethod(lambda: True))
    monkeypatch.setattr(RobotBase, "is_simulation", staticmethod(lambda: False))
    assert USBDriveUtil.get_usb_drive_prefix("/u/logs") == "/U"
    assert USBDriveUtil.normalize_usb_path("/u/logs") == "/U/logs"
    assert USBDriveUtil.get_usb_drive_prefix("/tmp/logs") is None

    monkeypatch.setattr(USBDriveUtil, "is_usb_mounted", staticmethod(lambda _p: False))
    writer = WPILOGWriter("/U/logs")
    writer.start()
    # Immediately unmounted -> waiting_for_mount; fast-forward mount timeout check
    writer._mount_wait_start_ns = 0
    writer.put_table(LogTable(20_000_000_000, "/"))
    assert writer.get_file_fault() is True
    writer.end()


def test_wpilog_writer_detects_in_place_list_mutation():
    with tempfile.TemporaryDirectory() as tmpdir:
        log_path = str(Path(tmpdir) / "mutated.wpilog")
        writer = WPILOGWriter(log_path).with_advantage_scope_open_behavior(
            AdvantageScopeOpenBehavior.NEVER
        )
        writer.start()

        speeds = [1.0, 2.0]
        table1 = LogTable(1_000_000_000, "/")
        table1.put("Speeds", speeds)
        writer.put_table(table1)

        speeds[0] = 5.0
        table2 = LogTable(2_000_000_000, "/")
        table2.put("Speeds", speeds)
        writer.put_table(table2)
        writer.close()

        reader = WPILOGReader(log_path)
        reader.start()
        read_table = LogTable(0, "/")
        assert reader.update_table(read_table) is True
        assert read_table.get_double_array("Speeds", []) == [1.0, 2.0]
        assert reader.update_table(read_table) is True
        assert read_table.get_double_array("Speeds", []) == [5.0, 2.0]


def test_wpilog_writer_nan_and_bool_int_type_change(capsys):
    with tempfile.TemporaryDirectory() as tmpdir:
        log_path = str(Path(tmpdir) / "nan_bool_int.wpilog")
        writer = WPILOGWriter(log_path).with_advantage_scope_open_behavior(
            AdvantageScopeOpenBehavior.NEVER
        )
        writer.start()

        t1 = LogTable(1_000_000_000, "/")
        t1.put("NaNVal", float("nan"))
        t1.put("NaNArr", [1.0, float("nan")])
        t1.put("FlagOrInt", 0)
        writer.put_table(t1)

        t2 = LogTable(2_000_000_000, "/")
        t2.put("NaNVal", float("nan"))
        t2.put("NaNArr", [1.0, float("nan")])
        t2.put("FlagOrInt", False)
        writer.put_table(t2)
        writer.close()

        captured = capsys.readouterr()
        assert "Type of /FlagOrInt changed" in captured.out

        raw_reader = wpilog.DataLogReader(log_path)
        entry_names: dict[int, str] = {}
        counts: dict[str, int] = {}
        for rec in raw_reader:
            if rec.is_start():
                sd = rec.get_start_data()
                entry_names[sd.entry] = sd.name
            elif not rec.is_control():
                name = entry_names.get(rec.get_entry(), "")
                counts[name] = counts.get(name, 0) + 1

        assert counts["/NaNVal"] == 1
        assert counts["/NaNArr"] == 1
        assert counts["/FlagOrInt"] == 1


def test_wpilog_json_unit_metadata_roundtrip():
    assert _parse_unit('{"source": "PyKit", "unit": "m/s"}') == "m/s"
    assert _parse_unit('{"source":"PyKit"}') is None
    assert _parse_unit("not json") is None

    special_unit = 'deg"s\\sec'
    updated_unit = "rad / s"
    with tempfile.TemporaryDirectory() as tmpdir:
        log_path = str(Path(tmpdir) / "units.wpilog")
        writer = WPILOGWriter(log_path).with_advantage_scope_open_behavior(
            AdvantageScopeOpenBehavior.NEVER
        )
        writer.start()

        t1 = LogTable(1_000_000_000, "/")
        t1.put("AngleRate", 1.25, unit=special_unit)
        writer.put_table(t1)

        t2 = LogTable(2_000_000_000, "/")
        t2.put("AngleRate", 2.5, unit=updated_unit)
        writer.put_table(t2)
        writer.close()

        reader = WPILOGReader(log_path)
        reader.start()
        read_table = LogTable(0, "/")
        assert reader.update_table(read_table) is True
        assert read_table.get_all(False)["/AngleRate"].unit == special_unit
        assert reader.update_table(read_table) is True
        assert read_table.get_all(False)["/AngleRate"].unit == updated_unit


def test_wpilog_auto_rename_sanitizes_event_and_avoids_collision():
    with tempfile.TemporaryDirectory() as tmpdir:
        writer = WPILOGWriter(tmpdir).with_advantage_scope_open_behavior(
            AdvantageScopeOpenBehavior.NEVER
        )
        writer.start()

        t1 = LogTable(1_000_000_000, "/")
        t1.put("DriverStation/EventName", "Week 1 / District: Event")
        writer.put_table(t1)
        first_name = writer.filename
        assert "/" not in first_name
        assert ":" not in first_name
        assert "week_1_district_event" in first_name

        # Create a second writer that would collide on the same target name
        writer2 = WPILOGWriter(tmpdir).with_advantage_scope_open_behavior(
            AdvantageScopeOpenBehavior.NEVER
        )
        writer2.random_identifier = writer.random_identifier
        writer2.start()
        writer2._log_date = writer._log_date
        t2 = LogTable(2_000_000_000, "/")
        t2.put("DriverStation/EventName", "Week 1 / District: Event")
        writer2.put_table(t2)

        assert writer2.filename != first_name
        assert writer2.filename.endswith("_1.wpilog")
        assert Path(tmpdir, first_name).exists()
        assert Path(tmpdir, writer2.filename).exists()

        writer.close()
        writer2.close()
