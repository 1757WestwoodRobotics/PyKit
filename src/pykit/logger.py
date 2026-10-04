from typing import Any, Optional
import sys
import threading

from wpilib import RobotController
from pykit.alertlogger import AlertLogger
from pykit.autolog import AutoLogInputManager, AutoLogOutputManager
from pykit.inputs.loggableds import LoggedDriverStation
from pykit.inputs.loggablepowerdistribution import LoggedPowerDistribution
from pykit.inputs.loggablesystemstats import LoggedSystemStats
from pykit.logdatareciever import LogDataReciever
from pykit.logreplaysource import LogReplaySource
from pykit.logtable import LogTable
from pykit.networktables.loggednetworkinput import LoggedNetworkInput


class _ConsoleRecorder:
    def __init__(self, orig):
        self.orig = orig
        self.lock = threading.Lock()
        self.buffer = ""

    def write(self, s):
        try:
            with self.lock:
                # always write through to original stream
                self.orig.write(s)
                try:
                    self.orig.flush()
                except (OSError, ValueError):
                    # I/O errors or writing to a closed stream
                    pass
                # buffer until newline then record each line
                self.buffer += s
                while "\n" in self.buffer:
                    line, self.buffer = self.buffer.split("\n", 1)
                    try:
                        # Logger may not yet be initialized when class is defined; reference at runtime
                        Logger.recordOutput("Console", line)
                    except (AttributeError, RuntimeError, ValueError):
                        # Logger may not be ready or the logging backend raised an error
                        pass
        except (OSError, ValueError, RuntimeError):
            # Locking errors, I/O errors, or value errors from stream operations
            pass

    def flush(self):
        if self.buffer:
            Logger.recordOutput("Console", self.buffer)
            self.buffer = ""
        try:
            self.orig.flush()
        except (OSError, ValueError):
            # I/O errors or writing to a closed stream
            pass


