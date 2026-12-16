from typing import Callable
from commands2 import Command, Subsystem, cmd
from pykit.logger import Logger

from subsystems.superstructure.rollerio import RollerIO


class Roller(Subsystem):
    def __init__(self, io: RollerIO) -> None:
        super().__init__()
        self.io = io
        self.inputs = RollerIO.RollerIOInputs()

    def periodic(self) -> None:
        self.io.updateInputs(self.inputs)
        Logger.process_inputs("Roller", self.inputs)

    def runPercent(self, percent: float) -> Command:
        return cmd.run_end(
            lambda: self.io.setVoltage(percent * 12.0),
            lambda: self.io.setVoltage(0.0),
            self,
        )

    def runTeleop(
        self, forward: Callable[[], float], reverse: Callable[[], float]
    ) -> Command:
        def execute() -> None:
            volts = (forward() - reverse()) * 12.0
            self.io.setVoltage(volts)

        return cmd.run_end(
            execute,
            lambda: self.io.setVoltage(0.0),
            self,
        )
