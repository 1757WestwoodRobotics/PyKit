from ntcore import DoubleEntry, NetworkTableInstance
from pykit.networktables.loggednetworkvalue import LoggedNetworkValue


class LoggedNetworkNumber(LoggedNetworkValue[float, DoubleEntry]):
    """
    Loggable NetworkTables number (double) entry with automated log recording and replay support.

    Example:
        >>> kP = LoggedNetworkNumber("/SmartDashboard/Drive/kP", defaultValue=0.5)
        >>> current_kp = kP.value
    """

    def __init__(self, key: str, defaultValue: float = 0.0) -> None:
        """
        Initializes a `LoggedNetworkNumber`.

        :param key: NetworkTables topic key string (e.g. `"/SmartDashboard/FlywheelRPM"`).
        :param defaultValue: Default fallback float value if key is not set on NetworkTables.

        Example:
            >>> rpm_input = LoggedNetworkNumber("/SmartDashboard/FlywheelRPM", 3000.0)
        """
        self._entry = (
            NetworkTableInstance.getDefault().getDoubleTopic(key).getEntry(defaultValue)
        )
        super().__init__(key, defaultValue)

