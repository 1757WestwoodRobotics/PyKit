from enum import Enum, auto
from typing import Any, Optional

# Mapping of LoggableType enum index to WPILOG/NT4 type strings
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
    """
    Encapsulates a single logged telemetry entry, including Python value, inferred or explicit `LoggableType`,
    custom WPILib type string, and unit metadata.

    Example:
        >>> log_val = LogValue(3.14, unit="rad/s")
        >>> log_val.log_type
        <LoggableType.Double: 5>
        >>> log_val.getWPILOGType()
        'double'
    """

    __slots__ = ("value", "log_type", "custom_type", "unit")

    log_type: "LogValue.LoggableType"
    custom_type: str
    value: Any
    unit: Optional[str]

    def __init__(
        self, value: Any, typeStr: str = "", unit: Optional[str] = None
    ) -> None:
        """
        Initializes a `LogValue`, inferring `log_type` from the Python type of `value`.

        :param value: Value to be stored (bool, int, float, str, bytes, or list).
        :param typeStr: Optional custom type string (e.g., `"struct:Pose2d"`).
        :param unit: Optional unit of measurement string (e.g., `"volts"`).
        :raises TypeError: If `value` is of an unsupported type.
        """
        self.value = value
        self.custom_type = typeStr
        self.unit = unit

        val_type = type(value)
        if val_type in _TYPE_MAP:
            self.log_type = _TYPE_MAP[val_type]
        elif val_type is list:
            if not value:
                self.log_type = LogValue.LoggableType.IntegerArray
            else:
                first_elem_type = type(value[0])
                if first_elem_type in _LIST_TYPE_MAP:
                    self.log_type = _LIST_TYPE_MAP[first_elem_type]
                elif all(isinstance(x, bool) for x in value):
                    self.log_type = LogValue.LoggableType.BooleanArray
                elif all(isinstance(x, int) for x in value):
                    self.log_type = LogValue.LoggableType.IntegerArray
                elif all(isinstance(x, float) for x in value):
                    self.log_type = LogValue.LoggableType.DoubleArray
                elif all(isinstance(x, str) for x in value):
                    self.log_type = LogValue.LoggableType.StringArray
                else:
                    raise TypeError("Unsupported list type for LogValue")
        else:
            raise TypeError(f"Unsupported type for LogValue: {val_type}")

    @staticmethod
    def withType(
        log_type: "LogValue.LoggableType",
        data: Any,
        typeStr: str = "",
        unit: Optional[str] = None,
    ) -> "LogValue":
        """
        Constructs a `LogValue` with an explicitly specified `LoggableType` without re-inferring.

        :param log_type: Explicit `LogValue.LoggableType` enum value.
        :param data: Value to store.
        :param typeStr: Optional custom type string.
        :param unit: Optional unit string.
        :return: New `LogValue` instance.
        """
        val = LogValue.__new__(LogValue)
        val.log_type = log_type
        val.value = data
        val.custom_type = typeStr
        val.unit = unit
        return val

    def getWPILOGType(self) -> str:
        """
        Gets the WPILOG binary log format type string for this value.

        :return: Custom type string if set, otherwise standard WPILOG type string (e.g. `"double"`).
        """
        if self.custom_type != "":
            return self.custom_type
        return _WPILOG_TYPES[self.log_type.value - 1]

    def getNT4Type(self) -> str:
        """
        Gets the NetworkTables 4 (NT4) topic format type string for this value.

        :return: Custom type string if set, otherwise standard NT4 type string (e.g. `"double"`).
        """
        if self.custom_type != "":
            return self.custom_type
        return _NT4_TYPES[self.log_type.value - 1]

    class LoggableType(Enum):
        """Enum representing supported primitive and array types in PyKit."""

        Raw = 1
        Boolean = 2
        Integer = 3
        Float = 4
        Double = 5
        String = 6
        BooleanArray = 7
        IntegerArray = 8
        FloatArray = 9
        DoubleArray = 10
        StringArray = 11

        def getWPILOGType(self) -> str:
            """Gets WPILOG format type string for this enum variant."""
            return _WPILOG_TYPES[self.value - 1]

        def getNT4Type(self) -> str:
            """Gets NT4 format type string for this enum variant."""
            return _NT4_TYPES[self.value - 1]

        @staticmethod
        def fromWPILOGType(typeStr: str) -> "LogValue.LoggableType":
            """Converts WPILOG type string to `LoggableType` variant."""
            if typeStr in _WPILOG_LOOKUP:
                return _WPILOG_LOOKUP[typeStr]
            return LogValue.LoggableType.Raw

        @staticmethod
        def fromNT4Type(typeStr: str) -> "LogValue.LoggableType":
            """Converts NT4 type string to `LoggableType` variant."""
            if typeStr in _NT4_LOOKUP:
                return _NT4_LOOKUP[typeStr]
            return LogValue.LoggableType.Raw



_TYPE_MAP = {
    bool: LogValue.LoggableType.Boolean,
    int: LogValue.LoggableType.Integer,
    float: LogValue.LoggableType.Double,
    str: LogValue.LoggableType.String,
    bytes: LogValue.LoggableType.Raw,
}

_LIST_TYPE_MAP = {
    bool: LogValue.LoggableType.BooleanArray,
    int: LogValue.LoggableType.IntegerArray,
    float: LogValue.LoggableType.DoubleArray,
    str: LogValue.LoggableType.StringArray,
}

_WPILOG_LOOKUP = {t: LogValue.LoggableType(i + 1) for i, t in enumerate(_WPILOG_TYPES)}
_NT4_LOOKUP = {t: LogValue.LoggableType(i + 1) for i, t in enumerate(_NT4_TYPES)}

