import json
import math
import threading
import time
import traceback
from typing import Any, Optional, Set, TypeVar, cast, overload

import telemetry
from wpiutil import Color, Color8Bit
from wpiutil import protobuf as wpiprotobuf
from wpiutil import wpistruct

from pykit.logvalue import _LIST_TYPE_MAP, _TYPE_MAP, LogValue, typed_values_equal

_T = TypeVar("_T")

_INSERT_FAILURE_LOG_INTERVAL_SECS = 5.0
_MAX_RECURSION_DEPTH = 100
_last_insert_failure_times: dict[str, float] = {}
_CLASS_DISPATCH_CACHE: dict[type[Any], tuple[int, Any]] = {}
_DISPATCH_STRUCT = 1
_DISPATCH_PROTO = 2
_DISPATCH_TELEMETRY = 3
_DISPATCH_TO_LOG = 4
_DISPATCH_COLOR = 5
_DISPATCH_OTHER = 6
_BRIDGE_PREFIX = "/_pykit_bridge"
_BRIDGE_LOCK = threading.Lock()
_bridge_backend: Optional["_LogTableTelemetryBackend"] = None
_bridge_generation = 0
_registered_bridge_generation = -1

_NATIVE_TELEMETRY_LOGGABLE = getattr(
    getattr(telemetry, "_telemetry", None), "TelemetryLoggable", None
)
_TELEMETRY_LOGGABLE_TYPES: tuple[type[Any], ...] = tuple(
    t
    for t in (_NATIVE_TELEMETRY_LOGGABLE, telemetry.TelemetryLoggable)
    if t is not None
)


def is_wpistruct_array(value: Any) -> bool:
    """Returns True if `value` is a non-empty sequence of WPIStruct items."""
    return (
        hasattr(value, "__len__")
        and hasattr(value, "__getitem__")
        and not isinstance(value, (str, bytes, bytearray, memoryview))
        and len(value) > 0
        and hasattr(value[0], "WPIStruct")
        and not isinstance(value[0], (Color, Color8Bit))
    )


def _is_telemetry_loggable(value: Any) -> bool:
    return bool(_TELEMETRY_LOGGABLE_TYPES) and isinstance(
        value, _TELEMETRY_LOGGABLE_TYPES
    )


def _get_class_dispatch(cls: type[Any]) -> tuple[int, Any]:
    cached = _CLASS_DISPATCH_CACHE.get(cls)
    if cached is not None:
        return cached
    if cls is Color or cls is Color8Bit:
        entry: tuple[int, Any] = (_DISPATCH_COLOR, None)
    elif hasattr(cls, "WPIStruct"):
        type_name = wpistruct.get_type_name(cls)
        type_str = "struct:" + type_name
        entry = (
            _DISPATCH_STRUCT,
            (type_str, type_str + "[]", "/.schema/" + type_str),
        )
    elif (proto_ser := wpiprotobuf.get_serializer(cls)) is not None:
        proto_type_str = wpiprotobuf.get_type_string(proto_ser.message_type)
        schema_key = "/.schema/proto:" + proto_ser.message_type.DESCRIPTOR.file.name
        entry = (_DISPATCH_PROTO, (proto_ser, proto_type_str, schema_key))
    elif _TELEMETRY_LOGGABLE_TYPES and issubclass(cls, _TELEMETRY_LOGGABLE_TYPES):
        entry = (_DISPATCH_TELEMETRY, None)
    elif hasattr(cls, "to_log"):
        entry = (_DISPATCH_TO_LOG, None)
    else:
        entry = (_DISPATCH_OTHER, None)
    _CLASS_DISPATCH_CACHE[cls] = entry
    return entry


def _decode_unit_property(raw: str) -> str:
    if len(raw) >= 2 and raw[0] == '"' and raw[-1] == '"':
        try:
            decoded = json.loads(raw)
            if isinstance(decoded, str):
                return decoded
        except json.JSONDecodeError:
            pass
    return raw


