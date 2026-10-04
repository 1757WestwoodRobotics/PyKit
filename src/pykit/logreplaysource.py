from pykit.logtable import LogTable


class LogReplaySource:
    """
    Abstract base class for providing log data for replay simulation.

    Subclassed by replay input sources such as `WPILOGReader`.

    Example:
        >>> Logger.setReplaySource(WPILOGReader("pyLogs/match.wpilog"))
    """

    timestampKey: str = "/Timestamp"

    def start(self) -> None:
        """
        Initializes the replay source. Subclasses must implement to prepare for data reading.
        """
        raise NotImplementedError("must be implemented by a subclass")

    def end(self) -> None:
        """
        Cleans up resources used by the replay source. Subclasses can override for cleanup.
        """

    def updateTable(self, _table: LogTable) -> bool:
        """
        Populates the provided `LogTable` with the next frame of data from the replay source.

        :param _table: The `LogTable` to populate with replayed entries.
        :return: True if the table was updated with frame data, False if the end of replay is reached.
        """
        raise NotImplementedError("must be implemented by a subclass")

