from enum import Enum
from typing import Any, Optional

from wpiutil import Color, Color8Bit

_WPILOG_TYPES = (
    "raw",
    "boolean",
    "int64",
    "float",
    "double",
    "string",
    "boolean[]",
    "int64[]",
    "float[]",
    "double[]",
    "string[]",
)

_NT4_TYPES = (
    "raw",
    "boolean",
    "int",
    "float",
    "double",
    "string",
    "boolean[]",
    "int[]",
    "float[]",
    "double[]",
    "string[]",
)


class LogValue:
    """Encapsulates a logged telemetry entry, type metadata, and optional unit."""

    __slots__ = ("value", "log_type", "custom_type", "unit")

    log_type: "LogValue.LoggableType"
    custom_type: str
    value: Any
    unit: Optional[str]

    def __init__(
        self, value: Any, type_str: str = "", unit: Optional[str] = None
    ) -> None:
        self.value = value
        self.custom_type = type_str
        self.unit = unit

        val_type = type(value)
        if val_type in _TYPE_MAP:
            self.log_type = _TYPE_MAP[val_type]
        elif val_type in (Color, Color8Bit):
            self.value = value.hex_string()
            self.log_type = LogValue.LoggableType.STRING
        elif val_type is list:
            if not value:
                self.log_type = LogValue.LoggableType.INTEGER_ARRAY
            else:
                first_elem_type = type(value[0])
                if first_elem_type in _LIST_TYPE_MAP:
                    self.log_type = _LIST_TYPE_MAP[first_elem_type]
                elif all(isinstance(x, bool) for x in value):
                    self.log_type = LogValue.LoggableType.BOOLEAN_ARRAY
                elif all(isinstance(x, int) for x in value):
                    self.log_type = LogValue.LoggableType.INTEGER_ARRAY
                elif all(isinstance(x, float) for x in value):
                    self.log_type = LogValue.LoggableType.DOUBLE_ARRAY
                elif all(isinstance(x, str) for x in value):
                    self.log_type = LogValue.LoggableType.STRING_ARRAY
                elif all(isinstance(x, (Color, Color8Bit)) for x in value):
                    self.value = [x.hex_string() for x in value]
                    self.log_type = LogValue.LoggableType.STRING_ARRAY
                else:
                    raise TypeError("Unsupported list type for LogValue")
        else:
            raise TypeError(f"Unsupported type for LogValue: {val_type}")

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, LogValue):
            return NotImplemented
        return (
            self.log_type == other.log_type
            and self.custom_type == other.custom_type
            and self.unit == other.unit
            and self.value == other.value
        )

    @staticmethod
    def with_type(
        log_type: "LogValue.LoggableType",
        data: Any,
        type_str: str = "",
        unit: Optional[str] = None,
    ) -> "LogValue":
        """Constructs a `LogValue` with an explicit `LoggableType` without re-inferring."""
        val = LogValue.__new__(LogValue)
        val.log_type = log_type
        val.value = data
        val.custom_type = type_str
        val.unit = unit
        return val

    def get_wpilog_type(self) -> str:
        """Gets the WPILOG format type string for this value."""
        if self.custom_type != "":
            return self.custom_type
        return _WPILOG_TYPES[self.log_type.value - 1]

    def get_nt4_type(self) -> str:
        """Gets the NT4 topic format type string for this value."""
        if self.custom_type != "":
            return self.custom_type
        return _NT4_TYPES[self.log_type.value - 1]

    class LoggableType(Enum):
        """Supported primitive and array types in PyKit."""

        RAW = 1
        BOOLEAN = 2
        INTEGER = 3
        FLOAT = 4
        DOUBLE = 5
        STRING = 6
        BOOLEAN_ARRAY = 7
        INTEGER_ARRAY = 8
        FLOAT_ARRAY = 9
        DOUBLE_ARRAY = 10
        STRING_ARRAY = 11

        def get_wpilog_type(self) -> str:
            """Gets WPILOG format type string for this variant."""
            return _WPILOG_TYPES[self.value - 1]

        def get_nt4_type(self) -> str:
            """Gets NT4 format type string for this variant."""
            return _NT4_TYPES[self.value - 1]

        @staticmethod
        def from_wpilog_type(type_str: str) -> "LogValue.LoggableType":
            """Converts WPILOG type string to `LoggableType` variant."""
            return _WPILOG_LOOKUP.get(type_str, LogValue.LoggableType.RAW)

        @staticmethod
        def from_nt4_type(type_str: str) -> "LogValue.LoggableType":
            """Converts NT4 type string to `LoggableType` variant."""
            return _NT4_LOOKUP.get(type_str, LogValue.LoggableType.RAW)


_TYPE_MAP = {
    bool: LogValue.LoggableType.BOOLEAN,
    int: LogValue.LoggableType.INTEGER,
    float: LogValue.LoggableType.DOUBLE,
    str: LogValue.LoggableType.STRING,
    bytes: LogValue.LoggableType.RAW,
}

_LIST_TYPE_MAP = {
    bool: LogValue.LoggableType.BOOLEAN_ARRAY,
    int: LogValue.LoggableType.INTEGER_ARRAY,
    float: LogValue.LoggableType.DOUBLE_ARRAY,
    str: LogValue.LoggableType.STRING_ARRAY,
}

_WPILOG_LOOKUP = {t: LogValue.LoggableType(i + 1) for i, t in enumerate(_WPILOG_TYPES)}
_WPILOG_LOOKUP["json"] = LogValue.LoggableType.STRING
_NT4_LOOKUP = {t: LogValue.LoggableType(i + 1) for i, t in enumerate(_NT4_TYPES)}
_NT4_LOOKUP["json"] = LogValue.LoggableType.STRING
