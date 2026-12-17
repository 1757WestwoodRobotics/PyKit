class LoggedNetworkInput:
    """Base class for periodic NetworkTables inputs supporting logging and replay."""

    prefix: str = "NetworkInputs"

    def periodic(self) -> None:
        """Updates the input value from NetworkTables or `LogTable`."""

    @staticmethod
    def remove_slash(key: str) -> str:
        """Strips a leading `/` from `key` if present."""
        return key[1:] if key.startswith("/") else key