class Logger:
    """Manages the logging and replay of data for the robot."""

    replaySource: Optional[LogReplaySource] = None
    running: bool = False
    cycleCount: int = 0
    entry: LogTable = LogTable(0)
    outputTable: LogTable = LogTable(0)
    metadata: dict[str, str] = {}
    checkConsole: bool = True

    # Internal fields for console capturing
    _orig_stdout: Optional[Any] = None
    _orig_stderr: Optional[Any] = None
    _console_wrapped: bool = False
    _console_recorder_stdout: Optional[Any] = None
    _console_recorder_stderr: Optional[Any] = None

    dataRecievers: list[LogDataReciever] = []
    dashboardInputs: list[LoggedNetworkInput] = []

    @classmethod
    def setReplaySource(cls, replaySource: LogReplaySource) -> None:
        """
        Sets the log replay source for replaying logged robot runs.

        When set, PyKit operates in replay mode, reading inputs from the replay
        source file instead of live hardware sensors.

        :param replaySource: The `LogReplaySource` instance (e.g. `WPILOGReader`) to read log entries from.

        Example:
            >>> log_path = os.path.abspath("pyLogs/pykit_2026.wpilog")
            >>> Logger.setReplaySource(WPILOGReader(log_path))
        """
        cls.replaySource = replaySource

    @classmethod
    def isReplay(cls) -> bool:
        """
        Checks whether the logger is currently running in replay mode.

        :return: True if a replay source has been configured, False if running on live hardware or simulation.

        Example:
            >>> if Logger.isReplay():
            ...     print("Running in replay mode")
        """
        return cls.replaySource is not None

    @classmethod
    def recordOutput(cls, key: str, value: Any, unit: Optional[str] = None) -> None:
        """
        Records an output value to the active log table (`/RealOutputs` or `/ReplayOutputs`).

        This method is used to record user-defined telemetry data, setpoints, odometry trajectories,
        and debug metrics.

        :param key: The log key under which to store the value (e.g., `"Drive/LeftSetpoint"`, `"Odometry/Robot"`).
        :param value: The value to record (supports primitives, lists, strings, and WPILib structs).
        :param unit: Optional unit of measurement string (e.g., `"volts"`, `"rad/s"`).

        Example:
            >>> Logger.recordOutput("Drive/LeftSetpoint", 12.5, unit="rad/s")
            >>> Logger.recordOutput("Odometry/Trajectory", activePath)
        """
        if cls.running:
            cls.outputTable.put(key, value, unit=unit)

    @classmethod
    def recordMetadata(cls, key: str, value: str) -> None:
        """
        Records robot run metadata (e.g., robot name, Git commit hash, deploy host).

        Metadata entries are logged once at startup into `/RealMetadata` or `/ReplayMetadata`.

        :param key: Metadata key string (e.g., `"Git Hash"`, `"Deploy Host"`).
        :param value: Metadata value string.

        Example:
            >>> Logger.recordMetadata("Robot", "DiffDrive")
            >>> Logger.recordMetadata("Git Hash", deploy_config.get("git-hash", ""))
        """
        if not cls.isReplay():
            cls.metadata[key] = value

    @classmethod
    def processInputs(cls, prefix: str, inputs: Any) -> None:
        """
        Processes an I/O inputs object for hardware isolation.

        In normal/simulation mode, calls `inputs.toLog(table, prefix)` to log sensor readings.
        In replay mode, calls `inputs.fromLog(table, prefix)` to replay stored sensor readings.

        :param prefix: The log key prefix for the I/O object (e.g., `"Drive"`, `"Drive/Gyro"`).
        :param inputs: The I/O inputs dataclass instance decorated with `@autolog`.

        Example:
            >>> class Drive(Subsystem):
            ...     def periodic(self) -> None:
            ...         self.io.updateInputs(self.inputs)
            ...         Logger.processInputs("Drive", self.inputs)
        """
        if cls.running:
            if cls.isReplay():
                inputs.fromLog(cls.entry, prefix)
            else:
                inputs.toLog(cls.entry, prefix)

    @classmethod
    def addDataReciever(cls, reciever: LogDataReciever) -> None:
        """
        Adds a data receiver backend to consume logged data tables every cycle.

        :param reciever: An instance of `LogDataReciever` (e.g., `WPILOGWriter`, `NT4Publisher`).

        Example:
            >>> Logger.addDataReciever(NT4Publisher(actLikeAKit=True))
            >>> Logger.addDataReciever(WPILOGWriter())
        """
        cls.dataRecievers.append(reciever)

    @classmethod
    def registerDashboardInput(cls, dashboardInput: LoggedNetworkInput) -> None:
        """
        Registers a NetworkTables dashboard input for automatic periodic updates.

        :param dashboardInput: The `LoggedNetworkInput` instance to update periodically.

        Example:
            >>> auto_chooser = LoggedDashboardChooser("Auto Routine")
            >>> Logger.registerDashboardInput(auto_chooser)
        """
        cls.dashboardInputs.append(dashboardInput)

    @classmethod
    def start(cls) -> None:
        """
        Initializes and starts the logging framework.

        Sets up metadata tables, output subtables, console redirection, and time sources.
        Should be called in the robot constructor or `robotInit()`.

        Example:
            >>> class MyRobot(LoggedRobot):
            ...     def __init__(self):
            ...         super().__init__()
            ...         Logger.addDataReciever(WPILOGWriter())
            ...         Logger.start()
        """
        if not cls.running:
            cls.running = True
            cls.cycleCount = 0
            print("Logger started")

            if cls.isReplay():
                rs = cls.replaySource
                if rs is not None:
                    rs.start()

            if not cls.isReplay():
                print("Logger in normal logging mode")
                cls.outputTable = cls.entry.getSubTable("RealOutputs")
            else:
                print("Logger in replay mode")
                cls.outputTable = cls.entry.getSubTable("ReplayOutputs")

            metadataTable = cls.entry.getSubTable(
                "ReplayMetadata" if cls.isReplay() else "RealMetadata"
            )

            for key, value in cls.metadata.items():
                metadataTable.put(key, value)

            # Setup console capture to record prints under "Console"
            if cls.checkConsole and not cls._console_wrapped:
                try:
                    cls._orig_stdout = sys.stdout
                    cls._orig_stderr = sys.stderr
                    cls._console_recorder_stdout = _ConsoleRecorder(cls._orig_stdout)
                    cls._console_recorder_stderr = _ConsoleRecorder(cls._orig_stderr)
                    sys.stdout = cls._console_recorder_stdout
                    sys.stderr = cls._console_recorder_stderr
                    cls._console_wrapped = True
                except (AttributeError, RuntimeError, TypeError):
                    # If sys streams are missing or recorder construction failed
                    pass

            RobotController.setTimeSource(cls.getTimestamp)
            cls.startReciever()
            cls.periodicBeforeUser()

    @classmethod
    def startReciever(cls) -> None:
        """Starts all registered data receivers (e.g. opens log files and NetworkTables topics)."""
        for reciever in cls.dataRecievers:
            reciever.start()

    @classmethod
    def end(cls) -> None:
        """Stops the logger and all registered data receivers, releasing resources and files."""
        if cls.running:
            cls.running = False
            print("Logger ended")

            # Restore console if we wrapped it
            if cls._console_wrapped:
                try:
                    if cls._orig_stdout is not None:
                        sys.stdout = cls._orig_stdout
                    if cls._orig_stderr is not None:
                        sys.stderr = cls._orig_stderr
                except (AttributeError, RuntimeError):
                    # Restoring original streams failed
                    pass
                cls._console_wrapped = False
                cls._console_recorder_stdout = None
                cls._console_recorder_stderr = None
                cls._orig_stdout = None
                cls._orig_stderr = None

            if cls.isReplay():
                rs = cls.replaySource
                if rs is not None:
                    rs.end()

            RobotController.setTimeSource(RobotController.getFPGATime)
            for reciever in cls.dataRecievers:
                reciever.end()

    @classmethod
    def getTimestamp(cls) -> int:
        """
        Gets the current timestamp for logging in microseconds.

        In replay mode, returns the timestamp of the active replay frame.
        In normal mode, returns the current FPGA hardware timestamp.

        :return: Current timestamp in microseconds.
        """
        if cls.isReplay():
            return cls.entry.getTimestamp()
        return int(RobotController.getFPGATime())

    @classmethod
    def periodicBeforeUser(cls) -> None:
        """
        Executes pre-user code logging operations (updates log timestamps and dashboard inputs).
        Automatically invoked by `LoggedRobot`.
        """
        cls.cycleCount += 1
        if cls.running:
            entryUpdateStart = RobotController.getFPGATime()
            if not cls.isReplay():
                # Normal mode: set current timestamp
                cls.entry.setTimestamp(RobotController.getFPGATime())
            else:
                # Replay mode: load next timestamped data from log
                rs = cls.replaySource
                if rs is None or not rs.updateTable(cls.entry):
                    print("End of replay reached")
                    if cls.cycleCount == 1:
                        print(
                            "[ERROR] This robot did not start properly, is the replay logfile from PyKit?"
                        )
                    else:
                        cls.end()
                    raise SystemExit(0)

            dsStart = RobotController.getFPGATime()
            # In replay mode, simulate driver station inputs from log
            if cls.isReplay():
                LoggedDriverStation.loadFromTable(
                    cls.entry.getSubTable("DriverStation")
                )
            dashboardInputStart = RobotController.getFPGATime()

            # Update dashboard inputs (choosers, etc.)
            for dashInput in cls.dashboardInputs:
                dashInput.periodic()

            dashboardInputEnd = RobotController.getFPGATime()

            cls.recordOutput(
                "Logger/EntryUpdateMS", (dsStart - entryUpdateStart) / 1000.0
            )
            if cls.isReplay():
                cls.recordOutput(
                    "Logger/DriverStationMS", (dashboardInputStart - dsStart) / 1000.0
                )
            cls.recordOutput(
                "Logger/DashboardInputsMS",
                (dashboardInputEnd - dashboardInputStart) / 1000.0,
            )

    @classmethod
    def periodicAfterUser(cls, userCodeLength: int = 0, periodicBeforeLength: int = 0) -> None:
        """
        Executes post-user code logging operations (saves driver station stats, auto-logged outputs,
        and dispatches the log table to all registered receivers). Automatically invoked by `LoggedRobot`.

        :param userCodeLength: User code execution duration in microseconds.
        :param periodicBeforeLength: Pre-user logging execution duration in microseconds.
        """
        if cls.running:
            dsStart = RobotController.getFPGATime()
            # In normal mode, save driver station state to log
            if not cls.isReplay():
                LoggedDriverStation.saveToTable(cls.entry.getSubTable("DriverStation"))
            systemStart = RobotController.getFPGATime()
            if not cls.isReplay():
                LoggedSystemStats.saveToTable(cls.entry.getSubTable("SystemStats"))
                pd = LoggedPowerDistribution.getInstance()
                if pd is not None:
                    pd.saveToTable(cls.entry.getSubTable("PowerDistribution"))
            autoLogStart = RobotController.getFPGATime()
            # Publish all auto-logged outputs
            AutoLogOutputManager.publish_all(cls.outputTable)
            alertLogStart = RobotController.getFPGATime()
            AlertLogger.periodic(cls.outputTable)
            alertLogEnd = RobotController.getFPGATime()
            if not cls.isReplay():
                cls.recordOutput(
                    "Logger/DriverStationMS", (systemStart - dsStart) / 1000.0
                )
                cls.recordOutput(
                    "Logger/SystemStatsMS", (autoLogStart - systemStart) / 1000.0
                )
                # Log all auto-logged inputs
                for logged_input in AutoLogInputManager.getInputs():
                    logged_input.toLog(
                        cls.entry.getSubTable("/"),
                        "/" + logged_input.__class__.__name__,
                    )

            cls.recordOutput(
                "Logger/AutoLogOutputMS", (alertLogStart - autoLogStart) / 1000.0
            )
            cls.recordOutput(
                "Logger/AlertLoggerMS", (alertLogEnd - alertLogStart) / 1000.0
            )
            cls.recordOutput("LoggedRobot/UserCodeMS", userCodeLength / 1000.0)
            periodicAfterLength = alertLogEnd - dsStart
            cls.recordOutput(
                "LoggedRobot/LogPeriodicMS",
                (periodicBeforeLength + periodicAfterLength) / 1000.0,
            )
            cls.recordOutput(
                "LoggedRobot/FullCycleMS",
                (periodicBeforeLength + userCodeLength + periodicAfterLength) / 1000.0,
            )

            # Send log table to all receivers (file writer, NetworkTables, etc.)
            for reciever in cls.dataRecievers:
                reciever.putTable(cls.entry)

