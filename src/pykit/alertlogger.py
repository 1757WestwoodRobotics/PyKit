from wpilib.simulation import AlertSim
from wpiutil import Alert

from pykit.logtable import LogTable

_HIGH = Alert.Level.HIGH
_MEDIUM = Alert.Level.MEDIUM
_LOW = Alert.Level.LOW


class _GroupKeys:
    __slots__ = ("table", "type_key", "errors_key", "warnings_key", "infos_key")

    def __init__(self, table: str) -> None:
        self.table = table
        self.type_key = f"{table}/.type"
        self.errors_key = f"{table}/errors"
        self.warnings_key = f"{table}/warnings"
        self.infos_key = f"{table}/infos"


_AlertSignature = list[tuple[str, bool, Alert.Level, str]]


class AlertLogger:
    """Logs active WPILib `Alert` entries into output tables matching AdvantageKit v27."""

    _group_keys_cache: dict[str, _GroupKeys] = {}
    _last_payload: dict[
        str, tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]
    ] = {}
    _last_signature: _AlertSignature | None = None

    @classmethod
    def reset(cls) -> None:
        """Clears cached alert group keys and payloads (used between test runs)."""
        cls._group_keys_cache.clear()
        cls._last_payload.clear()
        cls._last_signature = None

    @classmethod
    def periodic(cls, output_table: LogTable) -> None:
        """Reads all WPILib alerts and records changed groups to `output_table`."""
        signature: _AlertSignature = [
            (info.group, info.is_active(), info.level, info.text)
            for info in AlertSim.get_all()
        ]
        if signature == cls._last_signature:
            return
        cls._last_signature = signature

        grouped: dict[str, tuple[list[str], list[str], list[str]]] = {}
        for group, active, level, text in signature:
            table_name = "Alerts" if group in ("", "Alerts") else f"AlertGroups/{group}"
            if table_name not in grouped:
                grouped[table_name] = ([], [], [])
            if not active:
                continue
            errors, warnings, infos = grouped[table_name]
            if level == _HIGH:
                errors.append(text)
            elif level == _MEDIUM:
                warnings.append(text)
            elif level == _LOW:
                infos.append(text)

        for table_name, (errors, warnings, infos) in grouped.items():
            keys = cls._group_keys_cache.get(table_name)
            if keys is None:
                keys = _GroupKeys(table_name)
                cls._group_keys_cache[table_name] = keys
                output_table.put(keys.type_key, "Alerts")
                output_table.set_metadata(
                    keys.errors_key,
                    "detail",
                    "Active high level alerts in this alert group.",
                )
                output_table.set_metadata(
                    keys.warnings_key,
                    "detail",
                    "Active medium level alerts in this alert group.",
                )
                output_table.set_metadata(
                    keys.infos_key,
                    "detail",
                    "Active low level alerts in this alert group.",
                )

            snapshot = (tuple(errors), tuple(warnings), tuple(infos))
            if cls._last_payload.get(table_name) != snapshot:
                cls._last_payload[table_name] = snapshot
                output_table.put(keys.errors_key, errors)
                output_table.put(keys.warnings_key, warnings)
                output_table.put(keys.infos_key, infos)
