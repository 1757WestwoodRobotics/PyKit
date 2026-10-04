import hal
from wpilib import (
    DSControlWord,
    IterativeRobotBase,
    RobotController,
    Watchdog,
)

from pykit.logger import Logger


class LoggedRobot(IterativeRobotBase):
    """
    Base robot class for PyKit application development.

    Extends WPILib `IterativeRobotBase` to inject precise loop timing, automated logging,
    and log replay functionality into the robot loop.

    Example:
        >>> class MyRobot(LoggedRobot):
        ...     def __init__(self):
        ...         super().__init__()
        ...         Logger.recordMetadata("Robot", "MyRobot")
        ...         Logger.addDataReciever(NT4Publisher(True))
        ...         Logger.addDataReciever(WPILOGWriter())
        ...         Logger.start()
        ...         self.robotContainer = RobotContainer()
        ...
        ...     def robotPeriodic(self):
        ...         CommandScheduler.getInstance().run()
        >>>
        >>> if __name__ == "__main__":
        ...     wpilib.run(MyRobot)
    """

    default_period = 0.02  # seconds

    def printOverrunMessage(self) -> None:
        """Prints a warning message when loop execution exceeds the target 20ms period."""
        print("Loop overrun detected!")

    def __init__(self) -> None:
        """
        Initializes the `LoggedRobot` base instance.

        Sets up loop period timing, FPGA notifier alarms, watchdog timers, and control word buffers.
        """
        IterativeRobotBase.__init__(self, LoggedRobot.default_period)
        self.useTiming = True

        self._periodUs = int(self.getPeriod() * 1000000)
        self._nextCycleUs = 0 + self._periodUs

        self.notifier = hal.initializeNotifier()[0]
        self.watchdog = Watchdog(LoggedRobot.default_period, self.printOverrunMessage)
        self.word = DSControlWord()

    def endCompetition(self) -> None:
        """Stops and cleans up the FPGA notifier alarm when ending robot execution."""
        hal.stopNotifier(self.notifier)
        hal.cleanNotifier(self.notifier)

    def startCompetition(self) -> None:
        """
        Main execution loop of the robot program.

        Overrides standard WPILib loop dispatch to measure precise user code duration,
        run pre-user input logging (`Logger.periodicBeforeUser()`), and post-user output logging
        (`Logger.periodicAfterUser()`).
        """
        self.robotInit()

        if self.isSimulation():
            self._simulationInit()

        self.initEnd = RobotController.getFPGATime()
        Logger.periodicAfterUser(self.initEnd, 0)
        print("Robot startup complete!")
        hal.observeUserProgramStarting()

        Logger.startReciever()

        while True:
            # Wait for next cycle using HAL notifier for precise timing
            if self.useTiming:
                currentTime = RobotController.getFPGATime()
                if self._nextCycleUs < currentTime:
                    # Loop overrun detected - skip waiting and run immediately
                    self._nextCycleUs = currentTime
                else:
                    hal.updateNotifierAlarm(self.notifier, int(self._nextCycleUs))

                    currentTimeOrStopped, status = hal.waitForNotifierAlarm(
                        self.notifier
                    )
                    if status != 0:
                        raise RuntimeError(
                            f"Error waiting for notifier alarm: status {status}"
                        )
                    if currentTimeOrStopped == 0:
                        break
                self._nextCycleUs += self._periodUs

            # Run logger pre-user code (load inputs from log or sensors)
            periodicBeforeStart = RobotController.getFPGATime()
            Logger.periodicBeforeUser()

            # Execute user periodic code and measure timing
            userCodeStart = RobotController.getFPGATime()
            self._loopFunc()
            userCodeEnd = RobotController.getFPGATime()

            # Run logger post-user code (save outputs to log)
            Logger.periodicAfterUser(
                userCodeEnd - userCodeStart, userCodeStart - periodicBeforeStart
            )

