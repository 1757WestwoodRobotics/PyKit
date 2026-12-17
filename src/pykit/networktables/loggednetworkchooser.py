from typing import Callable, Generic, Optional, TypeVar

from ntcore import NetworkTableInstance, PubSubOptions
import tunables

from pykit.logger import Logger
from pykit.logtable import LogTable
from pykit.networktables.loggednetworkinput import LoggedNetworkInput

T = TypeVar("T")

_MUTABLE_TRUE = {"mutable": True}
_MUTABLE_FALSE = {"mutable": False}


class LoggedNetworkChooser(LoggedNetworkInput, Generic[T]):
    """Loggable & replayable NetworkTables chooser compatible with WPILib 2027 `Selectable`."""

    def __init__(
        self, key: str, selectable: Optional[tunables.Selectable[T]] = None
    ) -> None:
        self.key = key
        self._log_key = LoggedNetworkInput.remove_slash(key)
        self._options: dict[str, T] = {}
        self._default_choice: str = ""
        self._selected_value: Optional[str] = None
        self._previous_value: Optional[str] = None
        self._listener: Optional[Callable[[T], None]] = None

        inst = NetworkTableInstance.get_default()
        topic_path = key if key.startswith("/") else "/" + key

        self._type_pub = inst.get_string_topic(f"{topic_path}/.type").publish_ex(
            "string", _MUTABLE_TRUE
        )
        self._type_pub.set("Selectable")

        self._default_pub = inst.get_string_topic(f"{topic_path}/default").publish_ex(
            "string", _MUTABLE_FALSE
        )
        self._default_pub.set(self._default_choice)

        self._options_pub = inst.get_string_array_topic(
            f"{topic_path}/options"
        ).publish_ex("string[]", _MUTABLE_FALSE)
        self._options_pub.set([])

        self._active_pub = inst.get_string_topic(
            f"{topic_path}/selected/value"
        ).publish_ex("string", _MUTABLE_TRUE)
        self._active_pub.set("")

        self._selected_sub = inst.get_string_topic(
            f"{topic_path}/selected/tune"
        ).subscribe("", PubSubOptions(exclude_publisher=self._active_pub))

        if selectable is not None:
            default_name = selectable._default.get()
            for opt_name, opt_val in selectable._values.items():
                if opt_name == default_name:
                    self.add_default(opt_name, opt_val)
                else:
                    self.add(opt_name, opt_val)

        self.periodic()
        Logger.register_dashboard_input(self)

    def add(self, name: str, obj: T) -> None:
        """Adds or replaces an option."""
        self._options[name] = obj
        self._options_pub.set(list(self._options.keys()))
        if self._selected_value is None:
            self._selected_value = self._default_choice

    def add_default(self, name: str, obj: T) -> None:
        """Adds an option and marks it as the default."""
        self.add(name, obj)
        self.set_default(name)

    def remove(self, name: str) -> None:
        """Removes an option by name."""
        if name in self._options:
            del self._options[name]
            self._options_pub.set(list(self._options.keys()))
            if name == self._default_choice:
                self.set_default("")

    def set_default(self, name: str) -> None:
        """Marks `name` as the default option."""
        self._default_choice = name or ""
        self._default_pub.set(self._default_choice)

    def clear(self) -> None:
        """Clears all options and resets the default selection."""
        self._options.clear()
        self._options_pub.set([])
        self.set_default("")

    def get(self) -> Optional[T]:
        """Returns the currently selected option, falling back to default."""
        if self._selected_value and self._selected_value in self._options:
            return self._options[self._selected_value]
        return self._options.get(self._default_choice)

    def get_selected(self) -> Optional[T]:
        """Alias for `get()`."""
        return self.get()

    def on_change(self, listener: Callable[[T], None]) -> None:
        """Registers a callback invoked when the selected option changes."""
        self._listener = listener

    def to_log(self, table: LogTable, prefix: str) -> None:
        table.put(
            f"{prefix}/{self._log_key}",
            self._selected_value if self._selected_value is not None else "",
        )

    def from_log(self, table: LogTable, prefix: str) -> None:
        self._selected_value = table.get_string(
            f"{prefix}/{self._log_key}", self._default_choice
        )

    def periodic(self) -> None:
        """Reads queued NT4 selections in live mode and logs/replays via `Logger`."""
        if not Logger.is_replay():
            for update in self._selected_sub.read_queue():
                self._selected_value = update.value
            if self._selected_value is None:
                current = self._selected_sub.get()
                if current:
                    self._selected_value = current
            if not self._selected_value or self._selected_value not in self._options:
                self._selected_value = self._default_choice
            self._active_pub.set(self._selected_value or "")

        Logger.process_inputs(self.prefix, self)
        if self._selected_value != self._previous_value:
            if self._listener is not None:
                selected = self.get()
                if selected is not None:
                    self._listener(selected)
            self._previous_value = self._selected_value
