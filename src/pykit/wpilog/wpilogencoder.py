import lzma
import os
import struct
import time
from typing import BinaryIO, Sequence

_XZ_BLOCK_BYTES = 65_536
_XZ_FLUSH_INTERVAL_NS = 2_000_000_000
_MIN_PRESET = 0
_MAX_PRESET = 9


def _bytes_needed_u32(val: int) -> int:
    if val < 0x100:
        return 1
    if val < 0x10000:
        return 2
    if val < 0x1000000:
        return 3
    return 4


def _bytes_needed_ts(val: int) -> int:
    if val < 0:
        return 8
    if val == 0:
        return 1
    return (val.bit_length() + 7) // 8


def _pack_len_prefixed_str(text: str) -> bytes:
    encoded = text.encode("utf-8")
    return struct.pack("<I", len(encoded)) + encoded


class WPILOGEncoder:
    """Writes WPILOG v1 binary records into an XZ-compressed `.wpilogxz` stream."""

    def __init__(self, filename: str, extra_header: str = "", preset: int = 0) -> None:
        self._filename = filename
        self._preset = max(_MIN_PRESET, min(_MAX_PRESET, preset))
        # File remains open across log cycles until stop() closes it.
        self._file: BinaryIO | None = open(  # pylint: disable=consider-using-with
            self._filename, "wb"
        )
        self._compressor = lzma.LZMACompressor(
            format=lzma.FORMAT_XZ, preset=self._preset
        )
        self._buf = bytearray()
        self._next_entry_id = 1
        self._stream_uncompressed = 0
        self._last_xz_flush_ns = time.monotonic_ns()
        self._stopped = False

        extra_bytes = extra_header.encode("utf-8")
        self._buf.extend(b"WPILOG\x00\x01")
        self._buf.extend(struct.pack("<I", len(extra_bytes)))
        self._buf.extend(extra_bytes)
        self._push_to_compressor()

    def _push_to_compressor(self) -> None:
        if not self._buf or self._file is None:
            return
        raw = bytes(self._buf)
        self._buf.clear()
        self._stream_uncompressed += len(raw)
        compressed = self._compressor.compress(raw)
        if compressed:
            self._file.write(compressed)

    def _rotate_xz_stream(self) -> None:
        if self._file is None:
            return
        self._push_to_compressor()
        tail = self._compressor.flush()
        if tail:
            self._file.write(tail)
        self._file.flush()
        self._compressor = lzma.LZMACompressor(
            format=lzma.FORMAT_XZ, preset=self._preset
        )
        self._stream_uncompressed = 0
        self._last_xz_flush_ns = time.monotonic_ns()

    def _write_record(
        self, entry_id: int, timestamp: int, payload: bytes | bytearray
    ) -> None:
        if self._stopped:
            return
        timestamp_us = timestamp // 1000
        length = len(payload)
        id_len = _bytes_needed_u32(entry_id)
        size_len = _bytes_needed_u32(length)
        ts_len = _bytes_needed_ts(timestamp_us)

        bitfield = (id_len - 1) | ((size_len - 1) << 2) | ((ts_len - 1) << 4)
        buf = self._buf
        buf.append(bitfield)
        buf.extend(entry_id.to_bytes(id_len, "little"))
        buf.extend(length.to_bytes(size_len, "little"))
        buf.extend(timestamp_us.to_bytes(ts_len, "little", signed=timestamp_us < 0))
        buf.extend(payload)

        if len(buf) >= 16_384:
            self._push_to_compressor()

    def start(self, name: str, type_str: str, metadata: str, timestamp: int) -> int:
        """Writes a WPILOG start control record and returns the allocated entry ID."""
        entry_id = self._next_entry_id
        self._next_entry_id += 1
        payload = (
            b"\x00"
            + struct.pack("<I", entry_id)
            + _pack_len_prefixed_str(name)
            + _pack_len_prefixed_str(type_str)
            + _pack_len_prefixed_str(metadata)
        )
        self._write_record(0, timestamp, payload)
        return entry_id

    def set_metadata(self, entry_id: int, metadata: str, timestamp: int) -> None:
        """Writes a WPILOG set-metadata control record for `entry_id`."""
        payload = (
            b"\x02" + struct.pack("<I", entry_id) + _pack_len_prefixed_str(metadata)
        )
        self._write_record(0, timestamp, payload)

    def append_raw(self, entry_id: int, value: bytes, timestamp: int) -> None:
        """Appends a raw bytes record."""
        self._write_record(entry_id, timestamp, value)

    def append_boolean(self, entry_id: int, value: bool, timestamp: int) -> None:
        """Appends a boolean record."""
        self._write_record(entry_id, timestamp, b"\x01" if value else b"\x00")

    def append_integer(self, entry_id: int, value: int, timestamp: int) -> None:
        """Appends an int64 record."""
        self._write_record(entry_id, timestamp, struct.pack("<q", value))

    def append_float(self, entry_id: int, value: float, timestamp: int) -> None:
        """Appends a float32 record."""
        self._write_record(entry_id, timestamp, struct.pack("<f", value))

    def append_double(self, entry_id: int, value: float, timestamp: int) -> None:
        """Appends a float64 record."""
        self._write_record(entry_id, timestamp, struct.pack("<d", value))

    def append_string(self, entry_id: int, value: str, timestamp: int) -> None:
        """Appends a UTF-8 string record."""
        self._write_record(entry_id, timestamp, value.encode("utf-8"))

    def append_boolean_array(
        self, entry_id: int, value: Sequence[bool], timestamp: int
    ) -> None:
        """Appends a boolean array record."""
        self._write_record(
            entry_id, timestamp, bytes(1 if item else 0 for item in value)
        )

    def append_integer_array(
        self, entry_id: int, value: Sequence[int], timestamp: int
    ) -> None:
        """Appends an int64 array record."""
        payload = struct.pack(f"<{len(value)}q", *value) if value else b""
        self._write_record(entry_id, timestamp, payload)

    def append_float_array(
        self, entry_id: int, value: Sequence[float], timestamp: int
    ) -> None:
        """Appends a float32 array record."""
        payload = struct.pack(f"<{len(value)}f", *value) if value else b""
        self._write_record(entry_id, timestamp, payload)

    def append_double_array(
        self, entry_id: int, value: Sequence[float], timestamp: int
    ) -> None:
        """Appends a float64 array record."""
        payload = struct.pack(f"<{len(value)}d", *value) if value else b""
        self._write_record(entry_id, timestamp, payload)

    def append_string_array(
        self, entry_id: int, value: Sequence[str], timestamp: int
    ) -> None:
        """Appends a string array record."""
        parts: list[bytes] = [struct.pack("<I", len(value))]
        for item in value:
            parts.append(_pack_len_prefixed_str(item))
        self._write_record(entry_id, timestamp, b"".join(parts))

    def flush(self) -> None:
        """Pushes buffered records to the XZ compressor and periodically closes a stream block."""
        if self._stopped or self._file is None:
            return
        self._push_to_compressor()
        now_ns = time.monotonic_ns()
        if (
            self._stream_uncompressed >= _XZ_BLOCK_BYTES
            or (now_ns - self._last_xz_flush_ns) >= _XZ_FLUSH_INTERVAL_NS
        ):
            self._rotate_xz_stream()

    def rename(self, new_path: str) -> None:
        """Closes the active XZ stream, renames the file to `new_path`, and reopens it."""
        if self._stopped or self._file is None:
            os.rename(self._filename, new_path)
            self._filename = new_path
            return
        self._rotate_xz_stream()
        self._file.close()
        self._file = None
        try:
            os.rename(self._filename, new_path)
        except OSError:
            self._file = open(  # pylint: disable=consider-using-with
                self._filename, "ab"
            )
            raise
        self._filename = new_path
        self._file = open(self._filename, "ab")  # pylint: disable=consider-using-with

    def stop(self) -> None:
        """Flushes all pending records, finishes the XZ stream, and closes the file."""
        if self._stopped:
            return
        self._stopped = True
        if self._file is not None:
            self._push_to_compressor()
            tail = self._compressor.flush()
            if tail:
                self._file.write(tail)
            self._file.flush()
            self._file.close()
            self._file = None
