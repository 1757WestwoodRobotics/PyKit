from rev import (
    ClosedLoopSlot,
    PersistMode,
    ResetMode,
    SparkBase,
    SparkLowLevel,
    SparkMax,
    SparkMaxConfig,
)
from wpilib import CANPort

from constants.math import kRadiansPerRevolution, kSecondsPerMinute
from subsystems.drive import driveconstants
from subsystems.drive.driveio import DriveIO
from util.sparkutil import isOk, isOkMulti, tryUntilOk


class DriveIOSpark(DriveIO):

    def __init__(self) -> None:
        self.leftLeader = SparkMax(
            CANPort.CAN_S0,
            driveconstants.kLeftLeaderCanId,
            SparkLowLevel.MotorType.BRUSHLESS,
        )
        self.rightLeader = SparkMax(
            CANPort.CAN_S0,
            driveconstants.kRightLeaderCanId,
            SparkLowLevel.MotorType.BRUSHLESS,
        )
        self.leftFollower = SparkMax(
            CANPort.CAN_S0,
            driveconstants.kLeftFollowerCanId,
            SparkLowLevel.MotorType.BRUSHLESS,
        )
        self.rightFollower = SparkMax(
            CANPort.CAN_S0,
            driveconstants.kRightFollowerCanId,
            SparkLowLevel.MotorType.BRUSHLESS,
        )

        self.leftEncoder = self.leftLeader.get_encoder()
        self.rightEncoder = self.rightLeader.get_encoder()

        self.leftController = self.leftLeader.get_closed_loop_controller()
        self.rightController = self.rightLeader.get_closed_loop_controller()

        config = SparkMaxConfig()
        config.set_idle_mode(SparkMaxConfig.IdleMode.BRAKE).smart_current_limit(
            int(driveconstants.kCurrentLimit)
        ).voltage_compensation(12.0)
        config.closed_loop.pid(driveconstants.kRealKp, 0.0, driveconstants.kRealKd)
        config.encoder.quadrature_measurement_period(10).quadrature_average_depth(2)

        config.inverted(driveconstants.kLeftInverted)
        tryUntilOk(
            5,
            lambda: self.leftLeader.configure(
                config,
                ResetMode.RESET_SAFE_PARAMETERS,
                PersistMode.PERSIST_PARAMETERS,
            ),
        )

        config.inverted(driveconstants.kRightInverted)
        tryUntilOk(
            5,
            lambda: self.rightLeader.configure(
                config,
                ResetMode.RESET_SAFE_PARAMETERS,
                PersistMode.PERSIST_PARAMETERS,
            ),
        )

        config.inverted(driveconstants.kLeftInverted).follow(self.leftLeader)
        tryUntilOk(
            5,
            lambda: self.leftFollower.configure(
                config,
                ResetMode.RESET_SAFE_PARAMETERS,
                PersistMode.PERSIST_PARAMETERS,
            ),
        )

        config.inverted(driveconstants.kRightInverted).follow(self.rightLeader)
        tryUntilOk(
            5,
            lambda: self.rightFollower.configure(
                config,
                ResetMode.RESET_SAFE_PARAMETERS,
                PersistMode.PERSIST_PARAMETERS,
            ),
        )

    def updateInputs(self, inputs: DriveIO.DriveIOInputs) -> None:
        posFactor = kRadiansPerRevolution / driveconstants.kMotorReduction
        velFactor = (
            kRadiansPerRevolution / kSecondsPerMinute / driveconstants.kMotorReduction
        )

        isOk(
            self.leftLeader,
            self.leftEncoder.get_position,
            lambda v: setattr(inputs, "leftPositionRad", v * posFactor),
        )
        isOk(
            self.leftLeader,
            self.leftEncoder.get_velocity,
            lambda v: setattr(inputs, "leftVelocityRadPerSec", v * velFactor),
        )
        isOkMulti(
            self.leftLeader,
            [self.leftLeader.get_applied_output, self.leftLeader.get_bus_voltage],
            lambda multiResults: setattr(
                inputs,
                "leftAppliedVolts",
                multiResults[0] * multiResults[1],
            ),
        )
        isOkMulti(
            self.leftLeader,
            [
                self.leftLeader.get_output_current,
                self.leftFollower.get_output_current,
            ],
            lambda multiResults: setattr(
                inputs,
                "leftCurrentAmps",
                [multiResults[0], multiResults[1]],
            ),
        )

        isOk(
            self.rightLeader,
            self.rightEncoder.get_position,
            lambda v: setattr(inputs, "rightPositionRad", v * posFactor),
        )
        isOk(
            self.rightLeader,
            self.rightEncoder.get_velocity,
            lambda v: setattr(inputs, "rightVelocityRadPerSec", v * velFactor),
        )
        isOkMulti(
            self.rightLeader,
            [self.rightLeader.get_applied_output, self.rightLeader.get_bus_voltage],
            lambda multiResults: setattr(
                inputs,
                "rightAppliedVolts",
                multiResults[0] * multiResults[1],
            ),
        )
        isOkMulti(
            self.rightLeader,
            [
                self.rightLeader.get_output_current,
                self.rightFollower.get_output_current,
            ],
            lambda multiResults: setattr(
                inputs,
                "rightCurrentAmps",
                [multiResults[0], multiResults[1]],
            ),
        )

    def setVoltage(self, leftVolts: float, rightVolts: float) -> None:
        self.leftLeader.set_voltage(leftVolts)
        self.rightLeader.set_voltage(rightVolts)

    def setVelocity(
        self,
        leftRadPerSec: float,
        rightRadPerSec: float,
        leftFFVolts: float,
        rightFFVolts: float,
    ) -> None:
        radPerSecToMotorRpm = (
            driveconstants.kMotorReduction * kSecondsPerMinute / kRadiansPerRevolution
        )
        self.leftController.set_setpoint(
            leftRadPerSec * radPerSecToMotorRpm,
            SparkBase.ControlType.VELOCITY,
            ClosedLoopSlot.SLOT0,
            leftFFVolts,
        )
        self.rightController.set_setpoint(
            rightRadPerSec * radPerSecToMotorRpm,
            SparkBase.ControlType.VELOCITY,
            ClosedLoopSlot.SLOT0,
            rightFFVolts,
        )
