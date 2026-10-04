class LoggedNetworkInput:
    """
    Abstract base class for NetworkTables inputs supporting periodic updates, serialization, and log replay.

    Subclassed by `LoggedDashboardChooser` and `LoggedNetworkValue`.
    """

    prefix: str = "NetworkInputs"

    def __init__(self) -> None:
        """Initializes a `LoggedNetworkInput` base instance."""

    def periodic(self) -> None:
        """
        Periodically updates the input value from NetworkTables in live mode, or loads stored values during replay.
        """

    @staticmethod
    def removeSlash(key: str) -> str:
        """
        Strips a leading slash character `/` from a key string if present.

        :param key: NetworkTables or log key string (e.g., `"/SmartDashboard/Speed"`).
        :return: Clean key string without leading slash (e.g., `"SmartDashboard/Speed"`).
        """
        if key.startswith("/"):
            return key[1:]
        return key

