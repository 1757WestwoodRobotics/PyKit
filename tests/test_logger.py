from dataclasses import dataclass
import gc
import io
import socket
import sys
import threading
from types import SimpleNamespace
import urllib.error
import urllib.request

import pytest
import wpilib
from wpilib import RobotBase, RobotController, deployinfo
from wpiutil import Color

from pykit import logtable as _logtable
from pykit.autolog import (
    AutoLogOutputManager,
    autolog,
    autolog_output,
    autologgable_output,
)

from pykit.logdatareceiver import LogDataReceiver
from pykit.logger import Logger
from pykit.logreplaysource import LogReplaySource
from pykit.logtable import LogTable
from pykit.radiologger import RadioLogger, _get_status_url
from pykit.receiverthread import RECEIVER_QUEUE_CAPACITY, ReceiverThread


class MockReceiver(LogDataReceiver):
    def __init__(self, gate: threading.Event | None = None):
        self.received_tables: list[LogTable] = []
        self.started = False
        self.ended = False
        self.gate = gate

    def start(self) -> None:
        self.started = True

    def end(self) -> None:
        self.ended = True

    def put_table(self, table: LogTable) -> None:
        if self.gate is not None:
            self.gate.wait(timeout=2.0)
        self.received_tables.append(LogTable.clone(table))


class DummyReplaySource(LogReplaySource):
    def start(self) -> None:
        pass

    def update_table(self, _table: LogTable) -> bool:
        return False


def _reset_logger():
    Logger.end()
    Logger.reset()


def test_logger_background_dispatch_and_end_drains_queue():
    _reset_logger()
    Logger.AdvancedHooks.disable_robot_base_check()
    receiver = MockReceiver()
    Logger.add_data_receiver(receiver)

    Logger.start()
    assert receiver.started is True

    Logger.record_output("Drive/TargetSpeed", 10.5)
    Logger.record_output("Drive/IsNavigating", True)
    Logger.periodic_after_user(1_500_000, 500_000)

    Logger.end()
    assert receiver.ended is True
    assert len(receiver.received_tables) == 1
    table = receiver.received_tables[0]
    assert table.get_double("RealOutputs/Drive/TargetSpeed", 0.0) == 10.5
    assert table.get_boolean("RealOutputs/Drive/IsNavigating", False) is True
    assert table.get_double("RealOutputs/LoggedRobot/UserCodeMS", 0.0) == 1.5
    assert "/RealOutputs/Logger/DataReceivers/QueuedCycles" in table.get_all(False)
    _reset_logger()


def test_logger_refuses_replay_on_real_robot(monkeypatch):
    _reset_logger()
    monkeypatch.setattr(RobotBase, "is_simulation", staticmethod(lambda: False))
    monkeypatch.setattr(RobotBase, "is_real", staticmethod(lambda: True))

    Logger.set_replay_source(DummyReplaySource())
    assert Logger.is_replay() is False
    assert Logger.has_replay_source() is False
    _reset_logger()


def test_receiver_thread_overflow_drops_nonblocking():
    _reset_logger()
    Logger.AdvancedHooks.disable_robot_base_check()
    gate = threading.Event()
    blocked_receiver = MockReceiver(gate=gate)
    Logger.add_data_receiver(blocked_receiver)
    Logger.start()

    # Flood queue > maxsize (2000) without blocking main loop
    for i in range(2100):
        Logger.record_output("Flood/Iter", i)
        Logger.periodic_after_user(100_000, 50_000)

    assert Logger._receiver_queue_fault is True
    gate.set()
    Logger.end()
    assert len(blocked_receiver.received_tables) < 2100
    _reset_logger()


def test_logger_requires_logged_robot_base():
    _reset_logger()

    with pytest.raises(RuntimeError, match="LoggedRobot or LoggedOpModeRobot"):
        Logger.start()
    _reset_logger()


