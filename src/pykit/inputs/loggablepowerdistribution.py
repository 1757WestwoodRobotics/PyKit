from wpilib import CANPort, PowerDistribution

from pykit.logtable import LogTable


def _encode_faults(faults: object, num_channels: int) -> int:
    mask = 0
    if getattr(faults, "brownout", False):
        mask |= 1 << 0
    if getattr(faults, "can_warning", False):
        mask |= 1 << 1
    if getattr(faults, "hardware_fault", False):
        mask |= 1 << 2
    get_breaker = getattr(faults, "get_breaker_fault", None)
    if get_breaker is not None:
        for ch in range(num_channels):
            if get_breaker(ch):
                mask |= 1 << (3 + ch)
    return mask


class LoggedPowerDistribution:
    """Manages logging power distribution telemetry on SystemCore."""

    bus_id: CANPort
    module_id: int | None
    module_type: PowerDistribution.ModuleType | None
    distribution: PowerDistribution | None = None
    instance: "LoggedPowerDistribution | None" = None

    def __init__(
        self,
        bus_id: CANPort = CANPort.CAN_S0,
        module_id: int | None = None,
        module_type: PowerDistribution.ModuleType | None = None,
    ) -> None:
        self.bus_id = bus_id
        self.module_id = module_id
        self.module_type = module_type

        try:
            if module_id is None or module_type is None:
                self.distribution = PowerDistribution(bus_id)
            else:
                self.distribution = PowerDistribution(bus_id, module_id, module_type)
        except (RuntimeError, OSError, ValueError) as e:
            print(
                f"[LoggedPowerDistribution] Could not initialize PowerDistribution: {e}"
            )
            self.distribution = None

        LoggedPowerDistribution.instance = self

    @classmethod
    def get_instance(cls) -> "LoggedPowerDistribution | None":
        """Returns the singleton instance if configured."""
        return cls.instance

    @classmethod
    def reset(cls) -> None:
        """Clears the singleton instance for test isolation."""
        cls.instance = None

    def save_to_table(self, table: LogTable) -> None:
        """Logs power distribution voltages, currents, energy, and faults into `table`."""
        if self.distribution is None:
            return

        if table.get_metadata("Temperature") is None:
            table.set_metadata(
                "Temperature",
                "detail",
                "Internal temperature of the power distribution board.",
            )
            table.set_metadata(
                "Voltage",
                "detail",
                "Input bus voltage measured by the power distribution board.",
            )
            table.set_metadata(
                "ChannelCurrent",
                "detail",
                "Output current drawn on each power distribution channel.",
            )
            table.set_metadata(
                "TotalCurrent",
                "detail",
                "Total combined output current across all channels.",
            )
            table.set_metadata(
                "TotalPower",
                "detail",
                "Total instantaneous power delivered by the power distribution board.",
            )
            table.set_metadata(
                "TotalEnergy",
                "detail",
                "Cumulative energy delivered by the power distribution board since reset.",
            )
            table.set_metadata(
                "ChannelCount",
                "detail",
                "Number of output channels on the configured power distribution board.",
            )
            table.set_metadata(
                "Faults",
                "detail",
                "Bitmask of currently active faults on the power distribution board.",
            )
            table.set_metadata(
                "StickyFaults",
                "detail",
                "Bitmask of latched (sticky) faults on the power distribution board since last cleared.",
            )

        try:
            dist = self.distribution
            num_channels = dist.get_num_channels()
            table.put("Temperature", dist.get_temperature(), unit="celsius")
            table.put("Voltage", dist.get_voltage(), unit="volts")
            table.put("ChannelCurrent", dist.get_all_currents(), unit="amps")
            table.put("TotalCurrent", dist.get_total_current(), unit="amps")
            table.put("TotalPower", dist.get_total_power(), unit="watts")
            table.put("TotalEnergy", dist.get_total_energy(), unit="joules")
            table.put("ChannelCount", num_channels)
            table.put("Faults", _encode_faults(dist.get_faults(), num_channels))
            table.put(
                "StickyFaults", _encode_faults(dist.get_sticky_faults(), num_channels)
            )
        except (RuntimeError, OSError):
            pass
