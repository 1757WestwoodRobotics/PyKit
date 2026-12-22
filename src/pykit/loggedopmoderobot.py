from wpilib import OpModeRobot, OpModeRobotBase
from wpilib.opmodes import _opmode

from pykit.loggedrobot import DEFAULT_PERIOD_SECS, _LoggedLoopMixin
from pykit.logger import Logger


class LoggedOpModeRobot(_LoggedLoopMixin, OpModeRobot):
    """Base robot class for WPILib 2027 OpModes with deterministic nanosecond logging."""

    default_period = DEFAULT_PERIOD_SECS
    _pykit_robot_prefix = "LoggedOpModeRobot"

    def __init__(  # pylint: disable=super-init-not-called
        self, period: float = DEFAULT_PERIOD_SECS, *, auto_discover: bool = True
    ) -> None:
        # Call OpModeRobotBase directly because OpModeRobot.__init__ omits period.
        OpModeRobotBase.__init__(self, period)  # pylint: disable=non-parent-init-called
        Logger.register_tunable_backend()
        if auto_discover:
            _opmode.discover_and_register(self)
        self._init_logged_loop(period, "LoggedOpModeRobot")

    def start_competition(self) -> None:
        """Runs the synchronized logging + OpMode periodic loop."""
        self._run_competition_loop(self)
