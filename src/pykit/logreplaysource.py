from abc import ABC, abstractmethod

from pykit.logtable import LogTable


class LogReplaySource(ABC):
    """Abstract base class for providing log data for replay simulation."""

    timestamp_key: str = "/Timestamp"

    @abstractmethod
    def start(self) -> None:
        """Initializes the replay source."""

    def end(self) -> None:
        """Cleans up resources used by the replay source."""

    @abstractmethod
    def update_table(self, table: LogTable) -> bool:
        """Populates `table` with the next frame; returns False at EOF."""
