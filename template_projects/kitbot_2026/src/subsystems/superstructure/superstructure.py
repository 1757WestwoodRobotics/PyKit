from commands2 import Command, Subsystem
from pykit.logger import Logger
from subsystems.superstructure.superstructureio import SuperstructureIO, SuperstructureIOInputs
from subsystems.superstructure.superstructureconstants import SuperstructureConstants


class Superstructure(Subsystem):
    def __init__(self, io: SuperstructureIO) -> None:
        super().__init__()
        self.io = io
        self.inputs = SuperstructureIOInputs()

    def periodic(self) -> None:
        self.io.updateInputs(self.inputs)
        Logger.processInputs("Superstructure", self.inputs)

    def intake(self) -> Command:
        return self.runEnd(
            lambda: (
                self.io.setFeederVoltage(SuperstructureConstants.intakingFeederVoltage),
                self.io.setIntakeLauncherVoltage(SuperstructureConstants.intakingIntakeVoltage),
            ),
            lambda: (
                self.io.setFeederVoltage(0.0),
                self.io.setIntakeLauncherVoltage(0.0),
            ),
        )

    def eject(self) -> Command:
        return self.runEnd(
            lambda: (
                self.io.setFeederVoltage(-SuperstructureConstants.intakingFeederVoltage),
                self.io.setIntakeLauncherVoltage(-SuperstructureConstants.intakingIntakeVoltage),
            ),
            lambda: (
                self.io.setFeederVoltage(0.0),
                self.io.setIntakeLauncherVoltage(0.0),
            ),
        )

    def launch(self) -> Command:
        return (
            self.run(
                lambda: (
                    self.io.setFeederVoltage(SuperstructureConstants.spinUpFeederVoltage),
                    self.io.setIntakeLauncherVoltage(SuperstructureConstants.launchingLauncherVoltage),
                )
            )
            .withTimeout(SuperstructureConstants.spinUpSeconds)
            .andThen(
                self.run(
                    lambda: (
                        self.io.setFeederVoltage(SuperstructureConstants.launchingFeederVoltage),
                        self.io.setIntakeLauncherVoltage(SuperstructureConstants.launchingLauncherVoltage),
                    )
                )
            )
            .finallyDo(
                lambda interrupted: (
                    self.io.setFeederVoltage(0.0),
                    self.io.setIntakeLauncherVoltage(0.0),
                )
            )
        )
