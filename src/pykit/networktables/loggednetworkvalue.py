from typing import Generic, TypeVar, Union

from ntcore import (
    BooleanEntry,
    DoubleEntry,
    IntegerEntry,
    StringEntry,
)
from pykit.logger import Logger
from pykit.logtable import LogTable
from pykit.networktables.loggednetworkinput import LoggedNetworkInput

NTEntry = Union[
    DoubleEntry,
    BooleanEntry,
    StringEntry,
    IntegerEntry,
]
PyNTValue = Union[float, bool, str, int]

T = TypeVar("T", bound=PyNTValue)
V = TypeVar("V", bound=NTEntry)


class LoggedNetworkValue(LoggedNetworkInput, Generic[T, V]):
    """
    Generic base class for NetworkTables input topics that support automated logging and replay.

    Example:
        >>> num_input = LoggedNetworkNumber("/SmartDashboard/TargetDistance", defaultValue=5.0)
        >>> current_val = num_input.value
    """

    _value: T
    _defaultValue: T
    _entry: V

    def __init__(self, key: str, defaultValue: T) -> None:
        """
        Initializes a `LoggedNetworkValue` instance.

        :param key: NetworkTables topic key.
        :param defaultValue: Default fallback value.
        """
        self._key = key
        self._value = defaultValue
        self._defaultValue = defaultValue
        Logger.registerDashboardInput(self)

        self._entry.set(defaultValue)
        self.setDefault(defaultValue)

    def __call__(self) -> T:
        """
        Allows calling the object instance directly to retrieve its value.

        :return: Current value of type `T`.
        """
        return self.value

    @property
    def value(self) -> T:
        """The current value of the NetworkTables entry."""
        return self._value

    @value.setter
    def value(self, value: T) -> None:
        """
        Sets the current value of the network entry.

        :param value: New value of type `T`.
        """
        self._value = value

    def setDefault(self, defaultValue: T) -> None:
        """
        Sets the default fallback value for the NetworkTables entry.

        :param defaultValue: New default value.
        """
        self._defaultValue = defaultValue

    def toLog(self, table: LogTable, prefix: str) -> None:
        """
        Logs the current value to the frame `LogTable`.

        :param table: Target `LogTable`.
        :param prefix: Log key prefix string.
        """
        table.put(f"{prefix}/{LoggedNetworkInput.removeSlash(self._key)}", self._value)

    def fromLog(self, table: LogTable, prefix: str) -> None:
        """
        Reads the value from the `LogTable` during replay mode.

        :param table: Source `LogTable`.
        :param prefix: Log key prefix string.
        """
        self._value = table.get(
            f"{prefix}/{LoggedNetworkInput.removeSlash(self._key)}",
            self._defaultValue,
        )

    def periodic(self) -> None:
        """
        Periodically reads from NetworkTables in live mode, or loads stored values in replay mode.
        """
        if not Logger.isReplay():
            self._value = self._entry.get(self._defaultValue)
        Logger.processInputs(self.prefix, self)

