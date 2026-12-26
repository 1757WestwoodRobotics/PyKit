import lzma
import tempfile
from pathlib import Path

import pytest
import wpilog
from wpilib import RobotBase
from wpimath import Pose2d, Rotation2d

from pykit.logtable import LogTable
from pykit.logvalue import LogValue
from pykit.wpilog.usbdriveutil import USBDriveUtil
from pykit.wpilog.wpilogconstants import extra_header
from pykit.wpilog.wpilogencoder import WPILOGEncoder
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


def test_wpilogxz_all_types_roundtrip_and_helpers(capsys):
    assert (
        WPILOGWriter.add_path_suffix("/logs/run.wpilogxz", "_sim")
        == "/logs/run_sim.wpilogxz"
    )
    assert (
        WPILOGWriter.add_path_suffix("/logs/run.wpilog", "_sim")
        == "/logs/run_sim.wpilog"
    )

    with tempfile.TemporaryDirectory() as tmpdir:
        log_path = str(Path(tmpdir) / "all_types.wpilogxz")
        writer = (
            WPILOGWriter(log_path)
            .with_xz_compression_preset(99)
            .with_advantage_scope_open_behavior(AdvantageScopeOpenBehavior.NEVER)
        )
        assert "clamping to 9" in capsys.readouterr().out.lower()
        writer.with_xz_compression_preset(0)
        writer.start()
        assert writer.get_file_fault() is False

        t1 = LogTable(1_000_000_000, "/")
        t1.put("Raw", b"\x00\x01\xff")
        t1.put("Bool", True)
        t1.put("Int", -123456789)
        t1.put_value("Float", LogValue.with_type(LogValue.LoggableType.FLOAT, 1.25))
        t1.put("Double", 3.5, unit="meters")
        t1.put("Str", "hello")
        t1.put("Json", '{"ok":true}', type_str="json")
        t1.put("BoolArr", [True, False, True])
        t1.put("IntArr", [1, -2, 3])
        t1.put_value(
            "FloatArr",
            LogValue.with_type(LogValue.LoggableType.FLOAT_ARRAY, [1.5, 2.5]),
        )
        t1.put("DoubleArr", [4.5, 5.5])
        t1.put("StrArr", ["a", "bc", ""])
        t1.put("Pose", Pose2d(1.5, 2.5, Rotation2d(0.5)))
        writer.put_table(t1)

        t2 = LogTable(2_000_000_000, "/")
        t2.put("Double", 7.25, unit="rad")
        writer.put_table(t2)
        writer.close()

        assert Path(log_path).exists()
        raw_bytes = Path(log_path).read_bytes()
        assert raw_bytes[:6] == b"\xfd7zXZ\x00"

        reader = WPILOGReader(log_path)
        reader.start()

        out = LogTable(0, "/")
        assert reader.update_table(out) is True
        assert out.get_timestamp() == 1_000_000_000
        assert out.get_raw("Raw", b"") == b"\x00\x01\xff"
        assert out.get_boolean("Bool", False) is True
        assert out.get_integer("Int", 0) == -123456789
        assert out.get_float("Float", 0.0) == pytest.approx(1.25)
        assert out.get_double("Double", 0.0) == 3.5
        assert out.get_all(False)["/Double"].unit == "meters"
        assert out.get_string("Str", "") == "hello"
        assert out.get_all(False)["/Json"].custom_type == "json"
        assert out.get_boolean_array("BoolArr", []) == [True, False, True]
        assert out.get_integer_array("IntArr", []) == [1, -2, 3]
        assert out.get_float_array("FloatArr", []) == pytest.approx([1.5, 2.5])
        assert out.get_double_array("DoubleArr", []) == [4.5, 5.5]
        assert out.get_string_array("StrArr", []) == ["a", "bc", ""]
        assert out.get_struct("Pose", Pose2d, Pose2d()) == Pose2d(
            1.5, 2.5, Rotation2d(0.5)
        )

        assert reader.update_table(out) is True
        assert out.get_timestamp() == 2_000_000_000
        assert out.get_double("Double", 0.0) == 7.25
        assert out.get_all(False)["/Double"].unit == "rad"
        assert reader.update_table(out) is False


def test_wpilogxz_auto_rename_and_toggle_compression():
    with tempfile.TemporaryDirectory() as tmpdir:
        writer = (
            WPILOGWriter(tmpdir)
            .with_xz_compression_preset(0)
            .with_advantage_scope_open_behavior(AdvantageScopeOpenBehavior.NEVER)
        )
        assert writer.filename.endswith(".wpilogxz")
        writer.start()
        t1 = LogTable(1_000_000_000, "/")
        t1.put("DriverStation/EventName", "Finals")
        writer.put_table(t1)
        assert writer.filename.endswith("_finals.wpilogxz")
        assert Path(tmpdir, writer.filename).exists()
        writer.close()

        uncompressed = (
            WPILOGWriter(tmpdir)
            .with_xz_compression_preset(1)
            .with_no_compression()
            .with_advantage_scope_open_behavior(AdvantageScopeOpenBehavior.NEVER)
        )
        assert uncompressed.filename.endswith(".wpilog")