def test_logger_replay_blocks_and_preserves_frames():
    _reset_logger()
    Logger.AdvancedHooks.disable_robot_base_check()

    class ThreeFrameReplay(LogReplaySource):
        def __init__(self):
            self.idx = 0

        def start(self) -> None:
            self.idx = 0

        def update_table(self, table: LogTable) -> bool:
            if self.idx >= 3:
                return False
            self.idx += 1
            table.set_timestamp(self.idx * 1_000_000_000)
            table.put("Sensor/Val", self.idx)
            return True

    receiver = MockReceiver()
    Logger.set_replay_source(ThreeFrameReplay())
    Logger.add_data_receiver(receiver)
    Logger.start()
    Logger.periodic_after_user(100_000, 50_000)
    Logger.periodic_before_user()
    Logger.periodic_after_user(100_000, 50_000)
    Logger.end()

    assert [t.get_timestamp() for t in receiver.received_tables] == [
        1_000_000_000,
        2_000_000_000,
    ]
    _reset_logger()


def test_logger_gccounts_tracks_actual_collections():
    _reset_logger()
    Logger.AdvancedHooks.disable_robot_base_check()
    Logger.start()

    # Allocating ordinary objects without collection must report 0 collections
    _tmp = [object() for _ in range(50)]
    Logger.periodic_after_user()
    no_gc_count = Logger.output_table.get_double("LoggedRobot/GCCounts", -1.0)
    assert no_gc_count >= 0.0

    # Explicit gc.collect() must increment GCCounts by >= 1
    gc.collect()
    Logger.periodic_after_user()
    with_gc_count = Logger.output_table.get_double("LoggedRobot/GCCounts", 0.0)
    assert with_gc_count >= 1.0
    _reset_logger()


def test_logger_record_output_suppliers_and_telemetry_types():
    _reset_logger()
    Logger.AdvancedHooks.disable_robot_base_check()

    calls = 0

    def _supplier() -> float:
        nonlocal calls
        calls += 1
        return 9.25

    Logger.record_output("ShouldSkip", _supplier)
    assert calls == 0

    receiver = MockReceiver()
    Logger.add_data_receiver(receiver)
    Logger.start()

    mech = wpilib.Mechanism2d(1.5, 2.0)
    mech.get_root("Base", 0.5, 0.25).append_ligament("Lift", 0.6, 90.0)

    Logger.record_output("Lazy/Speed", _supplier, unit="m/s")
    Logger.record_output("Status/Color", Color.GREEN)
    Logger.record_output("Arm/Mech", mech)
    Logger.periodic_after_user()
    Logger.end()

    assert calls == 1
    frame = receiver.received_tables[0]
    assert frame.get_double("RealOutputs/Lazy/Speed", 0.0) == 9.25
    assert frame.get_string("RealOutputs/Status/Color", "") == Color.GREEN.hex_string()
    assert frame.get_string("RealOutputs/Arm/Mech/.type", "") == "Mechanism2d"
    assert frame.get_double("RealOutputs/Arm/Mech/Base/Lift/length", 0.0) == 0.6
    _reset_logger()


def test_logger_empty_replay_cycle_one_cleans_up():
    _reset_logger()
    Logger.AdvancedHooks.disable_robot_base_check()
    orig_stdout = sys.stdout
    orig_stderr = sys.stderr
    orig_get_time = RobotController.get_time
    receiver = MockReceiver()

    try:
        Logger.set_replay_source(DummyReplaySource())
        Logger.add_data_receiver(receiver)
        with pytest.raises(SystemExit):
            Logger.start()

        assert Logger.running is False
        assert receiver.ended is True
        assert sys.stdout is orig_stdout
        assert sys.stderr is orig_stderr
        assert RobotController.get_time is orig_get_time
    finally:
        _reset_logger()


