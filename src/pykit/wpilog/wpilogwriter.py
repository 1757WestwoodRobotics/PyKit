import datetime
from enum import Enum
import json
import os
import random
import re
from tempfile import gettempdir
from typing import Any, Optional

from wpilib import MatchType, RobotBase, RobotController
import wpilog
from wpiutil import Alert

from pykit.logdatareceiver import LogDataReceiver
from pykit.logger import Logger
from pykit.logtable import LogTable
from pykit.logvalue import LogValue, typed_values_equal
from pykit.wpilog import wpilogconstants
from pykit.wpilog.usbdriveutil import USBDriveUtil
from pykit.wpilog.wpilogencoder import WPILOGEncoder

_ASCOPE_FILENAME = "ascope-log-path.txt"
_SENTINEL = object()
_FLUSH_PERIOD_NS = 250_000_000
_TIMESTAMP_UPDATE_DELAY_NS = 5_000_000_000
_MOUNT_CHECK_PERIOD_NS = 250_000_000
_MOUNT_TIMEOUT_NS = 15_000_000_000


def _build_metadata_json(
    field_metadata: Optional[dict[str, Any]], unit: Optional[str]
) -> str:
    if not field_metadata and unit is None:
        return wpilogconstants.entry_metadata
    props: dict[str, Any] = {"source": "PyKit"}
    if field_metadata:
        for prop, value in field_metadata.items():
            if prop != "source":
                props[prop] = value
    if unit is not None and "unit" not in props:
        props["unit"] = unit
    return json.dumps(props, separators=(",", ":"))


def _sanitize_event_name(event_name: str) -> str:
    return re.sub(r"[^a-z0-9_-]+", "_", event_name.lower()).strip("_")


class AdvantageScopeOpenBehavior(Enum):
    """Controls when simulation sends the finished log path to AdvantageScope."""

    AUTO = 1
    ALWAYS = 2
    NEVER = 3


