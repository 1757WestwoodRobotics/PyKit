import json
import lzma
from typing import Any, Iterator, Optional, TypeVar

from wpilog import DataLogReader, DataLogRecord

from pykit.logreplaysource import LogReplaySource
from pykit.logtable import LogTable
from pykit.logvalue import LogValue
from pykit.wpilog import wpilogconstants

T = TypeVar("T")


def _safe_next(val: Iterator[T]) -> Optional[T]:
    try:
        return next(val)
    except StopIteration:
        return None


def _parse_metadata(metadata: str) -> dict[str, Any]:
    if not metadata:
        return {}
    try:
        parsed = json.loads(metadata)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _parse_unit(metadata: str) -> Optional[str]:
    unit = _parse_metadata(metadata).get("unit")
    return unit if isinstance(unit, str) else None


def _apply_metadata(
    table: LogTable,
    entry_name: Optional[str],
    parsed_metadata: dict[str, Any],
    timestamp_key: str,
) -> None:
    if entry_name is None or entry_name == timestamp_key:
        return
    table_key = entry_name[1:] if entry_name.startswith("/") else entry_name
    if table_key.startswith("ReplayOutputs"):
        return
    for prop, value in parsed_metadata.items():
        if prop == "source":
            continue
        table.set_metadata(table_key, prop, value)


_DECOMPRESS_CHUNK_BYTES = 65_536


def _decompress_wpilogxz(filename: str) -> Optional[bytes]:
    out = bytearray()
    try:
        with open(filename, "rb") as stream:
            decompressor = lzma.LZMADecompressor(format=lzma.FORMAT_XZ)
            while chunk := stream.read(_DECOMPRESS_CHUNK_BYTES):
                data = chunk
                while data:
                    try:
                        if decompressor.eof:
                            decompressor = lzma.LZMADecompressor(format=lzma.FORMAT_XZ)
                        out.extend(decompressor.decompress(data))
                    except (lzma.LZMAError, EOFError):
                        return bytes(out) if out else None
                    if decompressor.eof and decompressor.unused_data:
                        data = decompressor.unused_data
                        decompressor = lzma.LZMADecompressor(format=lzma.FORMAT_XZ)
                    else:
                        break
    except OSError:
        return None
    return bytes(out)


