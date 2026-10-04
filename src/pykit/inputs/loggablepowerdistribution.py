from wpilib import PowerDistribution

from pykit.logtable import LogTable


class LoggedPowerDistribution:

    moduleId: int
    moduleType: PowerDistribution.ModuleType
    distribution: "PowerDistribution | None" = None

    instance: "LoggedPowerDistribution | None" = None

    def __init__(
        self,
        moduleId: int = 1,
        moduleType: PowerDistribution.ModuleType = PowerDistribution.ModuleType.kRev,
    ) -> None:
        """
        Creates a logged power distribution instance.

        :param moduleId: The ID of the power distribution module.
        :param moduleType: The type of the power distribution module.
        """
        self.moduleId = moduleId
        self.moduleType = moduleType

        try:
            self.distribution = PowerDistribution(self.moduleId, self.moduleType)
        except Exception as e:
            print(f"[LoggedPowerDistribution] Could not initialize PowerDistribution: {e}")
            self.distribution = None

        LoggedPowerDistribution.instance = self

    @classmethod
    def getInstance(
        cls,
    ) -> "LoggedPowerDistribution | None":
        """
        Gets the singleton instance of the logged power distribution, if configured.

        :return: The singleton instance or None if not initialized or unavailable.
        """
        return cls.instance

    def saveToTable(self, table: LogTable) -> None:
        if self.distribution is None:
            return

        try:
            table.put("Voltage", self.distribution.getVoltage())
            table.put("TotalCurrent", self.distribution.getTotalCurrent())
            table.put("TotalPower", self.distribution.getTotalPower())
            table.put("TotalEnergy", self.distribution.getTotalEnergy())
            table.put("Temperature", self.distribution.getTemperature())

            channelCurrents = []
            for channel in range(self.distribution.getNumChannels()):
                channelCurrents.append(self.distribution.getCurrent(channel))

            table.put("ChannelCurrentsList", channelCurrents)
            table.put("ChannelCurrentsTotal", sum(channelCurrents))
        except Exception as e:
            # Handle CAN bus timeouts/missing device gracefully without crashing loop
            pass
