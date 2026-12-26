#!/usr/bin/env python3

import os
from typing import Optional
from commands2 import Command, CommandScheduler
from pykit.logfileutil import LogFileUtil
from pykit.loggedrobot import LoggedRobot
from pykit.logger import Logger
from pykit.networktables.nt4publisher import NT4Publisher
from pykit.wpilog.wpilogreader import WPILOGReader
from pykit.wpilog.wpilogwriter import WPILOGWriter
import wpilib

import constants
from robotcontainer import RobotContainer


class DiffDrive(LoggedRobot):

    autonomousCommand: Optional[Command] = None

    def __init__(self) -> None:
        super().__init__()
        Logger.record_metadata("Robot", "DiffDrive")

        match constants.kRobotMode:
            case constants.RobotModes.REAL:
                deploy_config = wpilib.deployinfo.get_deploy_data()
                if deploy_config is not None:
                    Logger.record_metadata(
                        "Deploy Host", deploy_config.get("deploy-host", "")
                    )
                    Logger.record_metadata(
                        "Deploy User", deploy_config.get("deploy-user", "")
                    )
                    Logger.record_metadata(
                        "Deploy Date", deploy_config.get("deploy-date", "")
                    )
                    Logger.record_metadata(
                        "Code Path", deploy_config.get("code-path", "")
                    )
                    Logger.record_metadata(
                        "Git Hash", deploy_config.get("git-hash", "")
                    )
                    Logger.record_metadata(
                        "Git Branch", deploy_config.get("git-branch", "")
                    )
                    Logger.record_metadata(
                        "Git Description", deploy_config.get("git-desc", "")
                    )
                Logger.add_data_receiver(NT4Publisher(True))
                Logger.add_data_receiver(WPILOGWriter())
            case constants.RobotModes.SIMULATION:
                Logger.add_data_receiver(NT4Publisher(True))
            case constants.RobotModes.REPLAY:
                self.set_use_timing(False)  # run as fast as possible
                log_path = os.path.abspath(os.environ["LOG_PATH"])
                print(f"Starting log from {log_path}")
                Logger.set_replay_source(WPILOGReader(log_path))
                Logger.add_data_receiver(
                    WPILOGWriter(LogFileUtil.add_path_suffix(log_path, "_sim"))
                )

        Logger.start()

        self.robotContainer = RobotContainer()

    def robot_periodic(self) -> None:
        # Runs the Scheduler. This is responsible for polling buttons, adding
        # newly-scheduled commands, running already-scheduled commands, removing
        # finished or interrupted commands, and running subsystem periodic() methods.
        # This must be called from the robot's periodic block in order for anything in
        # the Command-based framework to work.
        CommandScheduler.get_instance().run()

    def disabled_start(self) -> None:
        pass

    def disabled_periodic(self) -> None:
        pass

    def autonomous_start(self) -> None:
        self.autonomousCommand = self.robotContainer.getAutonomousCommand()

        if self.autonomousCommand is not None:
            CommandScheduler.get_instance().schedule(self.autonomousCommand)

    def autonomous_periodic(self) -> None:
        pass

    def teleop_start(self) -> None:
        if self.autonomousCommand is not None:
            self.autonomousCommand.cancel()

    def teleop_periodic(self) -> None:
        pass

    def utility_start(self) -> None:
        CommandScheduler.get_instance().cancel_all()

    def utility_periodic(self) -> None:
        pass

    def simulation_start(self) -> None:
        pass

    def simulation_periodic(self) -> None:
        pass


if __name__ == "__main__":
    wpilib.RobotBase.main(DiffDrive)
