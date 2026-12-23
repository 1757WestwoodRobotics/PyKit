import os
import re
import tempfile
from pathlib import Path
from typing import Optional

ENVIRONMENT_VARIABLE = "AKIT_LOG_PATH"
_ADVANTAGESCOPE_FILENAME = "akit-log-path.txt"


class LogFileUtil:
    """Utility functions for managing log file paths."""

    @staticmethod
    def add_path_suffix(path: str, suffix: str) -> str:
        """
        Adds a suffix to the given path (e.g. "test.wpilog" -> "test_sim.wpilog").
        If the input path already contains the suffix, an index will be added instead.
        """
        dot_index = path.rfind(".")
        if dot_index == -1:
            return path
        basename = path[:dot_index]
        extension = path[dot_index:]
        if basename.endswith(suffix):
            return f"{basename}_2{extension}"
        if re.match(rf".+{re.escape(suffix)}_[0-9]+$", basename):
            split_index = basename.rfind("_")
            index = int(basename[split_index + 1 :])
            return f"{basename[:split_index]}_{index + 1}{extension}"
        return f"{basename}{suffix}{extension}"

    @staticmethod
    def find_replay_log() -> str:
        """
        Finds the path to a log file for replay, using the following priorities:
        1. The value of the "AKIT_LOG_PATH" environment variable, if set
        2. The file currently open in AdvantageScope, if available
        3. The result of the prompt displayed to the user
        """
        env_path = LogFileUtil.find_replay_log_env_var()
        if env_path is not None:
            print(
                f'[PyKit] Replaying log from {ENVIRONMENT_VARIABLE} environment variable: "{env_path}"'
            )
            return env_path

        advantagescope_log_path = LogFileUtil.find_replay_log_advantagescope()
        if advantagescope_log_path is not None:
            print(
                f'[PyKit] Replaying log from AdvantageScope: "{advantagescope_log_path}"'
            )
            return advantagescope_log_path

        print(
            f"[PyKit] No log provided with the {ENVIRONMENT_VARIABLE} "
            "environment variable or through AdvantageScope."
        )
        filename = LogFileUtil.find_replay_log_user()
        if (
            len(filename) >= 2
            and filename[0] in ("'", '"')
            and filename[0] == filename[-1]
        ):
            filename = filename[1:-1]
        return filename

    @staticmethod
    def find_replay_log_env_var() -> Optional[str]:
        """Get the filepath to a log given by the "AKIT_LOG_PATH" environment variable."""
        return os.environ.get(ENVIRONMENT_VARIABLE)

    @staticmethod
    def find_replay_log_advantagescope() -> Optional[str]:
        """Get the filepath to the log currently open in AdvantageScope."""
        temp_path = Path(tempfile.gettempdir()) / _ADVANTAGESCOPE_FILENAME
        try:
            with temp_path.open("r", encoding="utf-8") as f:
                line = f.readline().rstrip("\r\n")
                return line if line else None
        except OSError:
            return None

    @staticmethod
    def find_replay_log_user() -> str:
        """Prompt the user for a log filepath on standard input."""
        try:
            return input("[PyKit] Enter path to log file: ")
        except EOFError as exc:
            print()
            raise EOFError(
                f"Standard input is unavailable. Provide a log path via the "
                f"{ENVIRONMENT_VARIABLE} environment variable or open a log in AdvantageScope."
            ) from exc
