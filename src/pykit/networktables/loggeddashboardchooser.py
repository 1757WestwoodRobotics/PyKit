from typing import Callable, Optional, Generic, TypeVar

from wpilib import SendableChooser, SmartDashboard
from pykit.logger import Logger
from pykit.logtable import LogTable
from pykit.networktables.loggednetworkinput import LoggedNetworkInput

T = TypeVar("T")


class LoggedDashboardChooser(LoggedNetworkInput, Generic[T]):
    """
    Dashboard chooser wrapper extending WPILib `SendableChooser` with automated logging and replay support.

    Records user dashboard selections (e.g. Autonomous Routines) to `.wpilog` and replays them accurately
    during log replay simulation.

    Example:
        >>> auto_chooser = LoggedDashboardChooser[Command]("Auto Routine")
        >>> auto_chooser.setDefaultOption("Drive Straight", DriveStraightCommand())
        >>> auto_chooser.addOption("Score Coral", ScoreCoralCommand())
        >>> selected_auto = auto_chooser.getSelected()
    """

    key: str
    selectedValue: str = ""
    previousValue: Optional[str]
    listener: Optional[Callable[[T], None]]
    sendableChooser: SendableChooser
    options: dict[str, T] = {}

    def __init__(self, key: str) -> None:
        """
        Initializes the `LoggedDashboardChooser` and publishes it to SmartDashboard.

        :param key: The dashboard key string shown on Shuffleboard/Elastic (e.g., `"Auto Routine"`).

        Example:
            >>> auto_chooser = LoggedDashboardChooser("Auto Routine")
        """
        self.key = key
        self.sendableChooser = SendableChooser()
        self.previousValue = None
        self.listener = None
        self.options = {}
        SmartDashboard.putData(key, self.sendableChooser)
        self.periodic()

        Logger.registerDashboardInput(self)

    def addOption(self, key: str, value: T) -> None:
        """
        Adds a selectable option to the chooser dashboard drop-down.

        :param key: Option display name shown on the dashboard.
        :param value: Target object/command returned when selected.

        Example:
            >>> chooser.addOption("Score Coral", ScoreCoralCommand())
        """
        self.sendableChooser.addOption(key, key)
        self.options[key] = value

    def setDefaultOption(self, key: str, value: T) -> None:
        """
        Sets the default selected option for the dashboard chooser.

        :param key: Option display name.
        :param value: Target object/command returned by default.

        Example:
            >>> chooser.setDefaultOption("Do Nothing", InstantCommand())
        """
        self.sendableChooser.setDefaultOption(key, key)
        self.options[key] = value

    def getSelected(self) -> Optional[T]:
        """
        Gets the currently selected value or command.

        In replay mode, returns the selection stored in the log file for that frame.

        :return: Selected value of type `T`, or None if no selection is active.
        """
        assert self.selectedValue is not None
        return self.options.get(self.selectedValue)

    def periodic(self) -> None:
        """
        Updates the active chooser selection from NetworkTables (normal mode) or `LogTable` (replay mode).
        """
        if not Logger.isReplay():
            self.selectedValue = self.sendableChooser.getSelected()

        if self.selectedValue is None:
            self.selectedValue = ""
        Logger.processInputs(self.prefix + "/SmartDashboard", self)
        if self.selectedValue != self.previousValue and self.listener is not None:
            selected = self.getSelected()
            if selected is not None:
                self.listener(selected)
        self.previousValue = self.selectedValue

    def onChange(self, callback: Callable[[T], None]) -> None:
        """
        Registers a listener function called whenever the active chooser selection changes.

        :param callback: Callback function accepting the newly selected item of type `T`.

        Example:
            >>> chooser.onChange(lambda cmd: print("Selected auto:", cmd))
        """
        self.listener = callback

    def toLog(self, table: LogTable, prefix: str) -> None:
        """
        Logs the selected string option to the `LogTable`.

        :param table: Target `LogTable`.
        :param prefix: Key prefix string.
        """
        table.put(f"{prefix}/{self.key}", self.selectedValue)

    def fromLog(self, table: LogTable, prefix: str) -> None:
        """
        Reads the selected string option from the `LogTable` during log replay.

        :param table: Source `LogTable`.
        :param prefix: Key prefix string.
        """
        self.selectedValue = table.get(f"{prefix}/{self.key}", self.selectedValue)