def test_logger_does_not_double_log_autolog_inputs_with_extra_slashes():
    @autolog
    @dataclass
    class _ModuleInputs:
        speed: float = 0.0

    _reset_logger()
    Logger.AdvancedHooks.disable_robot_base_check()
    try:
        Logger.start()
        mod0 = _ModuleInputs(1.5)
        mod1 = _ModuleInputs(2.5)
        Logger.process_inputs("Mod0", mod0)
        Logger.process_inputs("Mod1", mod1)
        Logger.periodic_after_user()

        assert Logger.entry.get_double("Mod0/speed", 0.0) == 1.5
        assert Logger.entry.get_double("Mod1/speed", 0.0) == 2.5
        assert not any(k.startswith("////") for k in Logger.entry.get_all(False))
    finally:
        _reset_logger()


def test_logger_reset_clears_autolog_registries():
    @autolog
    @dataclass
    class _TempInputs:
        val: float = 3.0

    @autologgable_output
    class _TempSubsystem:
        @autolog_output(key="Temp/Out")
        def get_out(self) -> float:
            return 7.0

    _reset_logger()
    _ = _TempInputs()
    _ = _TempSubsystem()
    _reset_logger()

    Logger.AdvancedHooks.disable_robot_base_check()
    try:
        Logger.start()
        Logger.periodic_after_user()
        all_keys = Logger.entry.get_all(False)
        assert "/RealOutputs/Temp/Out" not in all_keys
        assert not any(k.endswith("/val") for k in all_keys)
    finally:
        _reset_logger()


def test_logger_reset_clears_unweakrefable_and_logtable_caches():
    @autologgable_output
    class _SlottedSubsystem:
        __slots__ = ()

        @autolog_output(key="Slotted/Out")
        def get_out(self) -> float:
            return 1.0

    _reset_logger()
    _ = _SlottedSubsystem()
    assert AutoLogOutputManager._unweakrefable_instances

    table = LogTable(1_000_000, "/")
    table.put("CacheVal", 0)
    table.put("CacheVal", 0.0)
    assert _logtable._last_insert_failure_times

    _reset_logger()
    assert not AutoLogOutputManager._unweakrefable_instances
    assert not _logtable._last_insert_failure_times


def test_abcs_cannot_be_instantiated_directly():
    with pytest.raises(TypeError):
        # pylint: disable=abstract-class-instantiated
        LogDataReceiver()
    with pytest.raises(TypeError):
        # pylint: disable=abstract-class-instantiated
        LogReplaySource()


def test_console_recorder_delegates_attributes_and_clears_on_end():
    _reset_logger()
    Logger.AdvancedHooks.disable_robot_base_check()
    Logger.start()
    wrapped = sys.stdout
    assert hasattr(wrapped, "isatty")
    assert hasattr(wrapped, "encoding")
    assert isinstance(wrapped.isatty(), bool)
    print("captured line")
    Logger.end()
    # Writing to a stale reference after Logger.end() must not buffer into chunks
    wrapped.write("post-end line\n")
    assert wrapped.drain() == ""
    _reset_logger()


def test_logger_reset_clears_insert_failure_times():
    _reset_logger()
    _logtable._last_insert_failure_times["/RealOutputs/Foo"] = 123.4
    Logger.reset()
    assert not _logtable._last_insert_failure_times


def test_logger_record_deploy_metadata(monkeypatch):
    _reset_logger()
    Logger.AdvancedHooks.disable_robot_base_check()
    monkeypatch.setattr(
        deployinfo,
        "get_deploy_data",
        lambda: {
            "deploy-host": "build-box",
            "deploy-user": "ci",
            "deploy-date": "2026-12-20",
            "code-path": "/home/lvuser/py",
            "git-hash": "abc123",
            "git-branch": "main",
            "git-desc": "v1.0.0",
        },
    )
    receiver = MockReceiver()
    Logger.add_data_receiver(receiver)
    Logger.record_deploy_metadata()
    Logger.start()
    Logger.periodic_after_user()
    Logger.end()

    frame = receiver.received_tables[0]
    assert frame.get_string("RealMetadata/Deploy Host", "") == "build-box"
    assert frame.get_string("RealMetadata/Deploy User", "") == "ci"
    assert frame.get_string("RealMetadata/Deploy Date", "") == "2026-12-20"
    assert frame.get_string("RealMetadata/Code Path", "") == "/home/lvuser/py"
    assert frame.get_string("RealMetadata/Git Hash", "") == "abc123"
    assert frame.get_string("RealMetadata/Git Branch", "") == "main"
    assert frame.get_string("RealMetadata/Git Description", "") == "v1.0.0"

    _reset_logger()
    monkeypatch.setattr(deployinfo, "get_deploy_data", lambda: None)
    Logger.record_deploy_metadata()
    assert not Logger.metadata
    _reset_logger()


