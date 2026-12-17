from pykit.logtable import LogTable


class LogDataReceiver:
    """Abstract base class for PyKit logging backends (data receivers)."""

    timestamp_key: str = "/Timestamp"

    def start(self) -> None:
        """Called before logging starts."""

    def end(self) -> None:
        """Called when logging stops."""

    def put_table(self, table: LogTable) -> None:
        """Processes and outputs a frame `LogTable`."""

    def get_file_fault(self) -> bool:
        """Returns whether a file-writing receiver cannot currently write its log file."""
        return False