class WPILOGWriter(LogDataReceiver):
    """Writes log frames to `.wpilog` (native C++) or XZ-compressed `.wpilogxz` files."""

    default_path_robot: str = "/U/logs"
    default_path_sim: str = "pyLogs"
    log: Any

    _failed_alert = Alert(
        "PyKit",
        "wpilog-failed",
        "Failed to start WPILOG logging, no data will be saved.",
        Alert.Level.MEDIUM,
    )

    def __init__(
        self, path: Optional[str] = None, filename: Optional[str] = None
    ) -> None:
        self.random_identifier = f"{random.randint(0, 0xFFFF):04X}"
        self._open_behavior = AdvantageScopeOpenBehavior.AUTO
        self._xz_preset: Optional[int] = None
        self._is_started = False

        if (
            path is not None
            and (path.endswith(".wpilog") or path.endswith(".wpilogxz"))
            and filename is None
        ):
            norm_path = USBDriveUtil.normalize_usb_path(path)
            raw_folder = os.path.dirname(norm_path) or "."
            self.filename = os.path.basename(norm_path)
            if self.filename.endswith(".wpilogxz"):
                self._xz_preset = 0
            self.auto_rename = False
        else:
            base_dir = (
                (
                    self.default_path_sim
                    if RobotBase.is_simulation()
                    else self.default_path_robot
                )
                if path is None
                else USBDriveUtil.normalize_usb_path(path)
            )
            if filename is not None:
                subdir = os.path.dirname(filename)
                if subdir and USBDriveUtil.get_usb_drive_prefix(base_dir) is not None:
                    raw_folder = f"{base_dir.rstrip('/')}/{subdir.replace(os.sep, '/').strip('/')}"
                else:
                    raw_folder = os.path.join(base_dir, subdir) if subdir else base_dir
                self.filename = os.path.basename(filename)
                if self.filename.endswith(".wpilogxz"):
                    self._xz_preset = 0
                self.auto_rename = False
            else:
                raw_folder = base_dir
                self.filename = f"pykit_{self.random_identifier}.wpilog"
                self.auto_rename = True

        self._usb_prefix = USBDriveUtil.get_usb_drive_prefix(raw_folder)
        self.folder = (
            raw_folder.rstrip("/") or "/"
            if self._usb_prefix is not None
            else os.path.abspath(raw_folder)
        )
        self.is_open = False
        self._waiting_for_mount = False
        self._mount_wait_start_ns = 0
        self._last_mount_check_ns = 0
        self._file_fault = False
        self._ds_attached_ns: Optional[int] = None
        self._log_date: Optional[datetime.datetime] = None
        self._log_match_text = ""
        self._last_rename_target: Optional[str] = None
        self._last_flush_ns = 0
        self.entry_ids: dict[str, int] = {}
        self.entry_types: dict[str, LogValue.LoggableType] = {}
        self.entry_metadata: dict[str, str] = {}
        self.last_values: dict[str, Any] = {}
        self._last_log_values: dict[str, LogValue] = {}
        self._append_dispatch: tuple[Any, ...] = ()

    def with_advantage_scope_open_behavior(
        self, behavior: AdvantageScopeOpenBehavior
    ) -> "WPILOGWriter":
        """Configures AdvantageScope auto-open behavior on simulation exit."""
        self._open_behavior = behavior
        return self

    def with_xz_compression_preset(self, preset: int = 0) -> "WPILOGWriter":
        """Enables `.wpilogxz` XZ compression with preset 0..9 before `start()`."""
        if preset < 0 or preset > 9:
            clamped = max(0, min(9, preset))
            print(
                f"[WPILOGWriter] XZ compression preset must be between 0 and 9. Clamping to {clamped}."
            )
            preset = clamped
        if not self._is_started:
            self._xz_preset = preset
            if self.filename.endswith(".wpilog"):
                self.filename = self.filename[:-7] + ".wpilogxz"
        return self

    def with_no_compression(self) -> "WPILOGWriter":
        """Disables XZ compression (writes uncompressed `.wpilog`) before `start()`."""
        if not self._is_started:
            self._xz_preset = None
            if self.filename.endswith(".wpilogxz"):
                self.filename = self.filename[:-9] + ".wpilog"
        return self

    @staticmethod
    def add_path_suffix(path: str, suffix: str) -> str:
        """Inserts `suffix` before `.wpilog` or `.wpilogxz` in `path`."""
        for ext in (".wpilogxz", ".wpilog"):
            if path.endswith(ext):
                return path[: -len(ext)] + suffix + ext
        return path + suffix

    def _get_extension(self) -> str:
        return ".wpilogxz" if self._xz_preset is not None else ".wpilog"

    def get_file_fault(self) -> bool:
        """Returns True if opening/mounting the output log failed."""
        return self._file_fault

    def _open_log_file(self) -> None:
        if not os.path.exists(self.folder):
            try:
                os.makedirs(self.folder, exist_ok=True)
            except OSError as e:
                print(f"[WPILOGWriter] Failed to create log folder! ({e})")
                self._waiting_for_mount = False
                self._file_fault = True
                self._failed_alert.set(True)
                return

        full_path = os.path.join(self.folder, self.filename)
        mode_desc = (
            f" (XZ preset {self._xz_preset})" if self._xz_preset is not None else ""
        )
        print(f"[WPILOGWriter] Creating WPILOG file at {full_path}{mode_desc}")
        if os.path.exists(full_path):
            os.remove(full_path)

        try:
            if self._xz_preset is not None:
                self.log = WPILOGEncoder(
                    full_path, wpilogconstants.extra_header, preset=self._xz_preset
                )
            else:
                self.log = wpilog.DataLogWriter(full_path, wpilogconstants.extra_header)
        except (OSError, RuntimeError) as e:
            print(f"[WPILOGWriter] Failed to open WPILOG file! ({e})")
            self._waiting_for_mount = False
            self._file_fault = True
            self._failed_alert.set(True)
            return

        self.is_open = True
        self._waiting_for_mount = False
        self._file_fault = False
        self._failed_alert.set(False)
        self.timestamp_id = self.log.start(
            self.timestamp_key,
            LogValue.LoggableType.INTEGER.get_wpilog_type(),
            _build_metadata_json(
                {
                    "detail": (
                        "Monotonic timestamp at the start of each robot loop cycle "
                        "(synchronized across robot code and replay)."
                    )
                },
                "nanoseconds",
            ),
            0,
        )
        self._append_dispatch = (
            None,
            self.log.append_raw,
            self.log.append_boolean,
            self.log.append_integer,
            self.log.append_float,
            self.log.append_double,
            self.log.append_string,
            self.log.append_boolean_array,
            self.log.append_integer_array,
            self.log.append_float_array,
            self.log.append_double_array,
            self.log.append_string_array,
        )

    def start(self) -> None:
        """Prepares internal state and opens the `.wpilog`/`.wpilogxz` file or waits for USB mount."""
        self._is_started = True
        self.entry_ids = {}
        self.entry_types = {}
        self.entry_metadata = {}
        self.last_values = {}
        self._last_log_values = {}
        self._log_date = None
        self._log_match_text = ""
        self._last_rename_target = None
        self._ds_attached_ns = None
        self._last_flush_ns = 0
        self._file_fault = False

        if self._usb_prefix is not None and not USBDriveUtil.is_usb_mounted(
            self._usb_prefix
        ):
            self._waiting_for_mount = True
            self._mount_wait_start_ns = RobotController.get_monotonic_time()
            self._last_mount_check_ns = 0
            print(
                f'[WPILOGWriter] Waiting for USB drive to mount before opening "{self.folder}"...'
            )
        else:
            self._open_log_file()

    def end(self) -> None:
        """Flushes buffered records, closes the `.wpilog` file, and notifies AdvantageScope."""
        was_open = self.is_open
        self._waiting_for_mount = False
        self.close()

        if (
            not was_open
            or self._file_fault
            or not RobotBase.is_simulation()
            or self._open_behavior == AdvantageScopeOpenBehavior.NEVER
        ):
            return

        if (
            self._open_behavior == AdvantageScopeOpenBehavior.AUTO
            and not Logger.is_replay()
        ):
            return

        tmp_dir = gettempdir()
        if not os.path.exists(tmp_dir):
            return
        full_path = os.path.join(tmp_dir, _ASCOPE_FILENAME)
        full_log_path = os.path.abspath(os.path.join(self.folder, self.filename))
        with open(full_path, "w", encoding="utf-8") as f:
            f.write(full_log_path)

    def _update_auto_rename(self, table: LogTable) -> None:
        if self._log_date is None:
            epoch_valid = table.get("SystemStats/EpochTimeValid", False) or table.get(
                "SystemStats/SystemTimeValid", False
            )
            if (table.get("DriverStation/DSAttached", False) and epoch_valid) or (
                RobotBase.is_simulation()
            ):
                now_ns = RobotController.get_monotonic_time()
                if self._ds_attached_ns is None:
                    self._ds_attached_ns = now_ns
                elif (now_ns - self._ds_attached_ns) > _TIMESTAMP_UPDATE_DELAY_NS or (
                    RobotBase.is_simulation()
                ):
                    self._log_date = datetime.datetime.now()
            else:
                self._ds_attached_ns = None

        match table.get("DriverStation/MatchType", 0):
            case 1:
                match_type = MatchType.PRACTICE
            case 2:
                match_type = MatchType.QUALIFICATION
            case 3:
                match_type = MatchType.ELIMINATION
            case _:
                match_type = MatchType.NONE

        fms_attached = table.get("DriverStation/FMSAttached", False)
        if (
            fms_attached or self._log_match_text == ""
        ) and match_type != MatchType.NONE:
            prefix_map = {
                MatchType.PRACTICE: "p",
                MatchType.QUALIFICATION: "q",
                MatchType.ELIMINATION: "e",
            }
            self._log_match_text = prefix_map.get(match_type, "u") + str(
                table.get("DriverStation/MatchNumber", 0)
            )

        filename = "pykit_"
        if self._log_date is not None:
            filename += self._log_date.strftime("%Y%m%d_%H%M%S")
        else:
            filename += self.random_identifier
        event_name = _sanitize_event_name(
            table.get_string("DriverStation/EventName", "")
        )
        if event_name:
            filename += f"_{event_name}"
        if self._log_match_text:
            filename += f"_{self._log_match_text}"
        base_stem = filename
        ext = self._get_extension()
        filename += ext

        if (
            self.filename != filename
            and filename != self._last_rename_target
            and self.is_open
        ):
            old_path = os.path.join(self.folder, self.filename)
            candidate = filename
            new_path = os.path.join(self.folder, candidate)
            suffix = 1
            while os.path.exists(new_path):
                candidate = f"{base_stem}_{suffix}{ext}"
                new_path = os.path.join(self.folder, candidate)
                if candidate == self.filename:
                    break
                suffix += 1
            if candidate != self.filename:
                try:
                    if isinstance(self.log, WPILOGEncoder):
                        self.log.rename(new_path)
                    else:
                        os.rename(old_path, new_path)
                    self.filename = candidate
                except OSError:
                    pass
            self._last_rename_target = filename

    def put_table(self, table: LogTable) -> None:
        """Serializes changed entries from `table` into the `.wpilog` file."""
        if self._waiting_for_mount:
            now_ns = RobotController.get_monotonic_time()
            if (now_ns - self._last_mount_check_ns) > _MOUNT_CHECK_PERIOD_NS:
                self._last_mount_check_ns = now_ns
                if self._usb_prefix is not None and USBDriveUtil.is_usb_mounted(
                    self._usb_prefix
                ):
                    self._open_log_file()
                elif (now_ns - self._mount_wait_start_ns) > _MOUNT_TIMEOUT_NS:
                    self._waiting_for_mount = False
                    self._file_fault = True
                    self._failed_alert.set(True)
                    print(
                        f'[WPILOGWriter] Timed out waiting for USB drive at "{self.folder}", no data will be saved.'
                    )
                    return

        if not self.is_open:
            return

        if self.auto_rename:
            self._update_auto_rename(table)

        timestamp = table.get_timestamp()
        entry_ids = self.entry_ids
        entry_types = self.entry_types
        entry_metadata = self.entry_metadata
        last_values = self.last_values
        last_log_values = self._last_log_values
        dispatch = self._append_dispatch
        all_metadata = table.get_all_metadata(False)

        try:
            self.log.append_integer(self.timestamp_id, timestamp, timestamp)

            for key, new_value in table.data.items():
                field_metadata = all_metadata.get(key)
                if new_value is last_log_values.get(key) and field_metadata is None:
                    continue
                val = new_value.value
                field_type = new_value.log_type
                metadata = _build_metadata_json(field_metadata, new_value.unit)

                if key not in entry_ids:
                    entry_id = self.log.start(
                        key,
                        new_value.get_wpilog_type(),
                        metadata,
                        timestamp,
                    )
                    entry_ids[key] = entry_id
                    entry_types[key] = field_type
                    entry_metadata[key] = metadata

                    last_values[key] = val
                    last_log_values[key] = new_value
                    dispatch[field_type.value](entry_id, val, timestamp)
                else:
                    if field_type != entry_types[key]:
                        print(
                            f"[WPILOGWriter] Type of {key} changed from "
                            f"{entry_types[key]} to {field_type}, skipping log"
                        )
                        continue

                    entry_id = entry_ids[key]
                    if metadata != entry_metadata.get(key):
                        self.log.set_metadata(entry_id, metadata, timestamp)
                        entry_metadata[key] = metadata

                    old_val = last_values.get(key, _SENTINEL)
                    if old_val is _SENTINEL or not typed_values_equal(val, old_val):
                        last_values[key] = val
                        last_log_values[key] = new_value
                        dispatch[field_type.value](entry_id, val, timestamp)
                    else:
                        last_log_values[key] = new_value

            if (timestamp - self._last_flush_ns) > _FLUSH_PERIOD_NS:
                self._last_flush_ns = timestamp
                self.log.flush()
        except (OSError, RuntimeError) as e:
            print(f"[WPILOGWriter] Failed while writing WPILOG file! ({e})")
            self.is_open = False
            self._waiting_for_mount = False
            self._file_fault = True
            self._failed_alert.set(True)

    def close(self) -> None:
        """Flushes and closes the underlying log writer."""
        self._is_started = False
        if self.is_open:
            try:
                self.log.flush()
                self.log.stop()
            except (OSError, RuntimeError) as e:
                print(f"[WPILOGWriter] Failed while closing WPILOG file! ({e})")
                self._file_fault = True
                self._failed_alert.set(True)
            finally:
                self.is_open = False