class _LogTableTelemetryEntry(telemetry.TelemetryEntry):
    """Bridges WPILib `TelemetryEntry` writes directly into the active `LogTable`."""

    def __init__(self, rel_key: str, backend: "_LogTableTelemetryBackend") -> None:
        super().__init__()
        self.rel_key = rel_key
        self.backend = backend
        self.unit: Optional[str] = None
        self.full_key: Optional[str] = None

    def is_discard(self) -> bool:
        return False

    def keep_duplicates(self) -> None:
        return None

    def set_property(self, key: str, value: str) -> None:
        if key != "unit":
            return
        unit = _decode_unit_property(value)
        self.unit = unit
        table = self.backend.active_table
        if table is not None and self.full_key is not None:
            existing = table.data.get(self.full_key)
            if existing is not None and existing.unit != unit:
                table.data[self.full_key] = LogValue.with_type(
                    existing.log_type,
                    existing.value,
                    existing.custom_type,
                    unit,
                )

    def _put(
        self,
        log_type: LogValue.LoggableType,
        value: Any,
        custom_type: str = "",
    ) -> None:
        table = self.backend.active_table
        if table is None:
            return
        rel = self.rel_key
        if (
            log_type == LogValue.LoggableType.STRING
            and custom_type == ""
            and (rel == ".type" or rel.endswith("/.type"))
        ):
            self.backend.record_type(rel, value)
        target_key = (
            self.backend.target_key + "/" + rel if rel else self.backend.target_key
        )
        self.full_key = table.prefix + target_key
        unit = self.unit if self.unit is not None else self.backend.unit_override
        table.put_value(
            target_key, LogValue.with_type(log_type, value, custom_type, unit)
        )

    def log_boolean(self, value: Any, _timestamp: Any) -> None:
        self._put(LogValue.LoggableType.BOOLEAN, bool(value))

    def log_boolean_array(self, value: Any, _timestamp: Any) -> None:
        self._put(LogValue.LoggableType.BOOLEAN_ARRAY, [bool(x) for x in value])

    def log_int8(self, value: Any, _timestamp: Any) -> None:
        self._put(LogValue.LoggableType.INTEGER, int(value))

    def log_int16(self, value: Any, _timestamp: Any) -> None:
        self._put(LogValue.LoggableType.INTEGER, int(value))

    def log_int16_array(self, value: Any, _timestamp: Any) -> None:
        self._put(LogValue.LoggableType.INTEGER_ARRAY, [int(x) for x in value])

    def log_int32(self, value: Any, _timestamp: Any) -> None:
        self._put(LogValue.LoggableType.INTEGER, int(value))

    def log_int32_array(self, value: Any, _timestamp: Any) -> None:
        self._put(LogValue.LoggableType.INTEGER_ARRAY, [int(x) for x in value])

    def log_int64(self, value: Any, _timestamp: Any) -> None:
        self._put(LogValue.LoggableType.INTEGER, int(value))

    def log_int64_array(self, value: Any, _timestamp: Any) -> None:
        self._put(LogValue.LoggableType.INTEGER_ARRAY, [int(x) for x in value])

    def log_float(self, value: Any, _timestamp: Any) -> None:
        self._put(LogValue.LoggableType.FLOAT, float(value))

    def log_float_array(self, value: Any, _timestamp: Any) -> None:
        self._put(LogValue.LoggableType.FLOAT_ARRAY, [float(x) for x in value])

    def log_double(self, value: Any, _timestamp: Any) -> None:
        self._put(LogValue.LoggableType.DOUBLE, float(value))

    def log_double_array(self, value: Any, _timestamp: Any) -> None:
        self._put(LogValue.LoggableType.DOUBLE_ARRAY, [float(x) for x in value])

    def log_string(self, value: str, type_string: str, _timestamp: Any) -> None:
        custom_type = "" if type_string in ("", "string") else type_string
        self._put(LogValue.LoggableType.STRING, value, custom_type)

    def log_string_array(self, value: Any, _timestamp: Any) -> None:
        self._put(LogValue.LoggableType.STRING_ARRAY, list(value))

    def log_raw(self, value: Any, type_string: str, _timestamp: Any) -> None:
        custom_type = "" if type_string in ("", "raw") else type_string
        self._put(LogValue.LoggableType.RAW, bytes(value), custom_type)


