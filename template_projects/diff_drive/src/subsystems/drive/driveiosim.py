from wpilib.simulation import DifferentialDrivetrainSim
from wpimath import PIDController

from constants import kRobotPeriod
from subsystems.drive import driveconstants
from subsystems.drive.driveio import DriveIO
from util.helpfulmath import clamp


class DriveIOSim(DriveIO):
    def __init__(self) -> None:
        self.sim = DifferentialDrivetrainSim.create_kitbot_sim(
            driveconstants.kGearbox,
            driveconstants.kMotorReduction,
            driveconstants.kWheelRadius,
        )

        self.leftAppliedVolts = 0.0
        self.rightAppliedVolts = 0.0
        self.closedLoop = False

        self.leftPID = PIDController(driveconstants.kSimKp, 0.0, driveconstants.kSimKd)
        self.rightPID = PIDController(driveconstants.kSimKp, 0.0, driveconstants.kSimKd)

        self.leftFFVolts = 0.0
        self.rightFFVolts = 0.0

    def updateInputs(self, inputs: DriveIO.DriveIOInputs) -> None:
        if self.closedLoop:
            self.leftAppliedVolts = (
                self.leftPID.calculate(
                    self.sim.get_left_velocity() / driveconstants.kWheelRadius,
                )
                + self.leftFFVolts
            )
            self.rightAppliedVolts = (
                self.rightPID.calculate(
                    self.sim.get_right_velocity() / driveconstants.kWheelRadius,
                )
                + self.rightFFVolts
            )

        self.sim.set_inputs(
            clamp(self.leftAppliedVolts, -12.0, 12.0),
            clamp(self.rightAppliedVolts, -12.0, 12.0),
        )
        self.sim.update(kRobotPeriod)

        inputs.leftPositionRad = (
            self.sim.get_left_position() / driveconstants.kWheelRadius
        )
        inputs.leftVelocityRadPerSec = (
            self.sim.get_left_velocity() / driveconstants.kWheelRadius
        )
        inputs.leftAppliedVolts = self.leftAppliedVolts
        inputs.leftCurrentAmps = [self.sim.get_left_motor_current()]

        inputs.rightPositionRad = (
            self.sim.get_right_position() / driveconstants.kWheelRadius
        )
        inputs.rightVelocityRadPerSec = (
            self.sim.get_right_velocity() / driveconstants.kWheelRadius
        )
        inputs.rightAppliedVolts = self.rightAppliedVolts
        inputs.rightCurrentAmps = [self.sim.get_right_motor_current()]

    def setVoltage(self, leftVolts: float, rightVolts: float) -> None:
        self.closedLoop = False
        self.leftAppliedVolts = leftVolts
        self.rightAppliedVolts = rightVolts

    def setVelocity(
        self,
        leftRadPerSec: float,
        rightRadPerSec: float,
        leftFFVolts: float,
        rightFFVolts: float,
    ) -> None:
        self.closedLoop = True
        self.leftFFVolts = leftFFVolts
        self.rightFFVolts = rightFFVolts
        self.leftPID.set_setpoint(leftRadPerSec)
        self.rightPID.set_setpoint(rightRadPerSec)
