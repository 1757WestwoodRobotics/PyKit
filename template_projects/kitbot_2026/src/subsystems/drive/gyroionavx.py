from wpimath import Rotation2d

from constants.math import kRadiansPerDegree
from subsystems.drive.gyroio import GyroIO

try:
    from navx import AHRS  # type: ignore[import-not-found]
except ImportError:
    AHRS = None


class GyroIONavX(GyroIO):
    def __init__(self) -> None:
        if AHRS is None:
            raise ImportError(
                "navx package is required for GyroIONavX (pending 2027 release)"
            )
        self.navx = AHRS.create_spi()

    def updateInputs(self, inputs: GyroIO.GyroIOInputs) -> None:
        inputs.connected = self.navx.isConnected()
        inputs.yawPosition = Rotation2d.from_degrees(-self.navx.getAngle())
        inputs.yawVelocityDegPerSec = -self.navx.getRawGyroZ() * kRadiansPerDegree
