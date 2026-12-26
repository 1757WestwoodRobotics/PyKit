"""Deterministic TunableBackend integration for PyKit logging and replay."""

from __future__ import annotations

import functools
import json
import sys
from typing import Any, Callable, Optional
import weakref

import ntcore
import tunables
import wpilib
from wpiutil import wpistruct

from pykit.logtable import LogTable
from pykit.logvalue import LogValue

_TRACKED_BY_PATH: dict[
    str, tuple[weakref.ref[Any] | None, Any | None, Callable[[Any], None] | None]
] = {}
_STRUCT_CLASSES_BY_NAME: dict[str, type[Any]] = {}
_HOOK_STATE = {"installed": False}


def normalize_nt_prefix(prefix: str | None) -> str:
    """Normalizes a NetworkTables prefix (e.g. `'Tunables/'` -> `'/Tunables'`, `'/'` -> `''`)."""
    if not prefix:
        return ""
    parts = [part for part in prefix.split("/") if part]
    return "/" + "/".join(parts) if parts else ""


def _normalize_tunable_path(path: str) -> str:
    norm = str(tunables.TunableRegistry.normalize_name(path))
    return norm if norm.startswith("/") else "/" + norm


def _to_log_key(normalized_path: str) -> str:
    return normalized_path[1:] if normalized_path.startswith("/") else normalized_path


def _store_tracked_tunable(
    path: str, obj: Any, on_tune: Callable[[Any], None] | None = None
) -> None:
    if obj is None:
        return
    norm = _normalize_tunable_path(path)
    cb = on_tune if callable(on_tune) else None
    try:
        ref: weakref.ref[Any] = weakref.ref(obj)
        _TRACKED_BY_PATH[norm] = (ref, None, cb)
    except TypeError:
        # Keep non-weakrefable ComplexTunable instances directly until removed/reset.
        _TRACKED_BY_PATH[norm] = (None, obj, cb)


def _remove_tracked_prefix(path: str) -> None:
    norm = _normalize_tunable_path(path)
    prefix = norm + "/"
    stale = [k for k in _TRACKED_BY_PATH if k == norm or k.startswith(prefix)]
    for key in stale:
        del _TRACKED_BY_PATH[key]


def _get_tracked_entry_for_path(
    normalized_path: str,
) -> tuple[Any, Callable[[Any], None] | None] | None:
    cur = normalized_path
    while cur:
        entry = _TRACKED_BY_PATH.get(cur)
        if entry is not None:
            ref, strong, on_tune = entry
            obj = ref() if ref is not None else strong
            if obj is not None:
                return obj, on_tune
            _TRACKED_BY_PATH.pop(cur, None)
        idx = cur.rfind("/")
        if idx <= 0:
            break
        cur = cur[:idx]
    return None


def _get_tracked_tunable_for_path(normalized_path: str) -> Any | None:
    entry = _get_tracked_entry_for_path(normalized_path)
    return entry[0] if entry is not None else None


def _clear_tracked_tunables() -> None:
    _TRACKED_BY_PATH.clear()


