from dataclasses import dataclass, field
from pykit.autolog import autolog


@autolog
@dataclass
class SuperstructureIOInputs:
    feederPositionRad: float = 0.0
    feederVelocityRadPerSec: float = 0.0
    feederAppliedVolts: float = 0.0
    feederCurrentAmps: float = 0.0

    intakeLauncherPositionRad: float = 0.0
    intakeLauncherVelocityRadPerSec: float = 0.0
    intakeLauncherAppliedVolts: float = 0.0
    intakeLauncherCurrentAmps: float = 0.0


class SuperstructureIO:
    def updateInputs(self, inputs: SuperstructureIOInputs) -> None:
        pass

    def setFeederVoltage(self, volts: float) -> None:
        pass

    def setIntakeLauncherVoltage(self, volts: float) -> None:
        pass
