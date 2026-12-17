import traceback
from typing import Any

import hal
from wpilib import (
    DriverStationBackend,
    IterativeRobotBase,
    RobotController,
    Watchdog,
)
import wpiutil.sync

from pykit.logger import Logger

DEFAULT_PERIOD_SECS = 0.02
_DEFAULT_OVERRUN_MULTIPLIER = 4.0


class _LoggedLoopMixin:
    """Shared nanosecond HAL notifier loop for `LoggedRobot` and `LoggedOpModeRobot`."""

    use_timing: bool
    _period_ns: int
    _next_cycle_ns: int
    _notifier: int
    _watchdog: Watchdog | None

    def _init_logged_loop(self, period: float, name: str) -> None:
        self.use_timing = True
        self._period_ns = int(period * 1_000_000_000)
        self._next_cycle_ns = 0
        self._notifier, status = hal.create_notifier()
        if status != 0:
            raise RuntimeError(f"Failed to create HAL notifier: status {status}")
        hal.set_notifier_name(self._notifier, name)
        self._watchdog = Watchdog(
            period * _DEFAULT_OVERRUN_MULTIPLIER, self.print_overrun_message
        )

    def print_overrun_message(self) -> None:
        """Prints a warning when loop execution exceeds the configured overrun timeout."""
        print("Loop overrun detected!")

    def set_use_timing(self, use_timing: bool) -> None:
        """Sets whether to wait for the periodic notifier or run as fast as possible."""
        self.use_timing = use_timing

    def set_loop_overrun_warning_timeout(self, timeout_secs: float) -> None:
        """Sets the timeout before printing a loop overrun warning."""
        if self._watchdog is not None:
            self._watchdog.set_timeout(timeout_secs)

    def get_loop_start_time(self) -> int:
        """Returns the synchronized loop start timestamp in nanoseconds."""
        return Logger.get_timestamp()

    def end_competition(self) -> None:
        """Destroys the HAL notifier, disables watchdog, and wakes any waiter."""
        if getattr(self, "_watchdog", None) is not None:
            assert self._watchdog is not None
            self._watchdog.disable()
            self._watchdog = None
        if getattr(self, "_notifier", 0):
            hal.destroy_notifier(self._notifier)
            self._notifier = 0

    def _run_competition_loop(self, robot: Any) -> None:
        try:
            init_start = RobotController.get_monotonic_time()
            if robot.is_simulation():
                robot.simulation_init()
            init_end = RobotController.get_monotonic_time()

            Logger.periodic_after_user(init_end - init_start, 0)
            print("********** Robot program startup complete **********")
            DriverStationBackend.observe_user_program_starting()

            while self._notifier:
                if self.use_timing:
                    current_ns = RobotController.get_monotonic_time()
                    if self._next_cycle_ns < current_ns:
                        self._next_cycle_ns = current_ns
                    else:
                        status = hal.set_notifier_alarm(
                            self._notifier, self._next_cycle_ns, 0, True, True
                        )
                        if status != 0:
                            raise RuntimeError(
                                f"Error setting notifier alarm: status {status}"
                            )
                        if not wpiutil.sync.wait_for_object(self._notifier):
                            break
                    self._next_cycle_ns += self._period_ns

                if not self._notifier:
                    break

                periodic_before_start = RobotController.get_monotonic_time()
                Logger.periodic_before_user()

                user_start = RobotController.get_monotonic_time()
                if self._watchdog is not None:
                    self._watchdog.reset()
                robot._loop_func()
                user_end = RobotController.get_monotonic_time()
                if self._watchdog is not None and self._watchdog.is_expired():
                    self._watchdog.print_epochs()

                Logger.periodic_after_user(
                    user_end - user_start, user_start - periodic_before_start
                )
        except Exception:
            Logger.periodic_after_user(0, 0, traceback.format_exc())
            raise
        finally:
            Logger.end()


class LoggedRobot(_LoggedLoopMixin, IterativeRobotBase):
    """Base robot class replacing `TimedRobot` with deterministic nanosecond logging."""

    default_period = DEFAULT_PERIOD_SECS
    _pykit_robot_prefix = "LoggedRobot"

    def __init__(self, period: float = DEFAULT_PERIOD_SECS) -> None:
        IterativeRobotBase.__init__(self, period)
        self._init_logged_loop(period, "LoggedRobot")

    def start_competition(self) -> None:
        """Runs the synchronized logging + user periodic loop."""
        self._run_competition_loop(self)
