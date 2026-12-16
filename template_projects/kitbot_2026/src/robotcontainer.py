from typing import Optional
from commands2 import Command, cmd
from commands2.button import CommandXboxController
from commands2.sysid import SysIdRoutine
from pykit.networktables.loggednetworkchooser import LoggedNetworkChooser

import constants
from commands.drivecommands import DriveCommands
from subsystems.drive.drive import Drive
from subsystems.drive.driveio import DriveIO
from subsystems.drive.driveiosim import DriveIOSim
from subsystems.drive.gyroio import GyroIO
from subsystems.drive.gyroiopigeon2 import GyroIOPigeon2
from subsystems.superstructure.superstructure import Superstructure
from subsystems.superstructure.superstructureio import SuperstructureIO
from subsystems.superstructure.superstructureiosim import SuperstructureIOSim

try:
    from pathplannerlib.auto import NamedCommands
except ImportError:
    NamedCommands = None


class RobotContainer:
    def __init__(self) -> None:
        match constants.kRobotMode:
            case constants.RobotModes.REAL:
                # Real hardware IO implementations can be passed here (e.g. REV, Phoenix 6)
                self.drive = Drive(DriveIOSim(), GyroIOPigeon2())
                self.superstructure = Superstructure(SuperstructureIOSim())
            case constants.RobotModes.SIMULATION:
                self.drive = Drive(DriveIOSim(), GyroIO())
                self.superstructure = Superstructure(SuperstructureIOSim())
            case constants.RobotModes.REPLAY:
                self.drive = Drive(DriveIO(), GyroIO())
                self.superstructure = Superstructure(SuperstructureIO())

        if NamedCommands is not None:
            NamedCommands.registerCommand(
                "Launch", self.superstructure.launch().with_timeout(6.0)
            )

        self.autoChooser: LoggedNetworkChooser[Command] = LoggedNetworkChooser(
            "Auto Choices"
        )
        self.autoChooser.add_default("Do Nothing", cmd.none())
        self.autoChooser.add(
            "Launch",
            self.superstructure.launch().with_timeout(6.0).with_name("Launch"),
        )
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
        self.controller.left_bumper().while_true(self.superstructure.intake())
        self.controller.right_bumper().while_true(self.superstructure.launch())
        self.controller.a().while_true(self.superstructure.eject())

    def getAutonomousCommand(self) -> Optional[Command]:
        return self.autoChooser.get()
