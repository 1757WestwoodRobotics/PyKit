from ntcore import BooleanEntry, NetworkTableInstance

from pykit.networktables.loggednetworkvalue import LoggedNetworkValue


class LoggedNetworkBoolean(LoggedNetworkValue[bool, BooleanEntry]):
    """Loggable NetworkTables boolean entry."""

    def __init__(self, key: str, default_value: bool = False) -> None:
        self._entry = (
            NetworkTableInstance.get_default()
            .get_boolean_topic(key)
            .get_entry(default_value)
        )
        super().__init__(key, default_value)
