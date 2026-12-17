from ntcore import NetworkTableInstance, StringEntry

from pykit.networktables.loggednetworkvalue import LoggedNetworkValue


class LoggedNetworkString(LoggedNetworkValue[str, StringEntry]):
    """Loggable NetworkTables string entry."""

    def __init__(self, key: str, default_value: str = "") -> None:
        self._entry = (
            NetworkTableInstance.get_default()
            .get_string_topic(key)
            .get_entry(default_value)
        )
        super().__init__(key, default_value)
