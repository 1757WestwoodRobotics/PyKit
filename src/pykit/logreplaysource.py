from pykit.logtable import LogTable


class LogReplaySource:
    """Abstract base class for providing log data for replay simulation."""

    timestamp_key: str = "/Timestamp"

    def start(self) -> None:
        """Initializes the replay source."""
        raise NotImplementedError("must be implemented by a subclass")

    def end(self) -> None:
        """Cleans up resources used by the replay source."""

    def update_table(self, _table: LogTable) -> bool:
        """Populates `_table` with the next frame; returns False at EOF."""
        raise NotImplementedError("must be implemented by a subclass")