class WPILOGReader(LogReplaySource):
    """Reads `.wpilog` and `.wpilogxz` files recorded with nanosecond timestamps for replay."""

    timestamp: Optional[int]

    def __init__(self, filename: str) -> None:
        self.filename = filename
        self.is_valid = False
        self.records: Iterator[DataLogRecord] = iter(())
        self.entry_ids: dict[int, str] = {}
        self.entry_types: dict[int, LogValue.LoggableType] = {}
        self.entry_custom_types: dict[int, str] = {}
        self.entry_units: dict[int, str] = {}
        self._decompressed_data: Optional[bytes] = None
        self.timestamp = None

    def start(self) -> None:
        """Opens and validates the `.wpilog` or `.wpilogxz` file."""
        if self.filename.lower().endswith(".wpilogxz"):
            self._decompressed_data = _decompress_wpilogxz(self.filename)
            if self._decompressed_data is None:
                self.is_valid = False
                self.records = iter(())
                print(
                    "[WPILOGReader] invalid data log!\n"
                    "WPILOGReader MUST use a WPILOG generated with a WPILOGWriter"
                )
                return
            self.reader = DataLogReader(self._decompressed_data, self.filename)
        else:
            self._decompressed_data = None
            try:
                self.reader = DataLogReader(self.filename)
            except OSError:
                self.is_valid = False
                self.records = iter(())
                self.entry_ids = {}
                self.entry_types = {}
                self.entry_custom_types = {}
                self.entry_units = {}
                self.timestamp = None
                print(
                    "[WPILOGReader] invalid data log!\n"
                    "WPILOGReader MUST use a WPILOG generated with a WPILOGWriter"
                )
                return
        self.is_valid = (
            self.reader.is_valid()
            and self.reader.get_extra_header() == wpilogconstants.extra_header
        )
        self.records = iter(self.reader) if self.is_valid else iter(())
        self.entry_ids = {}
        self.entry_types = {}
        self.entry_custom_types = {}
        self.entry_units = {}
        self.timestamp = None

        if not self.is_valid:
            print(
                "[WPILOGReader] invalid data log!\n"
                "WPILOGReader MUST use a WPILOG generated with a WPILOGWriter"
            )

    def update_table(self, table: LogTable) -> bool:
        """Populates `table` with the next timestamp frame; returns False at EOF."""
        if not self.is_valid:
            return False

        frame_active = False
        if self.timestamp is not None:
            table.set_timestamp(self.timestamp)
            frame_active = True

        while (record := _safe_next(self.records)) is not None:
            if record.is_control():
                if record.is_start():
                    start_data = record.get_start_data()
                    entry_id = start_data.entry
                    type_str = start_data.type
                    self.entry_ids[entry_id] = start_data.name
                    log_type = LogValue.LoggableType.from_wpilog_type(type_str)
                    self.entry_types[entry_id] = log_type
                    if (
                        log_type == LogValue.LoggableType.RAW and type_str != "raw"
                    ) or type_str == "json":
                        self.entry_custom_types[entry_id] = type_str

                    parsed_metadata = _parse_metadata(start_data.metadata)
                    unit_obj = parsed_metadata.get("unit")
                    unit = unit_obj if isinstance(unit_obj, str) else None
                    if unit is not None:
                        self.entry_units[entry_id] = unit

                    if start_data.name == self.timestamp_key:
                        if unit != "nanoseconds":
                            raise RuntimeError(
                                "[WPILOGReader] Replay log uses an incompatible timestamp unit; expected nanoseconds."
                            )
                    else:
                        _apply_metadata(
                            table, start_data.name, parsed_metadata, self.timestamp_key
                        )
                elif record.is_set_metadata():
                    meta_data = record.get_set_metadata_data()
                    parsed_metadata = _parse_metadata(meta_data.metadata)
                    unit_obj = parsed_metadata.get("unit")
                    unit = unit_obj if isinstance(unit_obj, str) else None
                    if unit is not None:
                        self.entry_units[meta_data.entry] = unit
                    else:
                        self.entry_units.pop(meta_data.entry, None)
                    _apply_metadata(
                        table,
                        self.entry_ids.get(meta_data.entry),
                        parsed_metadata,
                        self.timestamp_key,
                    )
            else:
                rec_entry = record.get_entry()
                entry = self.entry_ids.get(rec_entry)
                if entry is None:
                    continue

                if entry == self.timestamp_key:
                    first_timestamp = self.timestamp is None
                    self.timestamp = record.get_integer()
                    if first_timestamp:
                        table.set_timestamp(self.timestamp)
                        frame_active = True
                    else:
                        return True
                elif self.timestamp is not None:
                    entry = entry[1:] if entry.startswith("/") else entry
                    if entry.startswith("ReplayOutputs"):
                        continue
                    custom_type = self.entry_custom_types.get(rec_entry, "")
                    entry_type = self.entry_types.get(rec_entry)
                    unit = self.entry_units.get(rec_entry)
                    val: object
                    match entry_type:
                        case LogValue.LoggableType.RAW:
                            val = record.get_raw()
                        case LogValue.LoggableType.BOOLEAN:
                            val = record.get_boolean()
                        case LogValue.LoggableType.INTEGER:
                            val = record.get_integer()
                        case LogValue.LoggableType.FLOAT:
                            val = record.get_float()
                        case LogValue.LoggableType.DOUBLE:
                            val = record.get_double()
                        case LogValue.LoggableType.STRING:
                            val = record.get_string()
                        case LogValue.LoggableType.BOOLEAN_ARRAY:
                            val = record.get_boolean_array()
                        case LogValue.LoggableType.INTEGER_ARRAY:
                            val = record.get_integer_array()
                        case LogValue.LoggableType.FLOAT_ARRAY:
                            val = record.get_float_array()
                        case LogValue.LoggableType.DOUBLE_ARRAY:
                            val = record.get_double_array()
                        case LogValue.LoggableType.STRING_ARRAY:
                            val = record.get_string_array()
                        case _:
                            continue
                    table.put_value(
                        entry, LogValue.with_type(entry_type, val, custom_type, unit)
                    )

        self.timestamp = None
        return frame_active
