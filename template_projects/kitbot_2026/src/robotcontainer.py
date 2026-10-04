from typing import Optional
from commands2 import Command, cmd
from commands2.sysid import SysIdRoutine
from commands2.button import CommandXboxController
from pykit.networktables.loggeddashboardchooser import LoggedDashboardChooser
from pathplannerlib.auto import AutoBuilder, NamedCommands

from commands.drivecommands import DriveCommands
from subsystems.drive.drive import Drive
from subsystems.drive.driveio import DriveIO
from subsystems.drive.driveiosim import DriveIOSim
from subsystems.drive.gyroio import GyroIO
from subsystems.drive.gyroiopigeon2 import GyroIOPigeon2

from subsystems.superstructure.superstructure import Superstructure
from subsystems.superstructure.superstructureio import SuperstructureIO
from subsystems.superstructure.superstructureiosim import SuperstructureIOSim

import constants


class RobotContainer:
    def __init__(self) -> None:
        match constants.kRobotMode:
            case constants.RobotModes.REAL:
                # Real hardware IO implementations can be passed here (e.g. TalonSRX, REV, Phoenix 6)
                self.drive = Drive(DriveIOSim(), GyroIOPigeon2())
                self.superstructure = Superstructure(SuperstructureIOSim())
            case constants.RobotModes.SIMULATION:
                self.drive = Drive(DriveIOSim(), GyroIO())
                self.superstructure = Superstructure(SuperstructureIOSim())
            case constants.RobotModes.REPLAY:
                self.drive = Drive(DriveIO(), GyroIO())
                self.superstructure = Superstructure(SuperstructureIO())

        NamedCommands.registerCommand(
            "Launch", self.superstructure.launch().withTimeout(6.0)
        )

        self.autoChooser: LoggedDashboardChooser[Command] = LoggedDashboardChooser(
            "Auto Choices"
        )
        self.autoChooser.setDefaultOption("Do Nothing", cmd.none())

        self.autoChooser.addOption(
            "Drive Simple FF Characterization",
            DriveCommands.feedForwardCharacterization(self.drive),
        )
        self.autoChooser.addOption(
            "Drive SysId (Quasistatic Forward)",
            self.drive.sysIdQuasistatic(SysIdRoutine.Direction.kForward),
        )
        self.autoChooser.addOption(
            "Drive SysId (Quasistatic Reverse)",
            self.drive.sysIdQuasistatic(SysIdRoutine.Direction.kReverse),
        )
        self.autoChooser.addOption(
            "Drive SysId (Dynamic Forward)",
            self.drive.sysIdDynamic(SysIdRoutine.Direction.kForward),
        )
        self.autoChooser.addOption(
            "Drive SysId (Dynamic Reverse)",
            self.drive.sysIdDynamic(SysIdRoutine.Direction.kReverse),
        )

        self.controller = CommandXboxController(0)
        self.configureButtonBindings()

    def configureButtonBindings(self) -> None:
        self.drive.setDefaultCommand(
            DriveCommands.arcadeDrive(
                self.drive,
                lambda: -self.controller.getLeftY(),
                lambda: -self.controller.getRightX(),
            )
        )
        self.controller.leftBumper().whileTrue(self.superstructure.intake())
        self.controller.rightBumper().whileTrue(self.superstructure.launch())
        self.controller.a().whileTrue(self.superstructure.eject())

    def getAutonomousCommand(self) -> Optional[Command]:
        return self.autoChooser.getSelected()
