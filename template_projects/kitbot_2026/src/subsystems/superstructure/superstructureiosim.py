from wpilib.simulation import DCMotorSim
from wpimath.system.plant import DCMotor
from subsystems.superstructure.superstructureio import SuperstructureIO, SuperstructureIOInputs


class SuperstructureIOSim(SuperstructureIO):
    def __init__(self) -> None:
        gearbox = DCMotor.getCIM(1)
        self.feederSim = DCMotorSim(gearbox, 1.0, 0.001)
        self.intakeLauncherSim = DCMotorSim(gearbox, 1.0, 0.001)

        self.feederAppliedVolts = 0.0
        self.intakeLauncherAppliedVolts = 0.0

    def updateInputs(self, inputs: SuperstructureIOInputs) -> None:
        self.feederSim.setInputVoltage(self.feederAppliedVolts)
        self.intakeLauncherSim.setInputVoltage(self.intakeLauncherAppliedVolts)

        self.feederSim.update(0.02)
        self.intakeLauncherSim.update(0.02)

        inputs.feederPositionRad = self.feederSim.getAngularPositionRad()
        inputs.feederVelocityRadPerSec = self.feederSim.getAngularVelocityRadPerSec()
        inputs.feederAppliedVolts = self.feederAppliedVolts
        inputs.feederCurrentAmps = self.feederSim.getCurrentDrawAmps()

        inputs.intakeLauncherPositionRad = self.intakeLauncherSim.getAngularPositionRad()
        inputs.intakeLauncherVelocityRadPerSec = self.intakeLauncherSim.getAngularVelocityRadPerSec()
        inputs.intakeLauncherAppliedVolts = self.intakeLauncherAppliedVolts
        inputs.intakeLauncherCurrentAmps = self.intakeLauncherSim.getCurrentDrawAmps()

    def setFeederVoltage(self, volts: float) -> None:
        self.feederAppliedVolts = min(max(volts, -12.0), 12.0)

    def setIntakeLauncherVoltage(self, volts: float) -> None:
        self.intakeLauncherAppliedVolts = min(max(volts, -12.0), 12.0)