class _LogTableTelemetryBackend(telemetry.TelemetryBackend):
    """TelemetryBackend adapter capturing `TelemetryLoggable` writes into a `LogTable`."""

    def __init__(self) -> None:
        super().__init__()
        self.active_table: Optional["LogTable"] = None
        self.slot_prefix: str = ""
        self.target_key: str = ""
        self.unit_override: Optional[str] = None
        self.type_cache: dict[str, dict[str, str]] = {}
        self.schema_cache: dict[str, dict[str, tuple[str, bytes]]] = {}

    def record_type(self, rel_key: str, value: str) -> None:
        slot_types = self.type_cache.setdefault(self.slot_prefix, {})
        slot_types[rel_key] = value

    def get_entry(self, path: str) -> telemetry.TelemetryEntry:
        if path.startswith(self.slot_prefix):
            rel_key = path[len(self.slot_prefix) :]
        else:
            rel_key = path.lstrip("/")
        return _LogTableTelemetryEntry(rel_key, self)

    def remove_entry(self, _path: str) -> None:
        return None

    def has_schema(self, schema_name: str) -> bool:
        if self.active_table is None:
            return False
        return f"/.schema/{schema_name}" in self.active_table.data

    def add_schema(self, schema_name: str, type_str: str, schema: Any) -> None:
        raw = schema.encode() if isinstance(schema, str) else bytes(schema)
        self.schema_cache.setdefault(self.slot_prefix, {})[schema_name] = (
            type_str,
            raw,
        )
        if self.active_table is None:
            return
        self.active_table.data["/.schema/" + schema_name] = LogValue.with_type(
            LogValue.LoggableType.RAW, raw, type_str
        )


def _write_telemetry_loggable(
    table: "LogTable", key: str, value: Any, unit: Optional[str] = None
) -> None:
    global _bridge_backend, _registered_bridge_generation  # pylint: disable=global-statement
    with _BRIDGE_LOCK:
        if _bridge_backend is None:
            _bridge_backend = _LogTableTelemetryBackend()
        bridge_root = f"{_BRIDGE_PREFIX}/{_bridge_generation}"
        if _registered_bridge_generation != _bridge_generation:
            telemetry.TelemetryRegistry.register_backend(bridge_root, _bridge_backend)
            _registered_bridge_generation = _bridge_generation

        telem_type = value.get_telemetry_type()
        full_path = (table.prefix + key).strip("/") or "root"
        slot_table = telemetry.get_table(f"{bridge_root}/{telem_type}")
        slot_prefix = f"{bridge_root}/{telem_type}/{full_path}/"

        _bridge_backend.active_table = table
        _bridge_backend.slot_prefix = slot_prefix
        _bridge_backend.target_key = key
        _bridge_backend.unit_override = unit
        try:
            slot_table.log(full_path, value)
            cached_types = _bridge_backend.type_cache.get(slot_prefix)
            if cached_types:
                for rel_key, type_val in cached_types.items():
                    sub_key = f"{key}/{rel_key}"
                    if (table.prefix + sub_key) not in table.data:
                        table.put_value(
                            sub_key,
                            LogValue.with_type(LogValue.LoggableType.STRING, type_val),
                        )
            cached_schemas = _bridge_backend.schema_cache.get(slot_prefix)
            if cached_schemas:
                for schema_name, (schema_type, schema_raw) in cached_schemas.items():
                    schema_key = "/.schema/" + schema_name
                    if schema_key not in table.data:
                        table.data[schema_key] = LogValue.with_type(
                            LogValue.LoggableType.RAW, schema_raw, schema_type
                        )
        finally:
            _bridge_backend.active_table = None
            _bridge_backend.unit_override = None