def test_wpilogxz_truncated_stream_recovery():
    with tempfile.TemporaryDirectory() as tmpdir:
        log_path = Path(tmpdir) / "truncated.wpilogxz"
        enc = WPILOGEncoder(str(log_path), extra_header, preset=0)
        ts_id = enc.start(
            "/Timestamp", "int64", '{"source":"PyKit","unit":"nanoseconds"}', 0
        )
        val_id = enc.start("/Counter", "int64", '{"source":"PyKit"}', 0)
        enc.append_integer(ts_id, 1_000_000_000, 1_000_000_000)
        enc.append_integer(val_id, 10, 1_000_000_000)
        enc._rotate_xz_stream()
        enc.append_integer(ts_id, 2_000_000_000, 2_000_000_000)
        enc.append_integer(val_id, 20, 2_000_000_000)
        enc.stop()

        # Truncate inside the second XZ stream; first stream should still replay cleanly.
        data = log_path.read_bytes()
        assert len(lzma.decompress(data)) > 0
        log_path.write_bytes(data[:-8])

        reader = WPILOGReader(str(log_path))
        reader.start()
        out = LogTable(0, "/")
        assert reader.update_table(out) is True
        assert out.get_timestamp() == 1_000_000_000
        assert out.get_integer("Counter", 0) == 10


def test_wpilog_reader_replays_non_microsecond_nanosecond_timestamps():
    with tempfile.TemporaryDirectory() as tmpdir:
        log_path = str(Path(tmpdir) / "ns_unaligned.wpilog")
        writer = WPILOGWriter(log_path).with_advantage_scope_open_behavior(
            AdvantageScopeOpenBehavior.NEVER
        )
        writer.start()

        timestamps = [1_000_000_123, 1_020_000_456, 1_040_000_789]
        for idx, ts in enumerate(timestamps):
            table = LogTable(ts, "/")
            table.put("RealOutputs/Val", float(idx + 1))
            table.put("TunableInputs/Gain", float(idx + 10))
            writer.put_table(table)
        writer.close()

        reader = WPILOGReader(log_path)
        reader.start()
        out = LogTable(0, "/")
        replayed = []
        while reader.update_table(out):
            replayed.append(
                (
                    out.get_timestamp(),
                    out.get_double("RealOutputs/Val", -1.0),
                    out.get_double("TunableInputs/Gain", -1.0),
                )
            )
        assert replayed == [
            (1_000_000_123, 1.0, 10.0),
            (1_020_000_456, 2.0, 11.0),
            (1_040_000_789, 3.0, 12.0),
        ]


def test_wpilog_reader_missing_file_sets_invalid(capsys, tmp_path):
    missing_path = str(tmp_path / "does_not_exist.wpilog")
    reader = WPILOGReader(missing_path)
    reader.start()
    assert reader.is_valid is False
    assert reader.update_table(LogTable(0, "/")) is False
    assert "invalid data log" in capsys.readouterr().out


def test_wpilog_writer_write_error_sets_fault_and_end_skips_ascope_when_unopened(
    monkeypatch, tmp_path
):
    ascope_file = tmp_path / "ascope-log-path.txt"
    monkeypatch.setattr("pykit.wpilog.wpilogwriter.gettempdir", lambda: str(tmp_path))

    # Never opened -> end() must not write ascope-log-path.txt even with ALWAYS
    monkeypatch.setattr(RobotBase, "is_real", staticmethod(lambda: True))
    monkeypatch.setattr(RobotBase, "is_simulation", staticmethod(lambda: False))
    monkeypatch.setattr(USBDriveUtil, "is_usb_mounted", staticmethod(lambda _p: False))
    unopened = WPILOGWriter("/U/logs").with_advantage_scope_open_behavior(
        AdvantageScopeOpenBehavior.ALWAYS
    )
    unopened.start()
    monkeypatch.setattr(RobotBase, "is_real", staticmethod(lambda: False))
    monkeypatch.setattr(RobotBase, "is_simulation", staticmethod(lambda: True))
    unopened.end()
    assert not ascope_file.exists()

    # Mid-run write error sets _file_fault and _failed_alert cleanly
    log_path = str(tmp_path / "fault.wpilogxz")
    writer = WPILOGWriter(log_path).with_advantage_scope_open_behavior(
        AdvantageScopeOpenBehavior.ALWAYS
    )
    writer.start()

    def _boom(*_args, **_kwargs):
        raise OSError("disk removed")

    monkeypatch.setattr(writer.log, "flush", _boom)
    t1 = LogTable(1_000_000_000, "/")
    t1.put("Val", 1)
    writer.put_table(t1)
    assert writer.get_file_fault() is True
    assert writer.is_open is False
    writer.end()
    assert not ascope_file.exists()
    WPILOGWriter._failed_alert.set(False)  # pylint: disable=protected-access


def test_wpilog_writer_throttles_flush_to_250ms(monkeypatch, tmp_path):
    log_path = str(tmp_path / "flush_cadence.wpilogxz")
    writer = WPILOGWriter(log_path).with_advantage_scope_open_behavior(
        AdvantageScopeOpenBehavior.NEVER
    )
    writer.start()

    flush_calls = 0
    orig_flush = writer.log.flush

    def _counting_flush() -> None:
        nonlocal flush_calls
        flush_calls += 1
        orig_flush()

    monkeypatch.setattr(writer.log, "flush", _counting_flush)

    # 300ms -> first flush (>250ms from 0); 320ms..500ms -> skipped; 600ms -> second flush
    for ts in (300_000_000, 320_000_000, 500_000_000, 600_000_000):
        t = LogTable(ts, "/")
        t.put("Val", ts)
        writer.put_table(t)

    assert flush_calls == 2
    writer.close()
    assert flush_calls == 3
