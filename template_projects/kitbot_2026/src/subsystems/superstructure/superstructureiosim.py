from wpilib.simulation import DCMotorSim
from wpimath import DCMotor, Models

from subsystems.superstructure.superstructureio import (
    SuperstructureIO,
    SuperstructureIOInputs,
)


class SuperstructureIOSim(SuperstructureIO):
    def __init__(self) -> None:
        gearbox = DCMotor.cim(1)
        plant = Models.angular_position_from_physical_constants(gearbox, 0.001, 1.0)
        self.feederSim = DCMotorSim(plant, gearbox)
        self.intakeLauncherSim = DCMotorSim(plant, gearbox)

        self.feederAppliedVolts = 0.0
        self.intakeLauncherAppliedVolts = 0.0

    def updateInputs(self, inputs: SuperstructureIOInputs) -> None:
        self.feederSim.set_input_voltage(self.feederAppliedVolts)
        self.intakeLauncherSim.set_input_voltage(self.intakeLauncherAppliedVolts)

        self.feederSim.update(0.02)
        self.intakeLauncherSim.update(0.02)

        inputs.feederPositionRad = self.feederSim.get_angular_position()
        inputs.feederVelocityRadPerSec = self.feederSim.get_angular_velocity()
        inputs.feederAppliedVolts = self.feederAppliedVolts
        inputs.feederCurrentAmps = self.feederSim.get_motor_current()

        inputs.intakeLauncherPositionRad = self.intakeLauncherSim.get_angular_position()
        inputs.intakeLauncherVelocityRadPerSec = (
            self.intakeLauncherSim.get_angular_velocity()
        )
        inputs.intakeLauncherAppliedVolts = self.intakeLauncherAppliedVolts
        inputs.intakeLauncherCurrentAmps = self.intakeLauncherSim.get_motor_current()

    def setFeederVoltage(self, volts: float) -> None:
        self.feederAppliedVolts = min(max(volts, -12.0), 12.0)

    def setIntakeLauncherVoltage(self, volts: float) -> None:
        self.intakeLauncherAppliedVolts = min(max(volts, -12.0), 12.0)
