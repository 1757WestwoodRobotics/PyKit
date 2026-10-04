import pytest
from pykit.logger import Logger
from pykit.logtable import LogTable
from pykit.logdatareciever import LogDataReciever


class MockReceiver(LogDataReciever):
    def __init__(self):
        self.received_tables = []
        self.started = False

    def start(self) -> None:
        self.started = True

    def putTable(self, table: LogTable) -> None:
        self.received_tables.append(LogTable.clone(table))


def test_logger_lifecycle_and_dispatch():
    receiver = MockReceiver()
    Logger.addDataReciever(receiver)

    Logger.start()
    assert receiver.started is True

    Logger.recordOutput("Drive/TargetSpeed", 10.5)
    Logger.recordOutput("Drive/IsNavigating", True)

    Logger.periodicAfterUser()

    assert len(receiver.received_tables) == 1
    table = receiver.received_tables[0]
    assert table.getDouble("RealOutputs/Drive/TargetSpeed", 0.0) == 10.5
    assert table.getBoolean("RealOutputs/Drive/IsNavigating", False) is True

    Logger.end()
    Logger.dataRecievers.clear()
