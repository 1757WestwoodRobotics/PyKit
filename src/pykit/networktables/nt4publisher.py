from typing import Any

from ntcore import (
    GenericPublisher,
    IntegerPublisher,
    NetworkTable,
    NetworkTableInstance,
    PubSubOptions,
)

from pykit.logdatareceiver import LogDataReceiver
from pykit.logtable import LogTable
from pykit.logvalue import LogValue, typed_values_equal

_SENTINEL = object()
_SEND_ALL_OPTIONS = PubSubOptions(send_all=True)
_IMMUTABLE_PROPS = {"mutable": False}
_TIMESTAMP_PROPS = {"unit": "nanoseconds", "mutable": False}


class NT4Publisher(LogDataReceiver):
    """Streams changed `LogTable` entries to NetworkTables 4 in real time."""

    pykit_table: NetworkTable
    timestamp_publisher: IntegerPublisher
    publishers: dict[str, GenericPublisher]
    entry_types: dict[str, LogValue.LoggableType]
    units: dict[str, str]
    last_values: dict[str, Any]
    _last_log_values: dict[str, LogValue]
    topic_keys: dict[str, str]

    def __init__(self, act_like_akit: bool = False) -> None:
        self.pykit_table = NetworkTableInstance.get_default().get_table(
            "/AdvantageKit" if act_like_akit else "/PyKit"
        )
        self.timestamp_publisher = self.pykit_table.get_integer_topic(
            self.timestamp_key[1:]
        ).publish_ex("int", _TIMESTAMP_PROPS, _SEND_ALL_OPTIONS)
        self.publishers = {}
        self.entry_types = {}
        self.units = {}
        self.last_values = {}
        self._last_log_values = {}
        self.topic_keys = {}

    def put_table(self, table: LogTable) -> None:
        """Publishes changed entries from `table` to NetworkTables 4."""
        timestamp = table.get_timestamp()
        self.timestamp_publisher.set(timestamp, timestamp)

        last_values = self.last_values
        last_log_values = self._last_log_values
        publishers = self.publishers
        entry_types = self.entry_types
        units = self.units
        pykit_table = self.pykit_table
        topic_keys = self.topic_keys

        for raw_key, new_value in table.data.items():
            if new_value is last_log_values.get(raw_key):
                continue

            nt4_type = new_value.get_nt4_type()
            if nt4_type.startswith("log:"):
                continue

            val = new_value.value
            field_type = new_value.log_type
            old_type = entry_types.get(raw_key)
            if old_type is not None and field_type != old_type:
                print(
                    f"[NT4Publisher] Type of {raw_key} changed from "
                    f"{old_type} to {field_type}, skipping publish"
                )
                continue

            old_val = last_values.get(raw_key, _SENTINEL)
            if old_val is not _SENTINEL and typed_values_equal(val, old_val):
                if new_value.unit == units.get(topic_keys.get(raw_key, "")):
                    last_log_values[raw_key] = new_value
                continue
            last_values[raw_key] = val
            last_log_values[raw_key] = new_value
            entry_types[raw_key] = field_type

            topic_key = topic_keys.get(raw_key)
            if topic_key is None:
                topic_key = raw_key[1:] if raw_key.startswith("/") else raw_key
                topic_keys[raw_key] = topic_key

            unit = new_value.unit
            publisher = publishers.get(topic_key)
            if publisher is None:
                topic = pykit_table.get_topic(topic_key)
                publisher = topic.generic_publish_ex(
                    nt4_type, _IMMUTABLE_PROPS, _SEND_ALL_OPTIONS
                )
                publishers[topic_key] = publisher
                if unit is not None:
                    topic.set_property("unit", unit)
                    units[topic_key] = unit
            elif unit is not None and units.get(topic_key) != unit:
                pykit_table.get_topic(topic_key).set_property("unit", unit)
                units[topic_key] = unit

            match new_value.log_type:
                case LogValue.LoggableType.RAW:
                    publisher.set_raw(val, timestamp)
                case LogValue.LoggableType.BOOLEAN:
                    publisher.set_boolean(val, timestamp)
                case LogValue.LoggableType.INTEGER:
                    publisher.set_integer(val, timestamp)
                case LogValue.LoggableType.FLOAT:
                    publisher.set_float(val, timestamp)
                case LogValue.LoggableType.DOUBLE:
                    publisher.set_double(val, timestamp)
                case LogValue.LoggableType.STRING:
                    publisher.set_string(val, timestamp)
                case LogValue.LoggableType.BOOLEAN_ARRAY:
                    publisher.set_boolean_array(val, timestamp)
                case LogValue.LoggableType.INTEGER_ARRAY:
                    publisher.set_integer_array(val, timestamp)
                case LogValue.LoggableType.FLOAT_ARRAY:
                    publisher.set_float_array(val, timestamp)
                case LogValue.LoggableType.DOUBLE_ARRAY:
                    publisher.set_double_array(val, timestamp)
                case LogValue.LoggableType.STRING_ARRAY:
                    publisher.set_string_array(val, timestamp)