def test_receiver_thread_duplicate_names_faults_and_exception_isolation():
    class _FailingReceiver(LogDataReceiver):
        def start(self) -> None:
            raise RuntimeError("start boom")

        def put_table(self, table: LogTable) -> None:
            raise RuntimeError("put boom")

        def end(self) -> None:
            raise RuntimeError("end boom")

        def get_file_fault(self) -> bool:
            return True

    rec1 = MockReceiver()
    rec2 = MockReceiver()
    failing = _FailingReceiver()
    rt = ReceiverThread([rec1, rec2, failing])
    assert rt.get_file_fault() is True  # not started yet
    assert rt._receiver_names == [
        "MockReceiver",
        "MockReceiver(1)",
        "_FailingReceiver",
    ]

    rt.start()
    assert rt.get_file_fault() is True  # failing reports file fault
    table = LogTable(100)
    assert rt.enqueue(table, blocking=True) is True
    rt.shutdown_and_join(timeout=2.0)

    assert rec1.started and rec2.started
    assert len(rec1.received_tables) == 1
    assert len(rec2.received_tables) == 1
    assert rec1.ended and rec2.ended


def test_receiver_thread_bounded_shutdown_when_queue_full():
    gate = threading.Event()
    blocked = MockReceiver(gate=gate)
    rt = ReceiverThread([blocked])
    rt.start()
    try:
        # Fill queue completely so _queue.put(_STOP) would have hung
        rt.enqueue(LogTable(1), blocking=True)
        for i in range(RECEIVER_QUEUE_CAPACITY):
            rt.enqueue(LogTable(i + 2), blocking=False)
        rt.shutdown_and_join(timeout=0.05)
        # Should return within timeout without hanging
        assert rt._is_started is False
    finally:
        gate.set()
        if rt._thread is not None:
            rt._thread.join(timeout=1.0)


def test_radiologger_url_resolution_json_minification_and_end_reset(monkeypatch):
    RadioLogger.end()

    # Missing fcntl (Windows) returns None cleanly
    monkeypatch.setitem(sys.modules, "fcntl", None)
    assert _get_status_url() is None

    fake_ioctl_result = b"\x00" * 20 + bytes([10, 17, 57, 5]) + b"\x00" * 20
    monkeypatch.setitem(
        sys.modules,
        "fcntl",
        SimpleNamespace(ioctl=lambda *_args: fake_ioctl_result),
    )
    monkeypatch.setattr(
        socket, "if_nameindex", lambda: [(1, "lo"), (2, "usb0"), (3, "eth0")]
    )
    assert _get_status_url() == "http://10.17.57.1/status"

    # Prefer eth0 over other 10.x.y.* interfaces when multiple exist
    def _multi_ioctl(_fd, _req, packed_name):
        name = packed_name.split(b"\x00", 1)[0].decode("utf-8")
        octets = [10, 99, 99, 5] if name == "usb0" else [10, 17, 57, 5]
        return b"\x00" * 20 + bytes(octets) + b"\x00" * 20

    monkeypatch.setitem(
        sys.modules,
        "fcntl",
        SimpleNamespace(ioctl=_multi_ioctl),
    )
    assert _get_status_url() == "http://10.17.57.1/status"

    class _FakeResp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda *_args, **_kwargs: _FakeResp(
            b'{ "status": "hello world", "ok": true }\n'
        ),
    )
    RadioLogger._poll()
    table = LogTable(0)
    RadioLogger.periodic(table)
    assert table.get_boolean("Connected", False) is True
    assert table.get_string("Status", "") == '{"status":"hello world","ok":true}'

    # URLError resets connected/status
    def _raise_url(*_args, **_kwargs):
        raise urllib.error.URLError("down")

    monkeypatch.setattr(urllib.request, "urlopen", _raise_url)
    RadioLogger._poll()
    table2 = LogTable(0)
    RadioLogger.periodic(table2)
    assert table2.get_boolean("Connected", True) is False
    assert table2.get_string("Status", "x") == ""

    # end() resets cached state
    RadioLogger.end()
    assert RadioLogger._status_url is None
    assert RadioLogger._is_connected is False
    assert RadioLogger._status_json == ""


