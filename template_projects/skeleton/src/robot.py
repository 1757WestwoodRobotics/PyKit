#!/usr/bin/env python3

import os
import wpilib
from pykit.logfileutil import LogFileUtil
from pykit.loggedrobot import LoggedRobot
from pykit.logger import Logger
from pykit.networktables.nt4publisher import NT4Publisher
from pykit.wpilog.wpilogreader import WPILOGReader
from pykit.wpilog.wpilogwriter import WPILOGWriter

import constants


class Robot(LoggedRobot):
    def __init__(self) -> None:
        super().__init__()
        Logger.record_metadata("Robot", "PyKitRobot")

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

    def robot_periodic(self) -> None:
        pass

    def disabled_start(self) -> None:
        pass

    def disabled_periodic(self) -> None:
        pass

    def autonomous_start(self) -> None:
        pass

    def autonomous_periodic(self) -> None:
        pass

    def teleop_start(self) -> None:
        pass

    def teleop_periodic(self) -> None:
        pass

    def utility_start(self) -> None:
        pass

    def utility_periodic(self) -> None:
        pass

    def simulation_start(self) -> None:
        pass

    def simulation_periodic(self) -> None:
        pass


if __name__ == "__main__":
    wpilib.RobotBase.main(Robot)
