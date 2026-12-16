from rev import (
    PersistMode,
    ResetMode,
    SparkLowLevel,
    SparkMax,
    SparkMaxConfig,
)
from wpilib import CANPort

from constants.math import kRadiansPerRevolution, kSecondsPerMinute
from subsystems.superstructure import rollerconstants
from subsystems.superstructure.rollerio import RollerIO
from util.sparkutil import isOk, tryUntilOk


class RollerIOSpark(RollerIO):
    def __init__(self) -> None:
        self.rollerMotor = SparkMax(
            CANPort.CAN_S0,
            rollerconstants.kRollerCanId,
            SparkLowLevel.MotorType.BRUSHLESS,
        )
        self.encoder = self.rollerMotor.get_encoder()

        config = SparkMaxConfig()
        config.set_idle_mode(SparkMaxConfig.IdleMode.BRAKE).smart_current_limit(
            int(rollerconstants.kCurrentLimit)
        ).voltage_compensation(12.0)
        config.encoder.quadrature_measurement_period(10).quadrature_average_depth(2)

        tryUntilOk(
            5,
            lambda: self.rollerMotor.configure(
                config,
                ResetMode.RESET_SAFE_PARAMETERS,
                PersistMode.PERSIST_PARAMETERS,
            ),
        )

    def updateInputs(self, inputs: RollerIO.RollerIOInputs) -> None:
        posFactor = kRadiansPerRevolution / rollerconstants.kMotorReduction
        velFactor = (
            kRadiansPerRevolution / kSecondsPerMinute / rollerconstants.kMotorReduction
        )
        isOk(
            self.rollerMotor,
            self.encoder.get_position,
            lambda v: setattr(inputs, "positionRad", v * posFactor),
        )
        isOk(
            self.rollerMotor,
            self.encoder.get_velocity,
            lambda v: setattr(inputs, "velocityRadPerSec", v * velFactor),
        )
        isOk(
            self.rollerMotor,
            self.rollerMotor.get_applied_output,
            lambda v: setattr(inputs, "appliedVolts", v * 12.0),
        )
        isOk(
            self.rollerMotor,
            self.rollerMotor.get_output_current,
            lambda v: setattr(inputs, "currentAmps", v),
        )

    def setVoltage(self, volts: float) -> None:
        self.rollerMotor.set_voltage(volts)
