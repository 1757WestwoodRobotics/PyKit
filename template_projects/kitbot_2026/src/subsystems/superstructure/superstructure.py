from commands2 import Command, Subsystem
from pykit.logger import Logger

from subsystems.superstructure.superstructureconstants import SuperstructureConstants
from subsystems.superstructure.superstructureio import (
    SuperstructureIO,
    SuperstructureIOInputs,
)


class Superstructure(Subsystem):
    def __init__(self, io: SuperstructureIO) -> None:
        super().__init__()
        self.io = io
        self.inputs = SuperstructureIOInputs()

    def periodic(self) -> None:
        self.io.updateInputs(self.inputs)
        Logger.process_inputs("Superstructure", self.inputs)

    def intake(self) -> Command:
        return self.run_end(
            lambda: (
                self.io.setFeederVoltage(SuperstructureConstants.intakingFeederVoltage),
                self.io.setIntakeLauncherVoltage(
                    SuperstructureConstants.intakingIntakeVoltage
                ),
            ),
            lambda: (
                self.io.setFeederVoltage(0.0),
                self.io.setIntakeLauncherVoltage(0.0),
            ),
        )

    def eject(self) -> Command:
        return self.run_end(
            lambda: (
                self.io.setFeederVoltage(
                    -SuperstructureConstants.intakingFeederVoltage
                ),
                self.io.setIntakeLauncherVoltage(
                    -SuperstructureConstants.intakingIntakeVoltage
                ),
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
                    self.io.setFeederVoltage(
                        SuperstructureConstants.spinUpFeederVoltage
                    ),
                    self.io.setIntakeLauncherVoltage(
                        SuperstructureConstants.launchingLauncherVoltage
                    ),
                )
            )
            .with_timeout(SuperstructureConstants.spinUpSeconds)
            .and_then(
                self.run(
                    lambda: (
                        self.io.setFeederVoltage(
                            SuperstructureConstants.launchingFeederVoltage
                        ),
                        self.io.setIntakeLauncherVoltage(
                            SuperstructureConstants.launchingLauncherVoltage
                        ),
                    )
                )
            )
            .finally_do(
                lambda _interrupted: (
                    self.io.setFeederVoltage(0.0),
                    self.io.setIntakeLauncherVoltage(0.0),
                )
            )
        )
