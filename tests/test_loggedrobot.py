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