class LogTable:
    """Timestamped table of log entries for a single robot loop cycle."""

    __slots__ = ("prefix", "depth", "_timestamp", "data", "metadata")

    prefix: str
    depth: int
    _timestamp: int
    data: dict[str, LogValue]
    metadata: dict[str, dict[str, Any]]

    def __init__(self, timestamp: int, prefix: str = "/") -> None:
        self._timestamp = timestamp
        self.prefix = prefix
        self.depth = 0
        self.data = {}
        self.metadata = {}

    @staticmethod
    def clone(source: "LogTable") -> "LogTable":
        """Creates a shallow copy of `source` with its own data dict."""
        new_table = LogTable.__new__(LogTable)
        new_table._timestamp = source._timestamp
        new_table.prefix = source.prefix
        new_table.depth = source.depth
        new_table.data = source.data.copy()
        new_table.metadata = source.metadata.copy()
        return new_table

    @staticmethod
    def clear_caches() -> None:
        """Clears module-level telemetry bridge, class dispatch, and failure-throttle caches."""
        global _bridge_generation  # pylint: disable=global-statement
        _last_insert_failure_times.clear()
        _CLASS_DISPATCH_CACHE.clear()
        with _BRIDGE_LOCK:
            if _bridge_backend is not None:
                _bridge_backend.type_cache.clear()
                _bridge_backend.schema_cache.clear()
            _bridge_generation += 1

    def get_timestamp(self) -> int:
        """Gets the table frame timestamp in nanoseconds."""
        return self._timestamp

    def set_timestamp(self, timestamp: int) -> None:
        """Sets the table frame timestamp in nanoseconds."""
        self._timestamp = timestamp

    def write_allowed(
        self,
        key: str,
        log_type: LogValue.LoggableType,
        custom_type: str,
    ) -> bool:
        """Validates if writing `key` matches existing type metadata."""
        full_key = self.prefix + key
        if (current_val := self.data.get(full_key)) is None:
            return True
        if current_val.log_type != log_type:
            print(
                f"Failed to write {key}:\nAttempted {log_type} but type is {current_val.log_type}"
            )
            return False
        if custom_type != current_val.custom_type:
            print(
                f"Failed to write {key}:\nAttempted {custom_type} but type is {current_val.custom_type}"
            )
            return False
        return True

    def add_struct_schema_nest(self, struct_name: str, schema: str) -> None:
        """Adds a nested WPILib struct schema definition to `/.schema/`."""
        key = "/.schema/" + struct_name
        if key in self.data:
            return
        self.data[key] = LogValue.with_type(
            LogValue.LoggableType.RAW, schema.encode(), "structschema"
        )

    def add_struct_schema(self, struct: Any, seen: Set[str]) -> None:
        """Adds WPILib struct schema definitions for `struct` and nested fields."""
        type_string = "struct:" + wpistruct.get_type_name(struct.__class__)
        key = "/.schema/" + type_string
        if key in self.data:
            return
        seen.add(type_string)
        schema = wpistruct.get_schema(struct.__class__)
        self.data[key] = LogValue.with_type(
            LogValue.LoggableType.RAW, schema.encode(), "structschema"
        )

        wpistruct.for_each_nested(struct.__class__, self.add_struct_schema_nest)
        seen.remove(type_string)

    def add_proto_schema(self, msg_type: Any) -> None:
        """Adds WPILib protobuf FileDescriptorProto schemas to `/.schema/`."""
        wpiprotobuf.for_each_descriptor(
            msg_type,
            lambda name: f"/.schema/{name}" in self.data,
            lambda name, raw: self.data.__setitem__(
                f"/.schema/{name}",
                LogValue.with_type(
                    LogValue.LoggableType.RAW, raw, wpiprotobuf.SCHEMA_TYPE
                ),
            ),
        )

    def put(
        self,
        key: str,
        value: Any,
        type_str: str = "",
        unit: Optional[str] = None,
    ) -> None:
        """Puts a value, struct, protobuf, `TelemetryLoggable`, or 2D sequence into the table."""
        if value is None:
            return
        val_type = type(value)
        prim_type = _TYPE_MAP.get(val_type)
        if prim_type is not None:
            full_key = self.prefix + key
            current_val = self.data.get(full_key)
            if current_val is not None:
                if (
                    current_val.log_type != prim_type
                    or current_val.custom_type != type_str
                ):
                    self._report_insert_failure(
                        full_key, value, prim_type, type_str, current_val
                    )
                    return
                if current_val.unit == unit:
                    # pylint: disable-next=unidiomatic-typecheck
                    if type(current_val.value) is val_type and (
                        current_val.value == value
                        or (
                            val_type is float
                            and math.isnan(value)
                            and math.isnan(current_val.value)
                        )
                    ):
                        return
            lv = LogValue.__new__(LogValue)
            lv.log_type = prim_type
            lv.value = value
            lv.custom_type = type_str
            lv.unit = unit
            self.data[full_key] = lv
            return
        if val_type is list or val_type is tuple:
            self._put_sequence(key, value, type_str, unit)
            return

        kind, extra = _get_class_dispatch(val_type)
        if kind == _DISPATCH_STRUCT:
            struct_type_str, _, schema_key = extra
            if schema_key not in self.data:
                self.add_struct_schema(value, set())
            self._put_cached_raw(key, wpistruct.pack(value), struct_type_str, unit)
        elif kind == _DISPATCH_PROTO:
            proto_ser, proto_type_str, schema_key = extra
            if schema_key not in self.data:
                self.add_proto_schema(proto_ser.message_type)
            self._put_cached_raw(key, proto_ser.serialize(value), proto_type_str, unit)
        elif kind == _DISPATCH_TELEMETRY:
            _write_telemetry_loggable(self, key, value, unit)
        elif kind == _DISPATCH_TO_LOG:
            if self.depth > _MAX_RECURSION_DEPTH:
                print(
                    f"[PyKit] Detected recursive table structure when logging {self.prefix}{key}."
                )
                return
            value.to_log(self, key)
        else:
            self.put_value(key, LogValue(value, type_str, unit))

    def _put_cached_raw(
        self,
        key: str,
        raw_bytes: bytes,
        custom_type: str,
        unit: Optional[str],
    ) -> None:
        full_key = self.prefix + key
        current_val = self.data.get(full_key)
        if (
            current_val is not None
            and current_val.log_type == LogValue.LoggableType.RAW
            and current_val.custom_type == custom_type
            and current_val.unit == unit
            and current_val.value == raw_bytes
        ):
            return
        self.put_value(
            key,
            LogValue.with_type(LogValue.LoggableType.RAW, raw_bytes, custom_type, unit),
        )

    def _put_homogeneous_sequence(
        self,
        key: str,
        value: list[Any] | tuple[Any, ...],
        list_log_type: LogValue.LoggableType,
        type_str: str,
        unit: Optional[str],
    ) -> None:
        full_key = self.prefix + key
        current_val = self.data.get(full_key)
        seq = list(value)
        if current_val is not None:
            if (
                current_val.log_type != list_log_type
                or current_val.custom_type != type_str
            ):
                self._report_insert_failure(
                    full_key, seq, list_log_type, type_str, current_val
                )
                return
            if current_val.unit == unit and typed_values_equal(seq, current_val.value):
                return
        self.data[full_key] = LogValue.with_type(list_log_type, seq, type_str, unit)

    def _put_sequence(
        self,
        key: str,
        value: list[Any] | tuple[Any, ...],
        type_str: str,
        unit: Optional[str],
    ) -> None:
        if not value:
            if f"{self.prefix}{key}/length" in self.data:
                self.put(f"{key}/length", 0)
            if f"{self.prefix}{key}" not in self.data:
                return
            self.put_value(
                key,
                LogValue.with_type(
                    LogValue.LoggableType.INTEGER_ARRAY, [], type_str, unit
                ),
            )
            return

        first = value[0]
        first_type = type(first)
        list_log_type = _LIST_TYPE_MAP.get(first_type)
        # pylint: disable-next=unidiomatic-typecheck
        if list_log_type is not None and all(type(x) is first_type for x in value):
            self._put_homogeneous_sequence(key, value, list_log_type, type_str, unit)
            return

        first_kind, first_extra = _get_class_dispatch(first_type)
        # pylint: disable-next=unidiomatic-typecheck
        if first_kind == _DISPATCH_STRUCT and all(type(x) is first_type for x in value):
            _, struct_arr_type_str, schema_key = first_extra
            if schema_key not in self.data:
                self.add_struct_schema(first, set())
            seq = list(value) if isinstance(value, tuple) else value
            self._put_cached_raw(
                key, wpistruct.pack_array(seq), struct_arr_type_str, unit
            )
        elif isinstance(first, (bytes, bytearray, memoryview)) and all(
            isinstance(x, (bytes, bytearray, memoryview)) for x in value
        ):
            self.put(f"{key}/length", len(value))
            for idx, item in enumerate(value):
                self.put(f"{key}/{idx}", item, type_str=type_str, unit=unit)
        elif isinstance(first, (list, tuple)) and all(
            isinstance(x, (list, tuple)) for x in value
        ):
            self.put(f"{key}/length", len(value))
            sample_lv = self._infer_row_template(value, type_str, unit)
            for idx, row in enumerate(value):
                if row:
                    self.put(f"{key}/{idx}", row, type_str=type_str, unit=unit)
                elif sample_lv is not None:
                    empty_val: Any = (
                        b"" if sample_lv.custom_type.startswith("struct:") else []
                    )
                    row_full_key = f"{self.prefix}{key}/{idx}"
                    typed_empty = LogValue.with_type(
                        sample_lv.log_type, empty_val, sample_lv.custom_type, unit
                    )
                    existing = self.data.get(row_full_key)
                    if existing is None or (
                        existing.log_type == typed_empty.log_type
                        and existing.custom_type == typed_empty.custom_type
                    ):
                        self.data[row_full_key] = typed_empty
                else:
                    self.put_value(
                        f"{key}/{idx}",
                        LogValue.with_type(
                            LogValue.LoggableType.INTEGER_ARRAY, [], type_str, unit
                        ),
                    )
        else:
            self.put_value(key, LogValue(value, type_str, unit))

    def _infer_row_template(
        self,
        rows: list[Any] | tuple[Any, ...],
        type_str: str,
        unit: Optional[str],
    ) -> Optional[LogValue]:
        for row in rows:
            if not row:
                continue
            if is_wpistruct_array(row):
                return LogValue.with_type(
                    LogValue.LoggableType.RAW,
                    b"",
                    "struct:" + wpistruct.get_type_name(row[0].__class__) + "[]",
                    unit,
                )
            return LogValue(row, type_str, unit)
        return None

    def _report_insert_failure(
        self,
        full_key: str,
        attempted_val: Any,
        log_type: LogValue.LoggableType,
        custom_type: str,
        current_val: LogValue,
    ) -> None:
        now = time.monotonic()
        last_logged = _last_insert_failure_times.get(full_key)
        if (
            last_logged is None
            or (now - last_logged) >= _INSERT_FAILURE_LOG_INTERVAL_SECS
        ):
            _last_insert_failure_times[full_key] = now
            stack = "".join(traceback.format_stack())
            expected = (
                f"{current_val.log_type} ({current_val.custom_type})"
                if current_val.custom_type
                else str(current_val.log_type)
            )
            attempted = f"{log_type} ({custom_type})" if custom_type else str(log_type)
            print(
                f"Failed to insert {attempted_val} for {full_key}: "
                f"attempted {attempted} but type is {expected}\n{stack}",
                end="",
            )

    def put_value(self, key: str, log_value: LogValue) -> None:
        """Puts a pre-constructed `LogValue` into the table."""
        full_key = self.prefix + key
        val = log_value.value
        current_val = self.data.get(full_key)

        if isinstance(val, list) and not val and current_val is not None:
            log_value.log_type = current_val.log_type
            log_value.custom_type = current_val.custom_type
            if current_val.custom_type.startswith("struct"):
                log_value.value = b""
            self.data[full_key] = log_value
            return

        if current_val is None or (
            current_val.log_type == log_value.log_type
            and current_val.custom_type == log_value.custom_type
        ):
            self.data[full_key] = log_value
        else:
            self._report_insert_failure(
                full_key,
                log_value.value,
                log_value.log_type,
                log_value.custom_type,
                current_val,
            )

    def get(self, key: str, default_value: Any) -> Any:
        """Gets a raw value from the table."""
        if (log_value := self.data.get(self.prefix + key)) is not None:
            return log_value.value
        return default_value

    def get_raw(self, key: str, default_value: bytes) -> bytes:
        """Gets a `bytes` value from the table."""
        if (
            log_value := self.data.get(self.prefix + key)
        ) is not None and log_value.log_type == LogValue.LoggableType.RAW:
            return cast(bytes, log_value.value)
        return default_value

    def get_boolean(self, key: str, default_value: bool) -> bool:
        """Gets a `bool` value from the table."""
        if (
            log_value := self.data.get(self.prefix + key)
        ) is not None and log_value.log_type == LogValue.LoggableType.BOOLEAN:
            return cast(bool, log_value.value)
        return default_value

    def get_integer(self, key: str, default_value: int) -> int:
        """Gets an `int` value from the table."""
        if (
            log_value := self.data.get(self.prefix + key)
        ) is not None and log_value.log_type == LogValue.LoggableType.INTEGER:
            return cast(int, log_value.value)
        return default_value

    def get_float(self, key: str, default_value: float) -> float:
        """Gets a `float` value from the table."""
        if (
            log_value := self.data.get(self.prefix + key)
        ) is not None and log_value.log_type == LogValue.LoggableType.FLOAT:
            return cast(float, log_value.value)
        return default_value

    def get_double(self, key: str, default_value: float) -> float:
        """Gets a double `float` value from the table."""
        if (log_value := self.data.get(self.prefix + key)) is not None:
            if log_value.log_type == LogValue.LoggableType.DOUBLE:
                return cast(float, log_value.value)
            if log_value.log_type == LogValue.LoggableType.INTEGER:
                return float(cast(int, log_value.value))
        return default_value

    def get_string(self, key: str, default_value: str) -> str:
        """Gets a `str` value from the table."""
        if (
            log_value := self.data.get(self.prefix + key)
        ) is not None and log_value.log_type == LogValue.LoggableType.STRING:
            return cast(str, log_value.value)
        return default_value

    def get_boolean_array(self, key: str, default_value: list[bool]) -> list[bool]:
        """Gets a `list[bool]` value from the table."""
        if (
            log_value := self.data.get(self.prefix + key)
        ) is not None and log_value.log_type == LogValue.LoggableType.BOOLEAN_ARRAY:
            return list(cast(list[bool], log_value.value))
        return default_value

    def get_integer_array(self, key: str, default_value: list[int]) -> list[int]:
        """Gets a `list[int]` value from the table."""
        if (
            log_value := self.data.get(self.prefix + key)
        ) is not None and log_value.log_type == LogValue.LoggableType.INTEGER_ARRAY:
            return list(cast(list[int], log_value.value))
        return default_value

    def get_float_array(self, key: str, default_value: list[float]) -> list[float]:
        """Gets a `list[float]` value from the table."""
        if (
            log_value := self.data.get(self.prefix + key)
        ) is not None and log_value.log_type == LogValue.LoggableType.FLOAT_ARRAY:
            return list(cast(list[float], log_value.value))
        return default_value

    def get_double_array(self, key: str, default_value: list[float]) -> list[float]:
        """Gets a double `list[float]` value from the table."""
        if (log_value := self.data.get(self.prefix + key)) is not None:
            if log_value.log_type == LogValue.LoggableType.DOUBLE_ARRAY:
                return list(cast(list[float], log_value.value))
            if log_value.log_type == LogValue.LoggableType.INTEGER_ARRAY:
                return [float(x) for x in cast(list[int], log_value.value)]
        return default_value

    def get_string_array(self, key: str, default_value: list[str]) -> list[str]:
        """Gets a `list[str]` value from the table."""
        if (
            log_value := self.data.get(self.prefix + key)
        ) is not None and log_value.log_type == LogValue.LoggableType.STRING_ARRAY:
            return list(cast(list[str], log_value.value))
        return default_value

    def get_color(self, key: str, default_value: Color) -> Color:
        """Gets a `wpiutil.Color` parsed from its logged hex string."""
        hex_str = self.get_string(key, "")
        if not hex_str:
            return default_value
        try:
            return Color.from_string(hex_str)
        except (ValueError, RuntimeError):
            return default_value

    def get_color8bit(self, key: str, default_value: Color8Bit) -> Color8Bit:
        """Gets a `wpiutil.Color8Bit` parsed from its logged hex string."""
        hex_str = self.get_string(key, "")
        if not hex_str:
            return default_value
        try:
            return Color8Bit(Color.from_string(hex_str))
        except (ValueError, RuntimeError):
            return default_value

    def get_proto(self, key: str, proto_type: type[_T], default_value: _T) -> _T:
        """Gets and unpacks a `WPIProto` or protobuf `Message` entry from the table."""
        serializer = wpiprotobuf.get_serializer(proto_type)
        if serializer is None:
            return default_value
        log_value = self.data.get(self.prefix + key)
        expected_type = wpiprotobuf.get_type_string(serializer.message_type)
        if (
            log_value is not None
            and log_value.log_type == LogValue.LoggableType.RAW
            and log_value.custom_type == expected_type
            and log_value.value
        ):
            try:
                return cast(_T, serializer.deserialize(log_value.value))
            except (ValueError, RuntimeError):
                return default_value
        return default_value

    def get_struct(self, key: str, struct_type: type[_T], default_value: _T) -> _T:
        """Gets and unpacks a `WPIStruct` entry from the table."""
        log_value = self.data.get(self.prefix + key)
        expected_type = "struct:" + wpistruct.get_type_name(struct_type)
        if (
            log_value is not None
            and log_value.log_type == LogValue.LoggableType.RAW
            and log_value.custom_type == expected_type
            and log_value.value
        ):
            try:
                return cast(_T, wpistruct.unpack(struct_type, log_value.value))
            except (ValueError, RuntimeError):
                return default_value
        return default_value

    def get_struct_array(
        self, key: str, struct_type: type[_T], default_value: list[_T]
    ) -> list[_T]:
        """Gets and unpacks a `WPIStruct` array entry from the table."""
        log_value = self.data.get(self.prefix + key)
        expected_type = "struct:" + wpistruct.get_type_name(struct_type) + "[]"
        if (
            log_value is not None
            and log_value.log_type == LogValue.LoggableType.RAW
            and log_value.custom_type == expected_type
        ):
            if not log_value.value:
                return []
            try:
                return cast(
                    list[_T], wpistruct.unpack_array(struct_type, log_value.value)
                )
            except (ValueError, RuntimeError):
                return default_value
        return default_value

    def _parse_color_list(self, key: str, as_8bit: bool) -> list[Any]:
        parsed: list[Any] = []
        for hex_str in self.get_string_array(key, []):
            try:
                color = Color.from_string(hex_str)
                parsed.append(Color8Bit(color) if as_8bit else color)
            except (ValueError, RuntimeError):
                pass
        return parsed

    def get_typed_list(
        self, key: str, elem_type: type[_T], default_value: list[_T]
    ) -> list[_T]:
        """Gets a 1D list of `elem_type` (primitives, `Enum`, `Color`, `Color8Bit`, `WPIStruct`, `bytes`)."""
        if elem_type is bytes:
            if (self.prefix + key + "/length") not in self.data:
                return default_value
            length = self.get_integer(f"{key}/length", 0)
            return cast(
                list[_T], [self.get_raw(f"{key}/{i}", b"") for i in range(length)]
            )

        log_value = self.data.get(self.prefix + key)
        if log_value is None:
            return default_value

        result: Any = default_value
        if elem_type is bool:
            result = self.get_boolean_array(key, cast(list[bool], default_value))
        elif elem_type is int:
            result = self.get_integer_array(key, cast(list[int], default_value))
        elif elem_type is float:
            if log_value.log_type == LogValue.LoggableType.FLOAT_ARRAY:
                result = self.get_float_array(key, cast(list[float], default_value))
            else:
                result = self.get_double_array(key, cast(list[float], default_value))
        elif elem_type is str:
            result = self.get_string_array(key, cast(list[str], default_value))
        elif elem_type in (Color, Color8Bit):
            if log_value.log_type == LogValue.LoggableType.STRING_ARRAY:
                result = self._parse_color_list(key, elem_type is Color8Bit)
        elif hasattr(elem_type, "__members__"):
            if log_value.log_type == LogValue.LoggableType.STRING_ARRAY:
                members = getattr(elem_type, "__members__")
                result = [members[s] for s in log_value.value if s in members]
        elif hasattr(elem_type, "WPIStruct"):
            result = self.get_struct_array(key, elem_type, default_value)
        elif isinstance(log_value.value, list):
            result = list(log_value.value)
        return cast(list[_T], result)

    @overload
    def get_2d(
        self, key: str, elem_type: type[bytes], default_value: list[bytes]
    ) -> list[bytes]: ...

    @overload
    def get_2d(
        self, key: str, elem_type: type[_T], default_value: list[list[_T]]
    ) -> list[list[_T]]: ...

    def get_2d(
        self,
        key: str,
        elem_type: type[_T],
        default_value: list[bytes] | list[list[_T]],
    ) -> list[bytes] | list[list[_T]]:
        """Gets a 2D array (`list[bytes]` or `list[list[elem_type]]`) from the table."""
        if (self.prefix + key + "/length") not in self.data:
            return default_value
        length = self.get_integer(f"{key}/length", 0)
        if elem_type is bytes:
            return [self.get_raw(f"{key}/{i}", b"") for i in range(length)]
        return [self.get_typed_list(f"{key}/{i}", elem_type, []) for i in range(length)]

    def get_all(self, subtable_only: bool = False) -> dict[str, LogValue]:
        """Returns all entries in the table, optionally filtered by `self.prefix`."""
        if not subtable_only:
            return self.data
        pref = self.prefix
        return {key: value for key, value in self.data.items() if key.startswith(pref)}

    def get_subtable(self, subtable_prefix: str) -> "LogTable":
        """Creates a child `LogTable` sharing `self.data` with an extended prefix."""
        subtable = LogTable(self._timestamp, self.prefix + subtable_prefix + "/")
        subtable.data = self.data
        subtable.metadata = self.metadata
        subtable.depth = self.depth + 1
        return subtable

    def set_metadata(self, key: str, prop: str, value: Any) -> None:
        """Sets a JSON-serializable metadata property for a field."""
        if not key or not prop or value is None:
            return
        if isinstance(value, float) and not math.isfinite(value):
            return
        full_key = self.prefix + key
        existing = self.metadata.get(full_key)
        if (
            existing is not None
            and prop in existing
            and type(existing[prop]) is type(value)
            and existing[prop] == value
        ):
            return
        updated = {} if existing is None else existing.copy()
        updated[prop] = value
        self.metadata[full_key] = updated

    def get_metadata(self, key: str) -> Optional[dict[str, Any]]:
        """Returns a copy of metadata properties for a field, or None if unset."""
        val = self.metadata.get(self.prefix + key)
        return val.copy() if val is not None else None

    def get_all_metadata(
        self, subtable_only: bool = False
    ) -> dict[str, dict[str, Any]]:
        """Returns all field metadata maps, optionally filtered and stripped by prefix."""
        if not subtable_only:
            return self.metadata
        pref = self.prefix
        pref_len = len(pref)
        return {
            key[pref_len:]: value
            for key, value in self.metadata.items()
            if key.startswith(pref)
        }
