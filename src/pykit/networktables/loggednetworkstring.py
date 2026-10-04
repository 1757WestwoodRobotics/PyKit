from ntcore import NetworkTableInstance, StringEntry
from pykit.networktables.loggednetworkvalue import LoggedNetworkValue


class LoggedNetworkString(LoggedNetworkValue[str, StringEntry]):
    """
    Loggable NetworkTables string entry with automated log recording and replay support.

    Example:
        >>> state_msg = LoggedNetworkString("/SmartDashboard/RobotState", defaultValue="IDLE")
        >>> current_msg = state_msg.value
    """

    def __init__(self, key: str, defaultValue: str = "") -> None:
        """
        Initializes a `LoggedNetworkString`.

        :param key: NetworkTables topic key string.
        :param defaultValue: Default fallback string value.

        Example:
            >>> str_input = LoggedNetworkString("/SmartDashboard/SelectedStrategy", "Default")
        """
        self._entry = (
            NetworkTableInstance.getDefault().getStringTopic(key).getEntry(defaultValue)
        )
        super().__init__(key, defaultValue)

