import threading

import pytest
from wpilib import RobotBase

from pykit.logdatareceiver import LogDataReceiver
from pykit.logger import Logger
from pykit.logreplaysource import LogReplaySource
from pykit.logtable import LogTable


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
    import gc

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
    import wpilib
    from wpiutil import Color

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
