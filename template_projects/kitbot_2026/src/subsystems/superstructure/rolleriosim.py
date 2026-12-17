from wpilib.simulation import DCMotorSim
from wpimath import DCMotor, Models

from constants import kRobotPeriod
from subsystems.superstructure import rollerconstants
from subsystems.superstructure.rollerio import RollerIO
from util.helpfulmath import clamp


class RollerIOSim(RollerIO):
    def __init__(self) -> None:
        self.appliedVolts = 0.0
        gearbox = DCMotor.cim(1)
        self.sim = DCMotorSim(
            Models.single_jointed_arm_from_physical_constants(
                gearbox, 0.004, rollerconstants.kMotorReduction
            ),
            gearbox,
        )

    def updateInputs(self, inputs: RollerIO.RollerIOInputs) -> None:
        self.sim.set_input_voltage(self.appliedVolts)
        self.sim.update(kRobotPeriod)

        inputs.positionRad = self.sim.get_angular_position()
        inputs.velocityRadPerSec = self.sim.get_angular_velocity()
        inputs.appliedVolts = self.appliedVolts
        inputs.currentAmps = self.sim.get_current_draw()

    def setVoltage(self, volts: float) -> None:
        self.appliedVolts = clamp(volts, -12.0, 12.0)
