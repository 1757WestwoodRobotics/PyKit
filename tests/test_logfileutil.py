import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest

from pykit.logfileutil import ENVIRONMENT_VARIABLE, LogFileUtil


def test_add_path_suffix() -> None:
    assert LogFileUtil.add_path_suffix("test.wpilog", "_sim") == "test_sim.wpilog"
    assert LogFileUtil.add_path_suffix("test_sim.wpilog", "_sim") == "test_sim_2.wpilog"
    assert (
        LogFileUtil.add_path_suffix("test_sim_2.wpilog", "_sim") == "test_sim_3.wpilog"
    )
    assert LogFileUtil.add_path_suffix("no_extension", "_sim") == "no_extension"


def test_find_replay_log_env_var(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ENVIRONMENT_VARIABLE, "/tmp/from_env.wpilog")
    assert LogFileUtil.find_replay_log_env_var() == "/tmp/from_env.wpilog"
    assert LogFileUtil.find_replay_log() == "/tmp/from_env.wpilog"


def test_find_replay_log_advantagescope(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv(ENVIRONMENT_VARIABLE, raising=False)
    ascope_file = tmp_path / "akit-log-path.txt"
    ascope_file.write_text("/tmp/from_ascope.wpilog\n", encoding="utf-8")
    with patch.object(tempfile, "gettempdir", return_value=str(tmp_path)):
        assert LogFileUtil.find_replay_log_advantagescope() == "/tmp/from_ascope.wpilog"
        assert LogFileUtil.find_replay_log() == "/tmp/from_ascope.wpilog"


def test_find_replay_log_user_strips_quotes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv(ENVIRONMENT_VARIABLE, raising=False)
    with patch.object(tempfile, "gettempdir", return_value=str(tmp_path)):
        with patch("builtins.input", return_value='"/tmp/quoted.wpilog"'):
            assert LogFileUtil.find_replay_log() == "/tmp/quoted.wpilog"
        with patch("builtins.input", return_value="'/tmp/single_quoted.wpilog'"):
            assert LogFileUtil.find_replay_log() == "/tmp/single_quoted.wpilog"
