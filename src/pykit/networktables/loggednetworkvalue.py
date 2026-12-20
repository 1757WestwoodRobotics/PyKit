from typing import Any, Generic, TypeVar, Union, cast

from ntcore import BooleanEntry, DoubleEntry, IntegerEntry, StringEntry

from pykit.logger import Logger
from pykit.logtable import LogTable
from pykit.networktables.loggednetworkinput import LoggedNetworkInput

NTEntry = Union[DoubleEntry, BooleanEntry, StringEntry, IntegerEntry]
PyNTValue = Union[float, bool, str, int]

T = TypeVar("T", bound=PyNTValue)
V = TypeVar("V", bound=NTEntry)


class LoggedNetworkValue(LoggedNetworkInput, Generic[T, V]):
    """Generic base class for loggable and replayable NetworkTables entries."""

    _value: T
    _default_value: T
    _entry: V

    def __init__(self, key: str, default_value: T) -> None:
        self._key = key
        self._log_key = LoggedNetworkInput.remove_slash(key)
        self._value = default_value
        self._default_value = default_value
        Logger.register_dashboard_input(self)

        self.set_default(default_value)

    def __call__(self) -> T:
        return self.value

    @property
    def value(self) -> T:
        """Current value of the NetworkTables entry."""
        return self._value

    @value.setter
    def value(self, value: T) -> None:
        self.set(value)

    def get(self) -> T:
        """Returns the current value."""
        return self._value

    def set(self, value: T) -> None:
        """Publishes a new value to NetworkTables and updates the cached value."""
        self._value = value
        cast(Any, self._entry).set(value)

    def set_default(self, default_value: T) -> None:
        """Updates the default fallback value."""
        self._default_value = default_value
        entry = cast(Any, self._entry)
        current = cast(T, entry.get(default_value))
        entry.set(current)
        self._value = current

    def to_log(self, table: LogTable, prefix: str) -> None:
        """Records the current value into `table`."""
        table.put(f"{prefix}/{self._log_key}", self._value)

    def from_log(self, table: LogTable, prefix: str) -> None:
        """Restores the value from `table` during replay."""
        key = f"{prefix}/{self._log_key}"
        default = self._default_value
        if isinstance(self._entry, BooleanEntry):
            self._value = cast(T, table.get_boolean(key, bool(default)))
        elif isinstance(self._entry, IntegerEntry):
            self._value = cast(T, table.get_integer(key, int(default)))
        elif isinstance(self._entry, DoubleEntry):
            self._value = cast(T, table.get_double(key, float(default)))
        elif isinstance(self._entry, StringEntry):
            self._value = cast(T, table.get_string(key, str(default)))
        elif isinstance(default, bool):
            self._value = cast(T, table.get_boolean(key, default))
        elif isinstance(default, int):
            self._value = cast(T, table.get_integer(key, default))
        elif isinstance(default, float):
            self._value = cast(T, table.get_double(key, default))
        elif isinstance(default, str):
            self._value = cast(T, table.get_string(key, default))
        else:
            self._value = cast(T, table.get(key, default))

    def periodic(self) -> None:
        """Reads from NetworkTables in live mode and calls `Logger.process_inputs`."""
        if not Logger.is_replay():
            self._value = cast(T, cast(Any, self._entry).get(self._default_value))
        Logger.process_inputs(self.prefix, self)