def _wrap_tunable_adder(fn: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(fn)
    def _wrapped(name: str, *args: Any, **kwargs: Any) -> Any:
        result = fn(name, *args, **kwargs)
        _store_tracked_tunable(name, result, kwargs.get("on_tune"))
        return result

    return _wrapped


def _wrap_table_adder(fn: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(fn)
    def _wrapped(self: Any, name: str, *args: Any, **kwargs: Any) -> Any:
        result = fn(self, name, *args, **kwargs)
        base = self.get_path()
        full_name = f"{base}/{name}" if base else name
        _store_tracked_tunable(full_name, result, kwargs.get("on_tune"))
        return result

    return _wrapped


def _wrap_tunable_publish(fn: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(fn)
    def _wrapped(name: str, value: Any, *args: Any, **kwargs: Any) -> Any:
        ok = fn(name, value, *args, **kwargs)
        if ok:
            _store_tracked_tunable(name, value)
        return ok

    return _wrapped


def _wrap_table_publish(fn: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(fn)
    def _wrapped(self: Any, name: str, value: Any, *args: Any, **kwargs: Any) -> Any:
        ok = fn(self, name, value, *args, **kwargs)
        if ok:
            base = self.get_path()
            full_name = f"{base}/{name}" if base else name
            _store_tracked_tunable(full_name, value)
        return ok

    return _wrapped


def _wrap_tunable_remove(fn: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(fn)
    def _wrapped(name: str, *args: Any, **kwargs: Any) -> Any:
        _remove_tracked_prefix(name)
        return fn(name, *args, **kwargs)

    return _wrapped


def _wrap_table_remove(fn: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(fn)
    def _wrapped(self: Any, name: str, *args: Any, **kwargs: Any) -> Any:
        base = self.get_path()
        full_name = f"{base}/{name}" if base else name
        _remove_tracked_prefix(full_name)
        return fn(self, name, *args, **kwargs)

    return _wrapped


def _wrap_registry_remove(fn: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(fn)
    def _wrapped(value: Any, *args: Any, **kwargs: Any) -> Any:
        if isinstance(value, str):
            _remove_tracked_prefix(value)
        return fn(value, *args, **kwargs)

    return _wrapped


def _wrap_registry_reset(fn: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(fn)
    def _wrapped(*args: Any, **kwargs: Any) -> Any:
        _clear_tracked_tunables()
        return fn(*args, **kwargs)

    return _wrapped


def install_tunables_hooks() -> None:
    """Installs lightweight weakref tracking hooks on `tunables` helpers (idempotent)."""
    if _HOOK_STATE["installed"]:
        return
    _HOOK_STATE["installed"] = True

    for attr in (
        "add",
        "add_boolean",
        "add_int",
        "add_long",
        "add_float",
        "add_double",
    ):
        orig = getattr(tunables, attr, None)
        if orig is not None:
            setattr(tunables, attr, _wrap_tunable_adder(orig))

    if hasattr(tunables, "publish"):
        tunables.publish = _wrap_tunable_publish(tunables.publish)
    if hasattr(tunables, "remove"):
        tunables.remove = _wrap_tunable_remove(tunables.remove)

    table_cls = getattr(tunables, "TunableTable", None)
    if table_cls is not None:
        for attr in (
            "add",
            "add_boolean",
            "add_int",
            "add_long",
            "add_float",
            "add_double",
        ):
            orig = getattr(table_cls, attr, None)
            if orig is not None:
                setattr(table_cls, attr, _wrap_table_adder(orig))
        if hasattr(table_cls, "publish"):
            table_cls.publish = _wrap_table_publish(table_cls.publish)
        if hasattr(table_cls, "remove"):
            table_cls.remove = _wrap_table_remove(table_cls.remove)

    try:
        tunables.TunableRegistry.remove = staticmethod(  # type: ignore[method-assign]
            _wrap_registry_remove(tunables.TunableRegistry.remove)
        )
        tunables.TunableRegistry.reset = staticmethod(  # type: ignore[method-assign]
            _wrap_registry_reset(tunables.TunableRegistry.reset)
        )
    except (AttributeError, TypeError):
        pass


def _resolve_struct_class(type_name: str) -> Optional[type[Any]]:
    cached = _STRUCT_CLASSES_BY_NAME.get(type_name)
    if cached is not None:
        return cached
    for mod in list(sys.modules.values()):
        if mod is None or not hasattr(mod, "__dict__"):
            continue
        for obj in list(mod.__dict__.values()):
            if isinstance(obj, type) and hasattr(obj, "WPIStruct"):
                try:
                    name = wpistruct.get_type_name(obj)
                    _STRUCT_CLASSES_BY_NAME[name] = obj
                except (TypeError, ValueError, RuntimeError):
                    pass
    return _STRUCT_CLASSES_BY_NAME.get(type_name)


def _decode_props(props_val: Any) -> dict[str, Any]:
    if not props_val:
        return {}
    if isinstance(props_val, dict):
        return props_val
    if isinstance(props_val, str):
        try:
            loaded = json.loads(props_val)
            return loaded if isinstance(loaded, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


def _apply_setter(setter: Callable[[str, Any], None], path: str, value: Any) -> bool:
    setter(path, value)
    return True


class LoggedTunableBackend:
    """Bridges WPILib's `tunables` registry to PyKit logging and deterministic replay."""

    LOG_TABLE_NAME = "TunableInputs"
    TUNED_PATHS_KEY = ".tunedPaths"
    TUNE_SEQ_KEY = ".tuneSeq"

    def __init__(
        self, inst: ntcore.NetworkTableInstance, nt_prefix: str = "/Tunables"
    ) -> None:
        install_tunables_hooks()
        self._inst = inst
        self._nt_prefix = normalize_nt_prefix(nt_prefix)
        self._mock: tunables.MockTunableBackend = tunables.MockTunableBackend()
        self._nt_backend: Optional[wpilib.NetworkTablesTunableBackend] = None
        self._poller: Optional[ntcore.NetworkTableListenerPoller] = None
        self._poller_listener: int = 0
        self._started = False
        self._replay = False
        self._closed = False
        self._tune_seq = 0
        self._last_replayed_seq = 0
        self._preexisting_topics: set[str] = set()
        self._topic_meta: dict[str, tuple[str, dict[str, Any]]] = {}
        self._pending_initial_publish: set[str] = set()
        self._queued_live_events: list[ntcore.Event] = []
        self._copied_schemas: set[str] = set()

    @property
    def backend(self) -> tunables.TunableBackend:
        """Returns the active C++ `TunableBackend` registered with `TunableRegistry`."""
        if self._nt_backend is not None:
            return self._nt_backend
        return self._mock

    def register(self) -> None:
        """Registers the backend at the root prefix `''` in `TunableRegistry`."""
        tunables.TunableRegistry.register_backend("", self.backend)

    def set_nt_prefix(self, nt_prefix: str | None) -> None:
        """Updates the NetworkTables topic prefix before `start()` is called."""
        if not self._started and not self._closed:
            self._nt_prefix = normalize_nt_prefix(nt_prefix)

    def start(self, replay_mode: bool) -> None:
        """Starts live NetworkTables bridging or pure-log replay mode."""
        if self._closed or self._started:
            return
        self._started = True
        self._replay = replay_mode
        if replay_mode:
            return

        listen_prefix = self._nt_prefix + "/" if self._nt_prefix else "/"
        for topic in self._inst.get_topics(listen_prefix):
            name = topic.get_name()
            if self._is_valid_nt_topic(name):
                self._preexisting_topics.add(name)
                self._topic_meta[name] = (
                    topic.get_type_string(),
                    _decode_props(topic.get_properties()),
                )

        self._poller = ntcore.NetworkTableListenerPoller(self._inst)
        self._poller_listener = self._poller.add_listener(
            [listen_prefix],
            ntcore.EventFlags.TOPIC
            | ntcore.EventFlags.VALUE_ALL
            | ntcore.EventFlags.IMMEDIATE,
        )

        self._nt_backend = wpilib.NetworkTablesTunableBackend(
            self._inst, self._nt_prefix
        )
        tunables.TunableRegistry.register_backend("", self._nt_backend)
        self._inst.flush_local()

    def close(self) -> None:
        """Stops NT polling/publishing and retires the active backend."""
        if self._closed:
            return
        self._closed = True
        if self._poller is not None:
            if self._poller_listener:
                self._poller.remove_listener(self._poller_listener)
                self._poller_listener = 0
            self._poller.close()
            self._poller = None
        if self._nt_backend is not None:
            self._nt_backend.retire()
            self._nt_backend = None
        self._mock.retire()
        self._queued_live_events.clear()
        _clear_tracked_tunables()

    def _is_valid_nt_topic(self, nt_name: str) -> bool:
        if self._nt_prefix:
            return nt_name.startswith(self._nt_prefix + "/")
        if not nt_name.startswith("/"):
            return False
        for reserved in ("/AdvantageKit/", "/PyKit/", "/.schema/"):
            if nt_name.startswith(reserved):
                return False
        return True

    def _nt_topic_to_tunable_path(
        self, nt_name: str, props: dict[str, Any]
    ) -> tuple[str, bool] | None:
        """Maps an NT topic name to `(normalized_tunable_path, is_robust_tune)` or None."""
        result: tuple[str, bool] | None = None
        if self._is_valid_nt_topic(nt_name):
            rel = nt_name[len(self._nt_prefix) :] if self._nt_prefix else nt_name
            if not rel or rel == "/.type" or rel.endswith("/.type"):
                pass
            elif rel.endswith("/tune"):
                base = rel[:-5]
                if base:
                    val_props = _decode_props(
                        self._inst.get_topic(nt_name[:-5] + "/value").get_properties()
                    )
                    if val_props.get("mutable") is not False:
                        result = (base, True)
            elif rel.endswith("/value"):
                tune_topic = self._inst.get_topic(nt_name[:-6] + "/tune")
                val_props = _decode_props(
                    self._inst.get_topic(nt_name).get_properties()
                )
                if (
                    props.get("robust") is not True
                    and val_props.get("robust") is not True
                    and not tune_topic.exists()
                    and props.get("mutable") is not False
                ):
                    result = (rel, False)
            elif props.get("mutable") is not False:
                result = (rel, False)
        return result

    def post_user_flush(self) -> None:
        """Drains local NT echoes emitted after user code while preserving remote events."""
        if self._closed or not self._started or self._replay or self._poller is None:
            return
        self._inst.flush_local()
        for event in self._poller.read_queue():
            self._buffer_event(event, keep_local_values=False)

    def _buffer_event(self, event: ntcore.Event, *, keep_local_values: bool) -> None:
        data = event.data
        if isinstance(data, ntcore.TopicInfo):
            name = data.name
            if not self._is_valid_nt_topic(name):
                return
            props = _decode_props(data.properties)
            self._topic_meta[name] = (data.type_str, props)
            if (event.flags & ntcore.EventFlags.PUBLISH) and (
                name not in self._preexisting_topics
            ):
                self._pending_initial_publish.add(name)
            return

        if isinstance(data, ntcore.ValueEventData):
            name = data.topic.get_name()
            if not self._is_valid_nt_topic(name):
                return
            is_remote = bool(event.flags & ntcore.EventFlags.VALUE_REMOTE)
            if not is_remote and not keep_local_values and not name.endswith("/tune"):
                self._pending_initial_publish.discard(name)
                return
            self._queued_live_events.append(event)

    def update_inputs(self, table: LogTable) -> None:
        """Captures live remote tune writes into `table`, or replays them from `table`."""
        with tunables.TunableRegistry.with_update_mutex():
            if self._closed or not self._started:
                return
            if self._replay:
                self._replay_inputs(table)
            else:
                self._capture_live_inputs(table)

    def _capture_live_inputs(self, table: LogTable) -> None:
        if self._poller is None:
            return
        self._inst.flush_local()
        for event in self._poller.read_queue():
            self._buffer_event(event, keep_local_values=True)

        events = self._queued_live_events
        self._queued_live_events = []

        # Coalesce last-write-wins per normalized tunable path.
        candidates: dict[str, tuple[Any, str, bool, bool]] = {}
        pre_revs: dict[str, tuple[Any, int]] = {}

        for event in events:
            data = event.data
            if not isinstance(data, ntcore.ValueEventData):
                continue
            nt_name = data.topic.get_name()
            type_str, props = self._topic_meta.get(nt_name, ("", {}))
            if not type_str:
                type_str = data.topic.get_type_string()
                props = _decode_props(data.topic.get_properties())
                self._topic_meta[nt_name] = (type_str, props)

            mapped = self._nt_topic_to_tunable_path(nt_name, props)
            if mapped is None:
                continue
            norm_path, is_robust_tune = mapped
            is_remote = bool(event.flags & ntcore.EventFlags.VALUE_REMOTE)

            is_initial = (
                not is_remote
                and not is_robust_tune
                and nt_name in self._pending_initial_publish
            )
            if is_initial:
                self._pending_initial_publish.discard(nt_name)

            if is_robust_tune and (event.flags & ntcore.EventFlags.IMMEDIATE):
                nt_type = data.topic.get_type_string()
                val_topic = self._inst.get_topic(nt_name[:-5] + "/value")
                expected_type = val_topic.get_type_string()
                if expected_type and nt_type != expected_type:
                    continue

            candidates[norm_path] = (
                data.value,
                type_str,
                is_remote or is_robust_tune,
                is_initial,
            )
            if not (is_remote or is_robust_tune):
                obj = _get_tracked_tunable_for_path(norm_path)
                if obj is not None and norm_path not in pre_revs:
                    pre_revs[norm_path] = (
                        obj,
                        tunables.TunableRegistry.get_tune_revision(obj),
                    )

        # Run C++ backend update so NT tunes apply cleanly before user code runs.
        tunables.TunableRegistry.update()

        # Drain any local echo / dirty publishes generated by TunableRegistry.update().
        self._inst.flush_local()
        for post_evt in self._poller.read_queue():
            self._buffer_event(post_evt, keep_local_values=False)

        tuned_paths: list[str] = []
        for norm_path in sorted(candidates):
            nt_val, type_str, always_accept, was_initial = candidates[norm_path]
            if not always_accept:
                rev_info = pre_revs.get(norm_path)
                if rev_info is not None:
                    obj, prev_rev = rev_info
                    if tunables.TunableRegistry.get_tune_revision(obj) <= prev_rev:
                        continue
                elif was_initial:
                    continue

            if self._log_nt_value(table, _to_log_key(norm_path), nt_val, type_str):
                tuned_paths.append(norm_path)

        if tuned_paths:
            if table.get_metadata(self.TUNED_PATHS_KEY) is None:
                table.set_metadata(
                    self.TUNED_PATHS_KEY,
                    "detail",
                    "Paths of WPILib Tunables that were modified remotely "
                    "during this loop cycle (used for deterministic replay).",
                )
                table.set_metadata(
                    self.TUNE_SEQ_KEY,
                    "detail",
                    "Monotonically increasing sequence number incremented "
                    "whenever one or more tunables are modified remotely.",
                )
            self._tune_seq += 1
            table.put(self.TUNED_PATHS_KEY, tuned_paths)
            table.put(self.TUNE_SEQ_KEY, self._tune_seq)
        elif self._tune_seq > 0:
            table.put(self.TUNED_PATHS_KEY, [])

    def _copy_nt_schemas(self, table: LogTable) -> None:
        for topic in self._inst.get_topics("/.schema/"):
            name = topic.get_name()
            if name in self._copied_schemas or name in table.data:
                continue
            raw_val = topic.generic_subscribe().get()
            if raw_val.is_valid():
                table.data[name] = LogValue.with_type(
                    LogValue.LoggableType.RAW, bytes(raw_val.get_raw()), "structschema"
                )
                self._copied_schemas.add(name)

    def _log_nt_value(
        self,
        table: LogTable,
        log_key: str,
        nt_val: ntcore.Value,
        type_str: str,
    ) -> bool:
        val_type = nt_val.type()
        log_val: Optional[LogValue] = None
        if val_type == ntcore.NetworkTableType.FLOAT:
            log_val = LogValue.with_type(
                LogValue.LoggableType.FLOAT, float(nt_val.get_float())
            )
        elif val_type == ntcore.NetworkTableType.FLOAT_ARRAY:
            log_val = LogValue.with_type(
                LogValue.LoggableType.FLOAT_ARRAY,
                [float(x) for x in nt_val.get_float_array()],
            )
        elif val_type == ntcore.NetworkTableType.RAW:
            raw_bytes = bytes(nt_val.get_raw())
            custom = "" if type_str in ("", "raw") else type_str
            if custom.startswith("struct:"):
                self._copy_nt_schemas(table)
            log_val = LogValue.with_type(LogValue.LoggableType.RAW, raw_bytes, custom)
        else:
            extractors: dict[ntcore.NetworkTableType, Callable[[], Any]] = {
                ntcore.NetworkTableType.BOOLEAN: lambda: bool(nt_val.get_boolean()),
                ntcore.NetworkTableType.INTEGER: lambda: int(nt_val.get_integer()),
                ntcore.NetworkTableType.DOUBLE: lambda: float(nt_val.get_double()),
                ntcore.NetworkTableType.STRING: lambda: str(nt_val.get_string()),
                ntcore.NetworkTableType.BOOLEAN_ARRAY: lambda: [
                    bool(x) for x in nt_val.get_boolean_array()
                ],
                ntcore.NetworkTableType.INTEGER_ARRAY: lambda: [
                    int(x) for x in nt_val.get_integer_array()
                ],
                ntcore.NetworkTableType.DOUBLE_ARRAY: lambda: [
                    float(x) for x in nt_val.get_double_array()
                ],
                ntcore.NetworkTableType.STRING_ARRAY: lambda: [
                    str(x) for x in nt_val.get_string_array()
                ],
            }
            extractor = extractors.get(val_type)
            if extractor is not None:
                log_val = LogValue(extractor())

        if log_val is None:
            return False
        table.put_value(log_key, log_val)
        return True

    def _replay_inputs(self, table: LogTable) -> None:
        seq = table.get_integer(self.TUNE_SEQ_KEY, 0)
        if seq == self._last_replayed_seq:
            return
        self._last_replayed_seq = seq
        tuned_paths = table.get_string_array(self.TUNED_PATHS_KEY, [])
        applied_any = False
        for path in tuned_paths:
            norm_path = _normalize_tunable_path(path)
            log_value = table.data.get(table.prefix + _to_log_key(norm_path))
            if log_value is None:
                continue
            if self._mock.get_uid(norm_path) is None:
                continue
            if self._apply_replay_value(norm_path, log_value):
                applied_any = True
        if applied_any:
            tunables.TunableRegistry.update()

    def _apply_replay_value(self, norm_path: str, log_value: LogValue) -> bool:
        val = log_value.value
        handlers: dict[LogValue.LoggableType, Callable[[], bool]] = {
            LogValue.LoggableType.BOOLEAN: lambda: _apply_setter(
                self._mock.set_bool, norm_path, bool(val)
            ),
            LogValue.LoggableType.INTEGER: lambda: self._set_mock_int(
                norm_path, int(val)
            ),
            LogValue.LoggableType.FLOAT: lambda: self._set_mock_float(
                norm_path, float(val), prefer_double=False
            ),
            LogValue.LoggableType.DOUBLE: lambda: self._set_mock_float(
                norm_path, float(val), prefer_double=True
            ),
            LogValue.LoggableType.STRING: lambda: _apply_setter(
                self._mock.set_string, norm_path, str(val)
            ),
            LogValue.LoggableType.RAW: lambda: self._apply_replay_raw(
                norm_path, bytes(val), log_value.custom_type
            ),
            LogValue.LoggableType.BOOLEAN_ARRAY: lambda: _apply_setter(
                self._mock.set_bool_vector, norm_path, [bool(x) for x in val]
            ),
            LogValue.LoggableType.INTEGER_ARRAY: lambda: self._set_mock_int_vector(
                norm_path, [int(x) for x in val]
            ),
            LogValue.LoggableType.FLOAT_ARRAY: lambda: self._set_mock_float_vector(
                norm_path, [float(x) for x in val], prefer_double=False
            ),
            LogValue.LoggableType.DOUBLE_ARRAY: lambda: self._set_mock_float_vector(
                norm_path, [float(x) for x in val], prefer_double=True
            ),
            LogValue.LoggableType.STRING_ARRAY: lambda: _apply_setter(
                self._mock.set_string_vector, norm_path, [str(x) for x in val]
            ),
        }
        handler = handlers.get(log_value.log_type)
        if handler is None:
            return False
        try:
            return handler()
        except (TypeError, ValueError, RuntimeError) as exc:
            tunables.TunableRegistry.report_warning(
                f"PyKit tunable '{norm_path}': failed to replay tune: {exc}"
            )
            return False

    def _set_mock_int(self, path: str, val: int) -> bool:
        try:
            self._mock.set_int64(path, val)
            return True
        except ValueError:
            self._mock.set_int32(path, val)
            return True

    def _set_mock_float(self, path: str, val: float, *, prefer_double: bool) -> bool:
        first = self._mock.set_double if prefer_double else self._mock.set_float
        second = self._mock.set_float if prefer_double else self._mock.set_double
        try:
            first(path, val)
            return True
        except ValueError:
            second(path, val)
            return True

    def _set_mock_int_vector(self, path: str, val: list[int]) -> bool:
        try:
            self._mock.set_int64_vector(path, val)
            return True
        except ValueError:
            self._mock.set_int32_vector(path, val)
            return True

    def _set_mock_float_vector(
        self, path: str, val: list[float], *, prefer_double: bool
    ) -> bool:
        first = (
            self._mock.set_double_vector
            if prefer_double
            else self._mock.set_float_vector
        )
        second = (
            self._mock.set_float_vector
            if prefer_double
            else self._mock.set_double_vector
        )
        try:
            first(path, val)
            return True
        except ValueError:
            second(path, val)
            return True

    def _apply_replay_raw(
        self, norm_path: str, raw_bytes: bytes, custom_type: str
    ) -> bool:
        if not custom_type.startswith("struct:"):
            self._mock.set_raw(norm_path, raw_bytes)
            return True

        type_name = custom_type[7:]
        is_array = type_name.endswith("[]")
        elem_name = type_name[:-2] if is_array else type_name
        struct_cls = _resolve_struct_class(elem_name)
        if struct_cls is None:
            tunables.TunableRegistry.report_warning(
                f"PyKit tunable '{norm_path}': unknown WPIStruct type '{elem_name}'"
            )
            return False
        if not raw_bytes:
            if is_array:
                entry = _get_tracked_entry_for_path(norm_path)
                uid = self._mock.get_uid(norm_path)
                if entry is not None and uid is not None:
                    obj, on_tune = entry
                    if hasattr(obj, "set"):
                        obj.set([])
                        tunables.TunableRegistry.record_tune_applied(uid)
                        if on_tune is not None:
                            on_tune([])
                        return True
            tunables.TunableRegistry.report_warning(
                f"PyKit tunable '{norm_path}': empty struct payload skipped"
            )
            return False

        if is_array:
            self._mock.set_struct_vector(
                norm_path, wpistruct.unpack_array(struct_cls, raw_bytes)
            )
        else:
            self._mock.set_struct(norm_path, wpistruct.unpack(struct_cls, raw_bytes))
        return True
