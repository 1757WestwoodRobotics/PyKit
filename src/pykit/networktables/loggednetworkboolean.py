from ntcore import BooleanEntry, NetworkTableInstance
from pykit.networktables.loggednetworkvalue import LoggedNetworkValue


class LoggedNetworkBoolean(LoggedNetworkValue[bool, BooleanEntry]):
    """
    Loggable NetworkTables boolean entry with automated log recording and replay support.

    Example:
        >>> tuning_mode = LoggedNetworkBoolean("/SmartDashboard/TuningMode", defaultValue=False)
        >>> is_tuning = tuning_mode.value
    """

    def __init__(self, key: str, defaultValue: bool = False) -> None:
        """
        Initializes a `LoggedNetworkBoolean`.

        :param key: NetworkTables topic key string.
        :param defaultValue: Default fallback boolean value.

        Example:
            >>> flag = LoggedNetworkBoolean("/SmartDashboard/EnableVision", True)
        """
        self._entry = (
            NetworkTableInstance.getDefault()
            .getBooleanTopic(key)
            .getEntry(defaultValue)
        )
        super().__init__(key, defaultValue)

