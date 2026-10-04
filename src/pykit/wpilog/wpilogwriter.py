import os
import random
import datetime
from tempfile import gettempdir

from typing import TYPE_CHECKING, Any

from hal import MatchType
from wpilib import RobotBase, RobotController
from wpiutil import DataLogWriter
from pykit.logdatareciever import LogDataReciever
from pykit.logger import Logger
from pykit.logtable import LogTable
from pykit.logvalue import LogValue
from pykit.wpilog import wpilogconstants

if TYPE_CHECKING:
    from wpiutil.log import DataLog


ASCOPE_FILENAME = "ascope-log-path.txt"
_SENTINEL = object()


class WPILOGWriter(LogDataReciever):
    """
    Data receiver backend that serializes and writes log entries to a standard WPILib `.wpilog` file.

    Handles automatic file naming based on DriverStation match metadata, directory creation,
    type checking, metadata unit updates, and optimized binary delta encoding.

    Example:
        >>> Logger.addDataReciever(WPILOGWriter())  # Auto-named in pyLogs/
        >>> Logger.addDataReciever(WPILOGWriter(filename="match_log.wpilog", path="/U/logs"))
    """

    log: "DataLog"
    defaultPathRio: str = "/U/logs"
    defaultPathSim: str = "pyLogs"

    folder: str
    filename: str
    randomIdentifier: str
    dsAttachedTime: int = 0
    autoRename: bool
    logDate: datetime.datetime | None
    logMatchText: str

    isOpen: bool = False
    timestampId: int
    entryIds: dict[str, int]
    entryTypes: dict[str, LogValue.LoggableType]
    entryUnits: dict[str, str]
    lastValues: dict[str, Any]
    _append_dispatch: tuple

    def __init__(self, filename: str | None = None, path: str | None = None) -> None:
        """
        Initializes the `WPILOGWriter` instance.

        :param filename: Optional custom log filename (e.g. `"robot_run.wpilog"`). If None, a random identifier
                         is generated and the log file is auto-renamed once DriverStation metadata is valid.
        :param path: Target directory folder path. If None, defaults to `pyLogs` in simulation or `/U/logs` on roboRIO.

        Example:
            >>> writer = WPILOGWriter(path="pyLogs")
        """
        actualPath = (
            (self.defaultPathSim if RobotBase.isSimulation() else self.defaultPathRio)
            if path is None
            else path
        )

        self.randomIdentifier = f"{random.randint(0, 0xFFFF):04X}"

        if path is None:
            self.folder = os.path.abspath(
                os.path.dirname(filename) if filename is not None else actualPath
            )
        else:
            # need to combine if both are specified
            self.folder = os.path.abspath(
                os.path.join(actualPath, os.path.dirname(filename))
                if filename is not None
                else actualPath
            )

        self.filename = (
            os.path.basename(filename)
            if filename is not None
            else f"pykit_{self.randomIdentifier}.wpilog"
        )
        self.autoRename = filename is None
        self.lastValues = {}

    def start(self) -> None:
        """
        Opens the `.wpilog` file writer and prepares internal dispatch tables. Automatically invoked by `Logger.start()`.
        """
        # Create folder if necessary
        if not os.path.exists(self.folder):
            try:
                os.makedirs(self.folder)
            except PermissionError as e:
                print(f"[WPILogWriter] Failed to create log folder! ({e})")
                return

        # Initialize the WPILOG file
        fullPath = os.path.join(self.folder, self.filename)
        print(f"[WPILogWriter] Creating WPILOG file at {fullPath}")
        if os.path.exists(fullPath):
            print("[WPILogWriter] File exists, overwriting")
            os.remove(fullPath)
        try:
            self.log = DataLogWriter(fullPath, extraHeader=wpilogconstants.extraHeader)
        except PermissionError as e:
            print(f"[WPILogWriter] Failed to open WPILOG file! ({e})")
            return

        self.isOpen = True
        self.timestampId = self.log.start(
            self.timestampKey,
            LogValue.LoggableType.Integer.getWPILOGType(),
            wpilogconstants.entryMetadata,
            0,
        )

        self.entryIds = {}
        self.entryTypes = {}
        self.entryUnits = {}
        self.lastValues = {}
        self.logDate = None
        self.logMatchText = ""

        self._append_dispatch = (
            None,
            self.log.appendRaw,
            self.log.appendBoolean,
            self.log.appendInteger,
            self.log.appendFloat,
            self.log.appendDouble,
            self.log.appendString,
            self.log.appendBooleanArray,
            self.log.appendIntegerArray,
            self.log.appendFloatArray,
            self.log.appendDoubleArray,
            self.log.appendStringArray,
        )

    def end(self) -> None:
        """Flushes buffered log entries, closes the `.wpilog` file, and triggers AdvantageScope integration in simulation."""
        print("[WPILogWriter] Shutting down")
        if self.isOpen:
            self.log.flush()
            self.log.stop()

        if RobotBase.isSimulation() and Logger.isReplay():
            # open ascope
            fullpath = os.path.join(gettempdir(), ASCOPE_FILENAME)
            if not os.path.exists(gettempdir()):
                return
            fullLogPath = os.path.abspath(os.path.join(self.folder, self.filename))
            print(f"Sending {fullLogPath} to AScope")
            with open(fullpath, "w", encoding="utf-8") as f:
                f.write(fullLogPath)

    def putTable(self, table: LogTable) -> None:
        """
        Writes a frame `LogTable` to the `.wpilog` binary file.

        Only modified entries are written to disk to minimize file size and CPU overhead.

        :param table: The frame `LogTable` containing current cycle log entries.
        """

        if not self.isOpen:
            return
        if self.autoRename:
            # Auto-rename log file based on timestamp and match info
            if self.logDate is None:
                if (
                    table.get("DriverStation/DSAttached", False)
                    and table.get("SystemStats/SystemTimeValid", False)
                ) or RobotBase.isSimulation():
                    if self.dsAttachedTime == 0:
                        self.dsAttachedTime = RobotController.getFPGATime() / 1e6
                    elif (
                        RobotController.getFPGATime() / 1e6 - self.dsAttachedTime
                    ) > 5 or RobotBase.isSimulation():
                        self.logDate = datetime.datetime.now()
                else:
                    self.dsAttachedTime = 0

                matchType: MatchType
                match table.get("DriverStation/MatchType", 0):
                    case 1:
                        matchType = MatchType.practice
                    case 2:
                        matchType = MatchType.qualification
                    case 3:
                        matchType = MatchType.elimination
                    case _:
                        matchType = MatchType.none

                # Build match text prefix (p/q/e + match number)
                if self.logMatchText == "" and matchType != MatchType.none:
                    match matchType:
                        case MatchType.practice:
                            self.logMatchText = "p"
                        case MatchType.qualification:
                            self.logMatchText = "q"
                        case MatchType.elimination:
                            self.logMatchText = "e"
                        case _:
                            self.logMatchText = "u"
                    self.logMatchText += str(table.get("DriverStation/MatchNumber", 0))

                # Generate new filename with timestamp, event, and match info
                filename = "pykit_"
                if self.logDate is not None:
                    filename += self.logDate.strftime("%Y%m%d_%H%M%S")
                else:
                    filename += self.randomIdentifier
                eventName = (
                    table.get("DriverStation/EventName", "").lower().replace(" ", "_")
                )
                if eventName != "":
                    filename += f"_{eventName}"
                if self.logMatchText != "":
                    filename += f"_{self.logMatchText}"
                filename += ".wpilog"
                if self.filename != filename:
                    # Rename log file by closing current and opening new
                    print(f"[WPILogWriter] Renaming log to {filename}")
                    fullPath = os.path.join(self.folder, self.filename)
                    os.rename(fullPath, os.path.join(self.folder, filename))

                    self.filename = filename

        # Write timestamp entry
        timestamp = table.getTimestamp()
        self.log.appendInteger(self.timestampId, timestamp, timestamp)

        newMap = table.data
        entryIds = self.entryIds
        entryTypes = self.entryTypes
        entryUnits = self.entryUnits
        lastValues = self.lastValues
        dispatch = self._append_dispatch

        for key, newValue in newMap.items():
            val = newValue.value
            fieldType = newValue.log_type

            if key not in entryIds:
                fieldUnit = newValue.unit
                metadata = (
                    wpilogconstants.entryMetadata
                    if fieldUnit is None
                    else wpilogconstants.entryMetadataUnits.replace("$UNITSTR", fieldUnit)
                )
                entryId = self.log.start(
                    key,
                    newValue.getWPILOGType(),
                    metadata,
                    timestamp,
                )
                entryIds[key] = entryId
                entryTypes[key] = fieldType
                if fieldUnit is not None:
                    entryUnits[key] = fieldUnit

                lastValues[key] = val
                dispatch[fieldType.value](entryId, val, timestamp)
            else:
                oldVal = lastValues.get(key, _SENTINEL)
                if val != oldVal:
                    if fieldType != entryTypes[key]:
                        print(
                            f"[WPILOGWriter] Type of {key} changed from "
                            f"{entryTypes[key]} to {fieldType}, skipping log"
                        )
                        continue

                    entryId = entryIds[key]
                    fieldUnit = newValue.unit
                    if fieldUnit is not None and entryUnits.get(key) != fieldUnit:
                        self.log.setMetadata(
                            entryId,
                            wpilogconstants.entryMetadataUnits.replace(
                                "$UNITSTR", fieldUnit
                            ),
                            timestamp,
                        )
                        entryUnits[key] = fieldUnit

                    lastValues[key] = val
                    dispatch[fieldType.value](entryId, val, timestamp)

        self.log.flush()

    def close(self) -> None:
        """Flushes buffered records and closes the underlying DataLog file stream."""
        if self.isOpen:
            self.log.flush()
            self.log.stop()
            self.isOpen = False


