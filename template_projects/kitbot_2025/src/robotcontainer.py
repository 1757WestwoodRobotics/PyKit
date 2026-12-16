import os
from typing import Optional
from commands2 import Command, cmd
from commands2.button import CommandXboxController
from commands2.sysid import SysIdRoutine
from pykit.networktables.loggednetworkchooser import LoggedNetworkChooser
from wpilib import get_deploy_directory

import constants
from commands.drivecommands import DriveCommands
from subsystems.drive.drive import Drive
from subsystems.drive.driveio import DriveIO
from subsystems.drive.driveiosim import DriveIOSim
from subsystems.drive.driveiotalonfx import DriveIOTalonFX
from subsystems.drive.gyroio import GyroIO
from subsystems.drive.gyroiopigeon2 import GyroIOPigeon2
from subsystems.roller.roller import Roller
from subsystems.roller.rollerio import RollerIO
from subsystems.roller.rolleriosim import RollerIOSim
from subsystems.roller.rolleriotalonfx import RollerIOTalonFX

try:
    from pathplannerlib.auto import AutoBuilder, NamedCommands
except ImportError:
    AutoBuilder = None
    NamedCommands = None


class RobotContainer:
    def __init__(self) -> None:
        match constants.kRobotMode:
            case constants.RobotModes.REAL:
                self.drive = Drive(DriveIOTalonFX(), GyroIOPigeon2())
                self.roller = Roller(RollerIOTalonFX())
            case constants.RobotModes.SIMULATION:
                self.drive = Drive(DriveIOSim(), GyroIO())
                self.roller = Roller(RollerIOSim())
            case constants.RobotModes.REPLAY:
                self.drive = Drive(DriveIO(), GyroIO())
                self.roller = Roller(RollerIO())

        self.autoChooser: LoggedNetworkChooser[Command] = LoggedNetworkChooser(
            "Auto Choices"
        )
        if NamedCommands is not None and AutoBuilder is not None:
            NamedCommands.registerCommand(
                "Score", self.roller.runPercent(1.0).with_timeout(3.0)
            )
            auto_folder_path = os.path.join(
                get_deploy_directory(), "pathplanner", "autos"
            )
            if os.path.isdir(auto_folder_path):
                for auto in os.listdir(auto_folder_path):
                    auto = auto.removesuffix(".auto")
                    self.autoChooser.add(auto, AutoBuilder.buildAuto(auto))
        else:
            self.autoChooser.add(
                "Drive Forward & Score",
                DriveCommands.arcadeDrive(self.drive, lambda: 0.5, lambda: 0.0)
                .with_timeout(2.0)
                .and_then(self.roller.runPercent(1.0).with_timeout(3.0))
                .with_name("Drive Forward & Score"),
            )

        self.autoChooser.add_default("Do Nothing", cmd.none())
        self.autoChooser.add(
            "Drive Simple FF Characterization",
            DriveCommands.feedForwardCharacterization(self.drive),
        )
        self.autoChooser.add(
            "Drive SysId (Quasistatic Forward)",
            self.drive.sysIdQuasistatic(SysIdRoutine.Direction.FORWARD),
        )
        self.autoChooser.add(
            "Drive SysId (Quasistatic Reverse)",
            self.drive.sysIdQuasistatic(SysIdRoutine.Direction.REVERSE),
        )
        self.autoChooser.add(
            "Drive SysId (Dynamic Forward)",
            self.drive.sysIdDynamic(SysIdRoutine.Direction.FORWARD),
        )
        self.autoChooser.add(
            "Drive SysId (Dynamic Reverse)",
            self.drive.sysIdDynamic(SysIdRoutine.Direction.REVERSE),
        )

        self.controller = CommandXboxController(0)
        self.configureButtonBindings()

    def configureButtonBindings(self) -> None:
        self.drive.set_default_command(
            DriveCommands.arcadeDrive(
                self.drive,
                lambda: -self.controller.get_left_y(),
                lambda: -self.controller.get_right_x(),
            )
        )
        self.roller.set_default_command(
            self.roller.runTeleop(
                lambda: self.controller.get_right_trigger(),
                lambda: self.controller.get_left_trigger(),
            )
        )

    def getAutonomousCommand(self) -> Optional[Command]:
        return self.autoChooser.get()
