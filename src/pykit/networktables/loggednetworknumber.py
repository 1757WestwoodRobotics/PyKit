from ntcore import DoubleEntry, NetworkTableInstance

from pykit.networktables.loggednetworkvalue import LoggedNetworkValue


class LoggedNetworkNumber(LoggedNetworkValue[float, DoubleEntry]):
    """Loggable NetworkTables double entry."""

    def __init__(self, key: str, default_value: float = 0.0) -> None:
        self._entry = (
            NetworkTableInstance.get_default()
            .get_double_topic(key)
            .get_entry(default_value)
        )
        super().__init__(key, default_value)
