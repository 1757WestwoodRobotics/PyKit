from typing import Any
from ntcore import (
    GenericPublisher,
    IntegerPublisher,
    NetworkTable,
    NetworkTableInstance,
    PubSubOptions,
)

from pykit.logdatareciever import LogDataReciever
from pykit.logtable import LogTable
from pykit.logvalue import LogValue

_SENTINEL = object()


class NT4Publisher(LogDataReciever):
    """
    Data receiver backend that streams log entries to NetworkTables 4 (NT4) in real-time.

    Allows telemetry data, odometry poses, and diagnostics to be visualized live in AdvantageScope,
    Shuffleboard, or Elastic Dashboard.

    Example:
        >>> Logger.addDataReciever(NT4Publisher(actLikeAKit=True))
    """

    pykitTable: NetworkTable
    timestampPublisher: IntegerPublisher
    publishers: dict[str, GenericPublisher]
    units: dict[str, str]
    lastValues: dict[str, Any]
    topicKeys: dict[str, str]

    def __init__(self, actLikeAKit: bool = False) -> None:
        """
        Initializes the `NT4Publisher`.

        :param actLikeAKit: If True, publishes to NetworkTable `/AdvantageKit` for compatibility with AdvantageScope layout tools.
                            If False, publishes under `/PyKit`.

        Example:
            >>> publisher = NT4Publisher(actLikeAKit=True)
        """
        self.pykitTable = NetworkTableInstance.getDefault().getTable(
            "/AdvantageKit" if actLikeAKit else "/PyKit"
        )
        options = PubSubOptions()
        options.sendAll = True
        self.timestampPublisher = self.pykitTable.getIntegerTopic(
            self.timestampKey[1:]
        ).publish(options)
        self.publishers = {}
        self.units = {}
        self.lastValues = {}
        self.topicKeys = {}

    def putTable(self, table: LogTable) -> None:
        """
        Publishes changed `LogTable` entries to NetworkTables 4.

        :param table: The `LogTable` instance for the current frame.
        """

        timestamp = table.getTimestamp()
        self.timestampPublisher.set(timestamp, timestamp)

        newMap = table.data
        lastValues = self.lastValues
        publishers = self.publishers
        units = self.units
        pykitTable = self.pykitTable
        topicKeys = self.topicKeys

        for rawKey, newValue in newMap.items():
            val = newValue.value
            oldVal = lastValues.get(rawKey, _SENTINEL)
            if val == oldVal:
                continue

            lastValues[rawKey] = val

            topicKey = topicKeys.get(rawKey)
            if topicKey is None:
                topicKey = rawKey[1:] if rawKey.startswith("/") else rawKey
                topicKeys[rawKey] = topicKey

            unit = newValue.unit
            publisher = publishers.get(topicKey)
            if publisher is None:
                publisher = pykitTable.getTopic(topicKey).genericPublish(
                    newValue.getNT4Type()
                )
                publishers[topicKey] = publisher
                if unit is not None:
                    pykitTable.getTopic(topicKey).setProperty("unit", unit)
                    units[topicKey] = unit

            if unit is not None and units.get(topicKey) != unit:
                pykitTable.getTopic(topicKey).setProperty("unit", unit)
                units[topicKey] = unit

            fieldType = newValue.log_type
            match fieldType:
                case LogValue.LoggableType.Raw:
                    publisher.setRaw(val, timestamp)
                case LogValue.LoggableType.Boolean:
                    publisher.setBoolean(val, timestamp)
                case LogValue.LoggableType.Integer:
                    publisher.setInteger(val, timestamp)
                case LogValue.LoggableType.Float:
                    publisher.setFloat(val, timestamp)
                case LogValue.LoggableType.Double:
                    publisher.setDouble(val, timestamp)
                case LogValue.LoggableType.String:
                    publisher.setString(val, timestamp)
                case LogValue.LoggableType.BooleanArray:
                    publisher.setBooleanArray(val, timestamp)
                case LogValue.LoggableType.IntegerArray:
                    publisher.setIntegerArray(val, timestamp)
                case LogValue.LoggableType.FloatArray:
                    publisher.setFloatArray(val, timestamp)
                case LogValue.LoggableType.DoubleArray:
                    publisher.setDoubleArray(val, timestamp)
                case LogValue.LoggableType.StringArray:
                    publisher.setStringArray(val, timestamp)