def test_radiologger_auto_starts_on_real_robot(monkeypatch):
    RadioLogger.end()
    monkeypatch.setattr(RobotBase, "is_real", staticmethod(lambda: True))
    table = LogTable(0)
    RadioLogger.periodic(table)
    try:
        assert RadioLogger._notifier is not None
    finally:
        RadioLogger.end()


def test_logger_cycle_timestamp_stable_and_replay_metadata(monkeypatch):
    _reset_logger()
    Logger.AdvancedHooks.disable_robot_base_check()

    now_ns = [5_000_000_000]
    monkeypatch.setattr(RobotController, "get_monotonic_time", lambda: now_ns[0])

    class _OneFrameReplay(LogReplaySource):
        def start(self) -> None:
            pass

        def update_table(self, table: LogTable) -> bool:
            table.set_timestamp(1_234_000_000)
            return True

    # Live mode holds cycle-start timestamp across intra-cycle monotonic clock changes
    Logger.start()
    assert Logger.get_timestamp() == 5_000_000_000
    now_ns[0] = 5_015_000_000
    assert Logger.get_timestamp() == 5_000_000_000
    assert RobotController.get_time() == 5_000_000_000
    Logger.periodic_before_user()
    assert Logger.get_timestamp() == 5_015_000_000
    _reset_logger()

    # Replay metadata records pre-start metadata into ReplayMetadata and
    # get_timestamp() falls back to monotonic time while stopped
    Logger.AdvancedHooks.disable_robot_base_check()
    Logger.set_replay_source(_OneFrameReplay())
    assert Logger.get_timestamp() == 5_015_000_000
    Logger.record_metadata("Robot", "ReplayBot")
    receiver = MockReceiver()
    Logger.add_data_receiver(receiver)
    Logger.start()
    assert Logger.get_timestamp() == 1_234_000_000
    Logger.periodic_after_user()
    Logger.end()
    assert (
        receiver.received_tables[0].get_string("ReplayMetadata/Robot", "")
        == "ReplayBot"
    )
    _reset_logger()


def test_logger_run_every_n_and_fault_getters():
    _reset_logger()
    Logger.AdvancedHooks.disable_robot_base_check()
    Logger.start()

    calls: list[int] = []
    # start() runs cycle 1
    Logger.run_every_n(2, lambda: calls.append(Logger.cycle_count))
    Logger.periodic_before_user()  # cycle 2
    Logger.run_every_n(2, lambda: calls.append(Logger.cycle_count))
    Logger.periodic_before_user()  # cycle 3
    Logger.run_every_n(2, lambda: calls.append(Logger.cycle_count))
    Logger.periodic_before_user()  # cycle 4
    Logger.run_every_n(2, lambda: calls.append(Logger.cycle_count))

    assert calls == [2, 4]
    assert Logger.get_receiver_queue_fault() is False
    assert Logger.get_console_fault() is False
    _reset_logger()


