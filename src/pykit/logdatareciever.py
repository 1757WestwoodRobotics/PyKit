from pykit.logtable import LogTable


class LogDataReciever:
    """
    Abstract base class for PyKit logging backends (data receivers).

    Subclassed by logging destinations such as `WPILOGWriter` and `NT4Publisher`.

    Example:
        >>> class CustomReceiver(LogDataReciever):
        ...     def putTable(self, table: LogTable) -> None:
        ...         print("Logged frame at timestamp:", table.getTimestamp())
    """

    timestampKey: str = "/Timestamp"

    def start(self) -> None:
        """Called when logging starts. Override in subclass for setup and file opening."""

    def end(self) -> None:
        """Called when logging ends. Override in subclass for resource cleanup and file closing."""

    def putTable(self, table: LogTable) -> None:
        """
        Processes and outputs a frame `LogTable`. Called once per robot loop cycle.

        :param table: The `LogTable` containing current frame log data.
        """

