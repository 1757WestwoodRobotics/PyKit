from ntcore import NetworkTableInstance, StringArraySubscriber

from pykit.logtable import LogTable


class AlertLogger:
    """
    Monitors NetworkTables for robot alerts (errors, warnings, and info messages) and records them to the log.

    Example:
        >>> AlertLogger.registerGroup("Drive")
        >>> AlertLogger.registerGroup("Vision")
    """

    groups: list[str] = []
    errorSubscribers: dict[str, StringArraySubscriber] = {}
    warningSubscribers: dict[str, StringArraySubscriber] = {}
    infoSubscribers: dict[str, StringArraySubscriber] = {}

    @classmethod
    def periodic(cls, outputTable: LogTable) -> None:
        """
        Periodically queries NetworkTables alert topics and outputs active alerts to the log table.

        :param outputTable: The target `LogTable` instance to write alert entries to.
        """
        for group in cls.groups:
            outputTable.put(f"{group}/.type", "Alerts")
            if group not in cls.errorSubscribers:
                cls.errorSubscribers[group] = (
                    NetworkTableInstance.getDefault()
                    .getStringArrayTopic(f"/SmartDashboard/{group}/errors")
                    .subscribe([])
                )
            if group not in cls.warningSubscribers:
                cls.warningSubscribers[group] = (
                    NetworkTableInstance.getDefault()
                    .getStringArrayTopic(f"/SmartDashboard/{group}/warnings")
                    .subscribe([])
                )
            if group not in cls.infoSubscribers:
                cls.infoSubscribers[group] = (
                    NetworkTableInstance.getDefault()
                    .getStringArrayTopic(f"/SmartDashboard/{group}/info")
                    .subscribe([])
                )
            outputTable.put(f"{group}/errors", cls.errorSubscribers[group].get())
            outputTable.put(f"{group}/warnings", cls.warningSubscribers[group].get())
            outputTable.put(f"{group}/info", cls.infoSubscribers[group].get())

    @classmethod
    def registerGroup(cls, group: str) -> None:
        """
        Registers a SmartDashboard alert group name to monitor for errors and warnings.

        :param group: The alert group key (e.g., `"Drive"`, `"Vision"`).

        Example:
            >>> AlertLogger.registerGroup("Drive")
        """
        if group not in cls.groups:
            cls.groups.append(group)