def test_logger_custom_and_systemcore_console_source(monkeypatch):
    _reset_logger()
    Logger.AdvancedHooks.disable_robot_base_check()

    class _FakeSource:
        def __init__(self) -> None:
            self.closed = False
            self.fault = False

        def get_new_data(self) -> str:
            return "native line\n"

        def get_fault(self) -> bool:
            return self.fault

        def close(self) -> None:
            self.closed = True

    src = _FakeSource()
    Logger.AdvancedHooks.set_console_source(src)
    Logger.start()
    src.fault = True
    Logger.periodic_after_user()
    assert Logger.output_table.get_string("Console", "") == "native line"
    assert Logger.get_console_fault() is True
    Logger.end()
    assert src.closed is True
    _reset_logger()

    # On real hardware with failing journalctl launch, Systemcore source trips fault cleanly
    Logger.AdvancedHooks.disable_robot_base_check()
    monkeypatch.setattr(RobotBase, "is_real", staticmethod(lambda: True))
    monkeypatch.setattr(
        "pykit.logger.subprocess.Popen",
        lambda *_a, **_kw: (_ for _ in ()).throw(OSError("no journalctl")),
    )
    Logger.start()
    assert Logger._console_source is not None  # pylint: disable=protected-access
    Logger._console_source._thread.join(timeout=1.0)  # pylint: disable=protected-access
    Logger.periodic_after_user()
    assert Logger.get_console_fault() is True
    _reset_logger()

    # Closing stdout while _SystemcoreConsoleSource._run iterates must not fault or crash
    from pykit.logger import (  # pylint: disable=import-outside-toplevel
        _SystemcoreConsoleSource,
    )

    assert _SystemcoreConsoleSource._COMMAND[
        2
    ].startswith(  # pylint: disable=protected-access
        "exec journalctl "
    )

    class _ClosedPipe:
        def __init__(self) -> None:
            self.closed = threading.Event()

        def __iter__(self):
            return self

        def __next__(self):
            self.closed.wait(timeout=1.0)
            raise ValueError("I/O operation on closed file")

        def close(self) -> None:
            self.closed.set()
            raise ValueError("already closed")

    class _FakeProc:
        def __init__(self) -> None:
            self.stdout = _ClosedPipe()

        def terminate(self) -> None:
            pass

    monkeypatch.setattr(
        "pykit.logger.subprocess.Popen",
        lambda *_a, **_kw: _FakeProc(),
    )
    Logger.AdvancedHooks.disable_robot_base_check()
    Logger.start()
    src_obj = Logger._console_source  # pylint: disable=protected-access
    assert src_obj is not None
    src_obj.close()
    assert src_obj.get_fault() is False
    _reset_logger()

    # Extra console data is newline-separated from source_data without trailing newline
    class _NoNewlineSource(_FakeSource):
        def get_new_data(self) -> str:
            return "journal line"

    Logger.AdvancedHooks.disable_robot_base_check()
    Logger.AdvancedHooks.set_console_source(_NoNewlineSource())
    Logger.start()
    Logger.periodic_after_user(extra_console_data="extra line")
    assert Logger.output_table.get_string("Console", "") == "journal line\nextra line"
    _reset_logger()

    # close() before Popen runs must skip launching the subprocess entirely
    popen_calls = 0

    def _counting_popen(*_a, **_kw):
        nonlocal popen_calls
        popen_calls += 1
        return _FakeProc()

    monkeypatch.setattr("pykit.logger.subprocess.Popen", _counting_popen)
    src_obj = _SystemcoreConsoleSource.__new__(_SystemcoreConsoleSource)
    src_obj._alert = (
        Logger._systemcore_console_alert
    )  # pylint: disable=protected-access
    src_obj._queue = __import__("queue").Queue(
        maxsize=100
    )  # pylint: disable=protected-access
    src_obj._stop_event = threading.Event()  # pylint: disable=protected-access
    src_obj._stop_event.set()  # pylint: disable=protected-access
    src_obj._proc_lock = threading.Lock()  # pylint: disable=protected-access
    src_obj._failed_fault = False  # pylint: disable=protected-access
    src_obj._proc = None  # pylint: disable=protected-access
    src_obj._run()
    assert popen_calls == 0
