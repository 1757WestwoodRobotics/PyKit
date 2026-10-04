from typing import Any, Optional, Set, cast

from wpiutil import wpistruct
from pykit.logvalue import LogValue


class LogTable:
    """
    Represents a timestamped table of log entries for a single robot loop cycle.

    Stores log keys mapping to `LogValue` instances, supporting hierarchical subtables,
    WPILib struct serialization, primitive type checking, and fast cloning.

    Example:
        >>> table = LogTable(1000, "/RealOutputs")
        >>> table.put("Speed", 3.14)
        >>> speed = table.getDouble("Speed", 0.0)
    """

    __slots__ = ("prefix", "depth", "_timestamp", "data")

    prefix: str
    depth: int
    _timestamp: int
    data: dict[str, LogValue]

    def __init__(self, timestamp: int, prefix: str = "/") -> None:
        """
        Initializes a `LogTable` instance.

        :param timestamp: Hardware timestamp in microseconds.
        :param prefix: Log key prefix string (defaults to `"/"`).

        Example:
            >>> table = LogTable(1000, "/RealOutputs")
        """
        self._timestamp = timestamp
        self.prefix = prefix
        self.depth = 0
        self.data = {}

    @staticmethod
    def clone(source: "LogTable") -> "LogTable":
        """
        Creates a shallow copy of a `LogTable`.

        :param source: The source `LogTable` instance to clone.
        :return: A new `LogTable` with shared data dictionary keys.

        Example:
            >>> cloned_table = LogTable.clone(source_table)
        """
        newTable = LogTable.__new__(LogTable)
        newTable._timestamp = source._timestamp
        newTable.prefix = source.prefix
        newTable.depth = source.depth
        newTable.data = source.data.copy()
        return newTable

    def getTimestamp(self) -> int:
        """
        Gets the table frame timestamp in microseconds.

        :return: Timestamp in microseconds.
        """
        return self._timestamp

    def setTimestamp(self, timestamp: int) -> None:
        """
        Sets the table frame timestamp.

        :param timestamp: Microseconds timestamp value.
        """
        self._timestamp = timestamp

    def writeAllowed(
        self,
        key: str,
        logType: LogValue.LoggableType,
        customType: str,
    ) -> bool:
        """
        Validates if writing a entry to `key` is allowed without type mismatches.

        :param key: Log key name.
        :param logType: Target `LogValue.LoggableType`.
        :param customType: Custom type string.
        :return: True if allowed, False if type mismatch occurs.
        """
        full_key = self.prefix + key
        if (currentVal := self.data.get(full_key)) is None:
            return True
        if currentVal.log_type != logType:
            print(
                f"Failed to write {key}:\nAttempted {logType} but type is {currentVal.log_type}"
            )
            return False
        if customType != currentVal.custom_type:
            print(
                f"Failed to write {key}:\nAttempted {customType} but type is {currentVal.custom_type}"
            )
            return False
        return True

    def addStructSchemaNest(self, structname: str, schema: str) -> None:
        """Adds a nested WPILib struct schema definition to `/.schema/`."""
        key = "/.schema/" + structname
        if key in self.data:
            return
        self.data[key] = LogValue.withType(
            LogValue.LoggableType.Raw, schema.encode(), "structschema"
        )

    def addStructSchema(self, struct: Any, seen: Set[str]) -> None:
        """Adds WPILib struct schema definitions for `struct` and its nested fields to `/.schema/`."""
        typeString = "struct:" + wpistruct.getTypeName(struct.__class__)
        key = "/.schema/" + typeString
        if key in self.data:
            return
        seen.add(typeString)
        schema = wpistruct.getSchema(struct.__class__)
        self.data[key] = LogValue.withType(
            LogValue.LoggableType.Raw, schema.encode(), "structschema"
        )

        wpistruct.forEachNested(struct.__class__, self.addStructSchemaNest)
        seen.remove(typeString)

    def put(self, key: str, value: Any, typeStr: str = "", unit: Optional[str] = None) -> None:
        """
        Puts a value into the log table.

        Automatically serializes WPILib structs and struct arrays, infers types,
        and wraps values in `LogValue` instances.

        :param key: Log entry key (e.g. `"Drive/LeftVelocity"`).
        :param value: Value to store (int, float, bool, str, list, bytes, or WPILib struct).
        :param typeStr: Optional custom type string.
        :param unit: Optional unit of measurement string.

        Example:
            >>> table.put("Drive/LeftVelocity", 3.5, unit="m/s")
            >>> table.put("Odometry/RobotPose", pose)
        """
        if hasattr(value, "WPIStruct"):
            self.addStructSchema(value, set())
            log_value = LogValue.withType(
                LogValue.LoggableType.Raw,
                wpistruct.pack(value),
                "struct:" + wpistruct.getTypeName(value.__class__),
            )
        elif (
            hasattr(value, "__iter__")
            and len(value) > 0
            and hasattr(value[0], "WPIStruct")
        ):
            self.addStructSchema(value[0], set())
            log_value = LogValue.withType(
                LogValue.LoggableType.Raw,
                wpistruct.packArray(value),
                "struct:" + wpistruct.getTypeName(value[0].__class__) + "[]",
            )
        else:
            log_value = LogValue(value, typeStr, unit)
        self.putValue(key, log_value)

    def putValue(self, key: str, log_value: LogValue) -> None:
        """
        Puts a pre-constructed `LogValue` instance into the table.

        :param key: Log entry key.
        :param log_value: The `LogValue` instance to store.
        """
        full_key = self.prefix + key
        val = log_value.value

        if type(val) is list and not val:
            currentVal = self.data.get(full_key)
            if currentVal is not None:
                log_value.log_type = currentVal.log_type
                log_value.custom_type = currentVal.custom_type
                if currentVal.custom_type.startswith("struct"):
                    log_value.value = b""
            else:
                return

        currentVal = self.data.get(full_key)
        if currentVal is None:
            self.data[full_key] = log_value
        elif (
            currentVal.log_type == log_value.log_type
            and currentVal.custom_type == log_value.custom_type
        ):
            self.data[full_key] = log_value
        else:
            print(f"Failed to insert {log_value.value}")

    def get(self, key: str, defaultValue: Any) -> Any:
        """
        Gets a raw value from the table.

        :param key: Entry key.
        :param defaultValue: Fallback value if key does not exist.
        :return: Retrieved value or fallback.
        """
        if (log_value := self.data.get(self.prefix + key)) is not None:
            return log_value.value
        return defaultValue

    def getRaw(self, key: str, defaultValue: bytes) -> bytes:
        """Gets a `bytes` value from the table."""
        if (
            log_value := self.data.get(self.prefix + key)
        ) is not None and log_value.log_type == LogValue.LoggableType.Raw:
            return cast(bytes, log_value.value)
        return defaultValue

    def getBoolean(self, key: str, defaultValue: bool) -> bool:
        """Gets a `bool` value from the table."""
        if (
            log_value := self.data.get(self.prefix + key)
        ) is not None and log_value.log_type == LogValue.LoggableType.Boolean:
            return cast(bool, log_value.value)
        return defaultValue

    def getInteger(self, key: str, defaultValue: int) -> int:
        """Gets an `int` value from the table."""
        if (
            log_value := self.data.get(self.prefix + key)
        ) is not None and log_value.log_type == LogValue.LoggableType.Integer:
            return cast(int, log_value.value)
        return defaultValue

    def getFloat(self, key: str, defaultValue: float) -> float:
        """Gets a `float` value from the table."""
        if (
            log_value := self.data.get(self.prefix + key)
        ) is not None and log_value.log_type == LogValue.LoggableType.Float:
            return cast(float, log_value.value)
        return defaultValue

    def getDouble(self, key: str, defaultValue: float) -> float:
        """Gets a double `float` value from the table."""
        if (
            log_value := self.data.get(self.prefix + key)
        ) is not None and log_value.log_type == LogValue.LoggableType.Double:
            return cast(float, log_value.value)
        return defaultValue

    def getString(self, key: str, defaultValue: str) -> str:
        """Gets a `str` value from the table."""
        if (
            log_value := self.data.get(self.prefix + key)
        ) is not None and log_value.log_type == LogValue.LoggableType.String:
            return cast(str, log_value.value)
        return defaultValue

    def getBooleanArray(self, key: str, defaultValue: list[bool]) -> list[bool]:
        """Gets a `list[bool]` value from the table."""
        if (
            log_value := self.data.get(self.prefix + key)
        ) is not None and log_value.log_type == LogValue.LoggableType.BooleanArray:
            return cast(list[bool], log_value.value)
        return defaultValue

    def getIntegerArray(self, key: str, defaultValue: list[int]) -> list[int]:
        """Gets a `list[int]` value from the table."""
        if (
            log_value := self.data.get(self.prefix + key)
        ) is not None and log_value.log_type == LogValue.LoggableType.IntegerArray:
            return cast(list[int], log_value.value)
        return defaultValue

    def getFloatArray(self, key: str, defaultValue: list[float]) -> list[float]:
        """Gets a `list[float]` value from the table."""
        if (
            log_value := self.data.get(self.prefix + key)
        ) is not None and log_value.log_type == LogValue.LoggableType.FloatArray:
            return cast(list[float], log_value.value)
        return defaultValue

    def getDoubleArray(self, key: str, defaultValue: list[float]) -> list[float]:
        """Gets a double `list[float]` value from the table."""
        if (
            log_value := self.data.get(self.prefix + key)
        ) is not None and log_value.log_type == LogValue.LoggableType.DoubleArray:
            return cast(list[float], log_value.value)
        return defaultValue

    def getStringArray(self, key: str, defaultValue: list[str]) -> list[str]:
        """Gets a `list[str]` value from the table."""
        if (
            log_value := self.data.get(self.prefix + key)
        ) is not None and log_value.log_type == LogValue.LoggableType.StringArray:
            return cast(list[str], log_value.value)
        return defaultValue

    def getAll(self, subtableOnly: bool = False) -> dict[str, LogValue]:
        """
        Returns all entries in the log table.

        :param subtableOnly: If True, returns only entries under `self.prefix`.
        :return: Dictionary mapping key strings to `LogValue` instances.
        """
        if not subtableOnly:
            return self.data
        pref = self.prefix
        return {key: value for key, value in self.data.items() if key.startswith(pref)}

    def getSubTable(self, subtablePrefix: str) -> "LogTable":
        """
        Creates a child `LogTable` sharing the underlying data dictionary with an extended prefix.

        :param subtablePrefix: Subtable prefix string (e.g., `"DriverStation"`).
        :return: New child `LogTable` instance.

        Example:
            >>> subtable = table.getSubTable("Drive")
        """
        subtable = LogTable(self._timestamp, self.prefix + subtablePrefix + "/")
        subtable.data = self.data
        subtable.depth = self.depth + 1
        return subtable


