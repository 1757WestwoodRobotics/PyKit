import threading

import hal
import pytest

from pykit.logdatareceiver import LogDataReceiver
from pykit.loggedopmoderobot import LoggedOpModeRobot
from pykit.loggedrobot import LoggedRobot
from pykit.logger import Logger
from pykit.logtable import LogTable


def _step_and_stop(robot) -> None:
    robot.loops += 1
    if robot.loops > robot.stop_after + 2:
        raise RuntimeError("start_competition() did not exit after end_competition()")
    Logger.record_output("LoopCount", robot.loops)
    if robot.loops >= robot.stop_after:
        robot.end_competition()


class _StopAfterNRobot(LoggedRobot):
    def __init__(self, stop_after: int, use_timing: bool, receiver: LogDataReceiver):
        super().__init__(0.005)
        self.set_use_timing(use_timing)
        self.loops = 0
        self.stop_after = stop_after
        Logger.add_data_receiver(receiver)
        Logger.start()

    def robot_periodic(self) -> None:
        _step_and_stop(self)


class _RecordingReceiver(LogDataReceiver):
    def __init__(self) -> None:
        self.tables: list[LogTable] = []
        self.ended = False

    def put_table(self, table: LogTable) -> None:
        self.tables.append(LogTable.clone(table))

    def end(self) -> None:
        self.ended = True


@pytest.mark.parametrize("use_timing", [True, False])
def test_logged_robot_start_and_end_competition_drains_logger(use_timing: bool):
    Logger.end()
    Logger.reset()
    hal.initialize()

    receiver = _RecordingReceiver()
    robot = _StopAfterNRobot(stop_after=3, use_timing=use_timing, receiver=receiver)

    robot.start_competition()

    assert robot.loops == 3
    assert Logger.running is False
    assert receiver.ended is True
    assert len(receiver.tables) == 4  # init + 3 periodic loops
    Logger.reset()


def test_logged_robot_lifecycle_and_timing():
    Logger.end()
    Logger.reset()
    hal.initialize()

    robot = LoggedRobot(0.02)
    robot.set_use_timing(False)
    robot.set_loop_overrun_warning_timeout(0.05)
    assert robot.use_timing is False
    assert isinstance(robot.get_loop_start_time(), int)
    robot.end_competition()


def test_logged_opmode_robot_instantiation():
    Logger.end()
    Logger.reset()
    hal.initialize()

    robot = LoggedOpModeRobot(0.02, auto_discover=False)
    robot.set_use_timing(False)
    robot.set_loop_overrun_warning_timeout(0.05)
    assert robot.use_timing is False
    robot.end_competition()


class _StopAfterNOpModeRobot(LoggedOpModeRobot):
    def __init__(self, stop_after: int, use_timing: bool, receiver: LogDataReceiver):
        super().__init__(0.005, auto_discover=False)
        self.set_use_timing(use_timing)
        self.loops = 0
        self.stop_after = stop_after
        Logger.add_data_receiver(receiver)
        Logger.start()

    def robot_periodic(self) -> None:
        _step_and_stop(self)


@pytest.mark.parametrize("use_timing", [True, False])
def test_logged_opmode_robot_start_competition_drains_logger(use_timing: bool):
    Logger.end()
    Logger.reset()
    hal.initialize()

    receiver = _RecordingReceiver()
    robot = _StopAfterNOpModeRobot(
        stop_after=3, use_timing=use_timing, receiver=receiver
    )

    robot.start_competition()

    assert robot.loops == 3
    assert Logger.running is False
    assert receiver.ended is True
    assert len(receiver.tables) == 4  # init + 3 periodic loops
    assert (
        receiver.tables[-1].get_double("RealOutputs/LoggedOpModeRobot/UserCodeMS", -1.0)
        >= 0.0
    )
    Logger.reset()


def test_logged_robot_logs_exception_and_ends_logger():
    Logger.end()
    Logger.reset()
    hal.initialize()

    class _ExplodingRobot(LoggedRobot):
        def __init__(self, receiver: LogDataReceiver):
            super().__init__(0.005)
            self.set_use_timing(False)
            Logger.add_data_receiver(receiver)
            Logger.start()

        def robot_periodic(self) -> None:
            raise ValueError("boom in periodic")

    receiver = _RecordingReceiver()
    robot = _ExplodingRobot(receiver)
    with pytest.raises(ValueError, match="boom in periodic"):
        robot.start_competition()

    robot.end_competition()
    assert Logger.running is False
    assert receiver.ended is True
    assert any(
        "boom in periodic" in t.get_string("RealOutputs/Console", "")
        for t in receiver.tables
    )
    Logger.reset()


def test_logged_opmode_robot_auto_discover_true():
    Logger.end()
    Logger.reset()
    hal.initialize()

    robot = LoggedOpModeRobot(0.02, auto_discover=True)
    assert robot.use_timing is True
    robot.end_competition()


def test_logged_robot_concurrent_end_competition_no_race():
    Logger.end()
    Logger.reset()
    hal.initialize()

    class _TimedRobot(LoggedRobot):
        def __init__(self):
            super().__init__(0.02)
            self.entered = threading.Event()
            Logger.start()

        def robot_periodic(self) -> None:
            self.entered.set()

    robot = _TimedRobot()

    def _stopper() -> None:
        robot.entered.wait(timeout=2.0)
        robot.end_competition()

    stopper = threading.Thread(target=_stopper, daemon=True)
    stopper.start()
    robot.start_competition()
    stopper.join(timeout=2.0)
    assert Logger.running is False
    Logger.reset()


@pytest.mark.parametrize("exc_cls", [KeyboardInterrupt, SystemExit])
def test_logged_robot_cleans_up_on_interrupt_and_system_exit(exc_cls):
    Logger.end()
    Logger.reset()
    hal.initialize()

    class _InterruptRobot(LoggedRobot):
        def __init__(self, receiver: LogDataReceiver):
            super().__init__(0.005)
            self.set_use_timing(False)
            Logger.add_data_receiver(receiver)
            Logger.start()

        def robot_periodic(self) -> None:
            raise exc_cls()

    receiver = _RecordingReceiver()
    robot = _InterruptRobot(receiver)
    with pytest.raises(exc_cls):
        robot.start_competition()

    assert robot._watchdog is None  # pylint: disable=protected-access
    assert robot._notifier == 0  # pylint: disable=protected-access
    assert Logger.running is False
    assert receiver.ended is True
    Logger.reset()
