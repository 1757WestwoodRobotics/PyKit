import atexit
import gc
import inspect
import os
import queue
import subprocess
import sys
import threading
from typing import Any, Callable, Protocol

from wpilib import RobotBase, RobotController, Timer, deployinfo
import ntcore
import tunables
import wpiutil
from wpiutil import Alert

from pykit.alertlogger import AlertLogger
from pykit.autolog import AutoLogInputManager, AutoLogOutputManager
from pykit.inputs.loggableds import LoggedDriverStation
from pykit.inputs.loggablepowerdistribution import LoggedPowerDistribution
from pykit.inputs.loggablesystemstats import LoggedSystemStats
from pykit.logdatareceiver import LogDataReceiver
from pykit.loggedtunablebackend import LoggedTunableBackend, normalize_nt_prefix
from pykit.logreplaysource import LogReplaySource
from pykit import logtable as _logtable
from pykit.logtable import LogTable
from pykit.radiologger import RadioLogger
from pykit.receiverthread import RECEIVER_QUEUE_CAPACITY, ReceiverThread

_RECEIVER_QUEUE_WARNING_THRESHOLD = int(RECEIVER_QUEUE_CAPACITY * 0.2)
_RECEIVER_QUEUE_WARNING_RISE_NS = 3_000_000_000
_RECEIVER_QUEUE_ALERT_MIN_NS = 30_000_000_000


class _ConsoleRecorder:
    def __init__(self, orig: Any) -> None:
        self.orig = orig
        self.lock = threading.Lock()
        self.chunks: list[str] = []
        self._active = True

    def write(self, s: str) -> int:
        with self.lock:
            try:
                self.orig.write(s)
                try:
                    self.orig.flush()
                except (OSError, ValueError):
                    pass
                if self._active:
                    self.chunks.append(s)
            except (OSError, ValueError, RuntimeError):
                pass
        return len(s)

    def flush(self) -> None:
        with self.lock:
            try:
                self.orig.flush()
            except (OSError, ValueError):
                pass

    def drain(self) -> str:
        with self.lock:
            if not self.chunks:
                return ""
            out = "".join(self.chunks)
            self.chunks.clear()
            return out

    def close_capture(self) -> None:
        with self.lock:
            self._active = False
            self.chunks.clear()

    def __getattr__(self, name: str) -> Any:
        return getattr(self.orig, name)


class _ConsoleSourceProtocol(Protocol):
    def get_new_data(self) -> str: ...
    def get_fault(self) -> bool: ...
    def close(self) -> None: ...


class _SystemcoreConsoleSource:
    """Reads native + Python stdout/stderr from systemd journalctl on SystemCore."""

    _COMMAND = [
        "/bin/bash",
        "-c",
        "exec journalctl -f -u robot.service -n all -o cat "
        "_SYSTEMD_INVOCATION_ID=$(systemctl show -p InvocationID --value robot.service)",
    ]

    def __init__(self, alert: Alert) -> None:
        self._alert = alert
        self._queue: queue.Queue[str] = queue.Queue(maxsize=100)
        self._stop_event = threading.Event()
        self._proc_lock = threading.Lock()
        self._failed_fault = False
        self._proc: subprocess.Popen[str] | None = None
        self._thread = threading.Thread(
            target=self._run, name="PyKit_SystemcoreConsoleSource", daemon=True
        )
        self._thread.start()

    def _run(self) -> None:
        with self._proc_lock:
            if self._stop_event.is_set():
                return
            try:
                # pylint: disable-next=consider-using-with
                self._proc = subprocess.Popen(
                    self._COMMAND,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True,
                    errors="replace",
                )
            except OSError:
                print("[PyKit] Failed to launch console capture process, disabling.")
                self._failed_fault = True
                self._alert.set(True)
                return
            proc = self._proc

        assert proc.stdout is not None
        try:
            for line in proc.stdout:
                if self._stop_event.is_set():
                    break
                text = line.rstrip("\r\n")
                while not self._stop_event.is_set():
                    try:
                        self._queue.put(text, timeout=0.05)
                        break
                    except queue.Full:
                        continue
        except (OSError, ValueError):
            if not self._stop_event.is_set():
                print("[PyKit] Failed to read from console capture process, disabling.")
                self._failed_fault = True
                self._alert.set(True)
        finally:
            self._terminate_proc()

    def _terminate_proc(self) -> None:
        with self._proc_lock:
            proc = self._proc
            if proc is None:
                return
            try:
                if proc.stdout is not None:
                    proc.stdout.close()
            except (OSError, ValueError):
                pass
            try:
                proc.terminate()
            except OSError:
                pass

    def get_new_data(self) -> str:
        """Drains buffered journalctl lines captured since the last cycle."""
        lines: list[str] = []
        while True:
            try:
                lines.append(self._queue.get_nowait())
            except queue.Empty:
                break
        return "\n".join(lines)

    def get_fault(self) -> bool:
        """Returns True if launching or reading journalctl failed."""
        return self._failed_fault

    def close(self) -> None:
        """Stops the background journalctl reader and terminates the child process."""
        self._stop_event.set()
        self._terminate_proc()
        self._thread.join(timeout=0.5)


class Logger:
    """Central manager for recording and replaying robot telemetry in nanoseconds."""

    replay_source: LogReplaySource | None = None
    running: bool = False
    cycle_count: int = 0
    entry: LogTable = LogTable(0)
    output_table: LogTable = LogTable(0)
    metadata: dict[str, str] = {}
    check_console: bool = True
    check_robot_base: bool = True
    robot_base_prefix: str = "LoggedRobot"

    _orig_stdout: Any | None = None
    _orig_stderr: Any | None = None
    _orig_get_time: Any | None = None
    _orig_timer_get_timestamp: Any | None = None
    _console_wrapped: bool = False
    _console_stdout: _ConsoleRecorder | None = None
    _console_stderr: _ConsoleRecorder | None = None
    _console_source: _ConsoleSourceProtocol | None = None
    _systemcore_console_alert = Alert(
        "PyKit",
        "systemcore-console-failed",
        "Failed to capture console data to PyKit log.",
        Alert.Level.MEDIUM,
    )

    data_receivers: list[LogDataReceiver] = []
    tunable_backend: LoggedTunableBackend | None = None
    tunable_prefix: str = "/Tunables"
    _receiver_thread: ReceiverThread | None = None

    _receiver_queue_fault: bool = False
    _console_fault: bool = False
    _last_receiver_queue_fault_ns: int = -(10**18)
    _receiver_queue_warning_start_ns: int | None = None
    _last_receiver_queue_warning_ns: int = -(10**18)
    _receiver_queue_alert = Alert(
        "PyKit",
        "receiver-queue",
        "Log data receivers are not keeping up, some PyKit data will be lost.",
        Alert.Level.MEDIUM,
    )
    _receiver_queue_warning_alert = Alert(
        "PyKit",
        "receiver-queue-warning",
        "Log data receivers are falling behind.",
        Alert.Level.LOW,
    )
    _last_gc_collections: int = 0

    class AdvancedHooks:
        """Hooks for custom robot base classes."""

        @staticmethod
        def disable_robot_base_check() -> None:
            """Disables verifying that `LoggedRobot` or `LoggedOpModeRobot` is used."""
            Logger.check_robot_base = False

        @staticmethod
        def set_console_source(console_source: _ConsoleSourceProtocol | None) -> None:
            """Sets a custom console capture source (matching AdvantageKit)."""
            Logger._console_source = console_source

    @classmethod
    def reset(cls) -> None:
        """Resets registered receivers, inputs, metadata, and flags (for tests)."""
        cls.replay_source = None
        cls.running = False
        cls.cycle_count = 0
        cls.entry = LogTable(0)
        cls.output_table = LogTable(0)
        cls.metadata.clear()
        cls.data_receivers.clear()
        if cls.tunable_backend is not None:
            cls.tunable_backend.close()
            cls.tunable_backend = None
        cls.tunable_prefix = "/Tunables"
        tunables.TunableRegistry.reset()
        cls._receiver_thread = None
        cls._receiver_queue_fault = False
        cls._console_fault = False
        cls._last_receiver_queue_fault_ns = -(10**18)
        cls._receiver_queue_warning_start_ns = None
        cls._last_receiver_queue_warning_ns = -(10**18)
        cls._receiver_queue_alert.set(False)
        cls._receiver_queue_warning_alert.set(False)
        cls._systemcore_console_alert.set(False)
        if cls._console_source is not None:
            cls._console_source.close()
            cls._console_source = None
        cls.check_robot_base = True
        cls.check_console = True
        cls.robot_base_prefix = "LoggedRobot"
        AutoLogInputManager.logged_classes.clear()
        AutoLogInputManager._unweakrefable_classes.clear()
        AutoLogOutputManager.registered_instances.clear()
        AutoLogOutputManager._unweakrefable_instances.clear()
        AlertLogger.reset()
        _logtable._last_insert_failure_times.clear()
        LogTable.clear_caches()

    @classmethod
    def disable_console_capture(cls) -> None:
        """Disables automatic stdout/stderr capture to `Console`."""
        cls.check_console = False

    @classmethod
    def set_replay_source(cls, replay_source: LogReplaySource | None) -> None:
        """Sets the log replay source; ignored when running on real hardware."""
        if cls.running:
            return
        if RobotBase.is_real():
            print("[PyKit] Replay mode is disabled on real robot hardware.")
            return
        cls.replay_source = replay_source

    @classmethod
    def is_replay(cls) -> bool:
        """Returns True if a replay source is configured."""
        return cls.replay_source is not None

    @classmethod
    def has_replay_source(cls) -> bool:
        """Alias for `is_replay()` matching AdvantageKit."""
        return cls.replay_source is not None

    @classmethod
    def set_output_metadata(cls, key: str, prop: str, value: Any) -> None:
        """Sets a metadata property on an output field."""
        if cls.running:
            cls.output_table.set_metadata(key, prop, value)

    @classmethod
    def record_output(
        cls,
        key: str,
        value: Any,
        unit: str | None = None,
        type_str: str = "",
    ) -> None:
        """Records a value or zero-arg supplier to `/RealOutputs` or `/ReplayOutputs`."""
        if cls.running:
            if callable(value) and not isinstance(value, type):
                value = value()
            cls.output_table.put(key, value, type_str=type_str, unit=unit)

    @classmethod
    def record_metadata(cls, key: str, value: str) -> None:
        """Records run metadata into `/RealMetadata` or `/ReplayMetadata`."""
        if cls.running:
            print(
                "[PyKit] WARNING: Logger.record_metadata() called after Logger.start(); ignored."
            )
            return
        cls.metadata[key] = value

    @classmethod
    def record_deploy_metadata(cls) -> None:
        """Records WPILib deployinfo metadata (host, user, date, path, git) if available."""
        deploy_config = deployinfo.get_deploy_data()
        if deploy_config is None:
            return
        cls.record_metadata("Deploy Host", deploy_config.get("deploy-host", ""))
        cls.record_metadata("Deploy User", deploy_config.get("deploy-user", ""))
        cls.record_metadata("Deploy Date", deploy_config.get("deploy-date", ""))
        cls.record_metadata("Code Path", deploy_config.get("code-path", ""))
        cls.record_metadata("Git Hash", deploy_config.get("git-hash", ""))
        cls.record_metadata("Git Branch", deploy_config.get("git-branch", ""))
        cls.record_metadata("Git Description", deploy_config.get("git-desc", ""))

    @classmethod
    def process_inputs(cls, prefix: str, inputs: Any) -> None:
        """Logs or replays an `@autolog` input dataclass."""
        if cls.running:
            if cls.is_replay():
                inputs.from_log(cls.entry, prefix)
            else:
                inputs.to_log(cls.entry, prefix)

    @classmethod
    def add_data_receiver(cls, receiver: LogDataReceiver) -> None:
        """Adds a `LogDataReceiver` before `Logger.start()`."""
        if cls.running:
            print(
                "[PyKit] WARNING: Logger.add_data_receiver() called after Logger.start(); ignored."
            )
            return
        cls.data_receivers.append(receiver)

    @classmethod
    def register_tunable_backend(cls) -> None:
        """Registers PyKit's deterministic tunable backend if not already installed."""
        if cls.tunable_backend is None:
            cls.tunable_backend = LoggedTunableBackend(
                ntcore.NetworkTableInstance.get_default(), cls.tunable_prefix
            )
            cls.tunable_backend.register()

    @classmethod
    def set_tunable_prefix(cls, prefix: str | None) -> None:
        """Sets the NetworkTables prefix used for WPILib tunables before `Logger.start()`."""
        if not cls.running:
            cls.tunable_prefix = normalize_nt_prefix(prefix)
            if cls.tunable_backend is not None:
                cls.tunable_backend.set_nt_prefix(cls.tunable_prefix)

    @classmethod
    def _detect_robot_base(cls) -> None:
        frame = inspect.currentframe()
        try:
            while frame is not None:
                self_obj = frame.f_locals.get("self")
                prefix = getattr(self_obj, "_pykit_robot_prefix", None)
                if prefix in ("LoggedRobot", "LoggedOpModeRobot"):
                    cls.robot_base_prefix = prefix
                    return
                frame = frame.f_back
        finally:
            del frame

        if cls.check_robot_base:
            raise RuntimeError(
                "Main robot class must inherit from LoggedRobot or LoggedOpModeRobot "
                "when using PyKit (or call Logger.AdvancedHooks.disable_robot_base_check())."
            )

    @classmethod
    def start(cls) -> None:
        """Initializes logging, metadata, console capture, time source, and receiver thread."""
        if cls.running:
            return

        cls._detect_robot_base()

        if cls.replay_source is not None:
            hal_sim_env = os.environ.get("HALSIM_EXTENSIONS", "")
            if hal_sim_env:
                print(
                    "[PyKit] WARNING: HALSIM_EXTENSIONS is set while running replay; "
                    "disable HAL sim extensions for deterministic replay."
                )

        cls.running = True
        try:
            cls.cycle_count = 0
            cls.entry = LogTable(0)
            cls._last_gc_collections = sum(s["collections"] for s in gc.get_stats())
            AlertLogger.reset()

            if cls.replay_source is not None:
                cls.replay_source.start()
                cls.output_table = cls.entry.get_subtable("ReplayOutputs")
                metadata_table = cls.entry.get_subtable("ReplayMetadata")
            else:
                cls.output_table = cls.entry.get_subtable("RealOutputs")
                metadata_table = cls.entry.get_subtable("RealMetadata")

            cls.register_tunable_backend()
            assert cls.tunable_backend is not None
            cls.tunable_backend.start(cls.has_replay_source())

            for key, value in cls.metadata.items():
                metadata_table.put(key, value)

            cls.output_table.set_metadata(
                "Logger/EntryUpdateMS",
                "detail",
                "Time spent updating the active log table timestamp or reading the next replay cycle, in milliseconds.",
            )
            cls.output_table.set_metadata(
                "Logger/DriverStationMS",
                "detail",
                "Time spent saving Driver Station inputs (or applying them during replay), in milliseconds.",
            )
            cls.output_table.set_metadata(
                "Logger/TunableInputsMS",
                "detail",
                "Time spent syncing WPILib Tunables inputs with NetworkTables or replay, in milliseconds.",
            )
            cls.output_table.set_metadata(
                "Logger/SystemStatsMS",
                "detail",
                "Time spent writing SystemStats and PowerDistribution data to the log table, in milliseconds.",
            )
            cls.output_table.set_metadata(
                "Logger/AutoLogOutputMS",
                "detail",
                "Time spent evaluating @autolog_output fields and methods, in milliseconds.",
            )
            cls.output_table.set_metadata(
                "Logger/AlertLoggerMS",
                "detail",
                "Time spent reading active Driver Station alerts into the log table, in milliseconds.",
            )
            cls.output_table.set_metadata(
                "Logger/RadioLogMS",
                "detail",
                "Time spent recording the latest VH-109 radio status into the log table, in milliseconds.",
            )
            cls.output_table.set_metadata(
                "Logger/ConsoleMS",
                "detail",
                "Time spent capturing sys.stdout and sys.stderr console output, in milliseconds.",
            )
            cls.output_table.set_metadata(
                "Logger/DataReceivers/QueuedCycles",
                "detail",
                f"Number of loop cycles currently queued for background log receivers "
                f"(max {RECEIVER_QUEUE_CAPACITY}; sustained growth indicates slow IO).",
            )
            cls.output_table.set_metadata(
                f"{cls.robot_base_prefix}/FullCycleMS",
                "detail",
                "Total execution time of the loop cycle (UserCodeMS + LogPeriodicMS), in milliseconds.",
            )
            cls.output_table.set_metadata(
                f"{cls.robot_base_prefix}/UserCodeMS",
                "detail",
                "Execution time of user periodic code during the loop cycle, in milliseconds.",
            )
            cls.output_table.set_metadata(
                f"{cls.robot_base_prefix}/LogPeriodicMS",
                "detail",
                "Total execution time of PyKit's periodic work before and after user code, "
                "in milliseconds.",
            )
            cls.output_table.set_metadata(
                f"{cls.robot_base_prefix}/GCCounts",
                "detail",
                "Number of Python garbage collection cycles that occurred during the loop cycle.",
            )
            if cls.check_console:
                cls.output_table.set_metadata("Console", "clearEmpty", True)
                cls.output_table.set_metadata(
                    "Console",
                    "detail",
                    "Standard output (sys.stdout), standard error (sys.stderr), "
                    "and captured console output from the robot program.",
                )
                if not cls._console_wrapped and cls._console_source is None:
                    if RobotBase.is_real():
                        cls._console_source = _SystemcoreConsoleSource(
                            cls._systemcore_console_alert
                        )
                    else:
                        try:
                            cls._orig_stdout = sys.stdout
                            cls._orig_stderr = sys.stderr
                            cls._console_stdout = _ConsoleRecorder(cls._orig_stdout)
                            cls._console_stderr = _ConsoleRecorder(cls._orig_stderr)
                            sys.stdout = cls._console_stdout
                            sys.stderr = cls._console_stderr
                            cls._console_wrapped = True
                        except (AttributeError, RuntimeError, TypeError):
                            pass

            cls._receiver_thread = ReceiverThread(cls.data_receivers)
            cls._receiver_thread.start()

            # shortcut: RobotController.set_time_source(fn) in wpilib 2027.1.0b1 aborts at Py_Finalize()
            # (gilstate_tss_set); restore it once upstream clears its static std::function on shutdown.
            cls._orig_get_time = RobotController.get_time
            cls._orig_timer_get_timestamp = Timer.get_timestamp
            RobotController.get_time = staticmethod(cls.get_timestamp)  # type: ignore[method-assign]
            Timer.get_timestamp = staticmethod(  # type: ignore[method-assign]
                lambda: cls.get_timestamp() / 1_000_000_000.0
            )
            wpiutil.set_now_impl(cls.get_timestamp)
            cls.periodic_before_user()
        except Exception:
            cls.end()
            raise

    @classmethod
    def end(cls) -> None:
        """Stops the logger, drains the background receiver queue, and releases resources."""
        if not cls.running:
            return
        cls.running = False

        try:
            if cls._console_source is not None:
                try:
                    cls._console_source.close()
                except OSError:
                    pass
                cls._console_source = None
            if cls._console_wrapped:
                try:
                    if cls._orig_stdout is not None:
                        sys.stdout = cls._orig_stdout
                    if cls._orig_stderr is not None:
                        sys.stderr = cls._orig_stderr
                except (AttributeError, RuntimeError):
                    pass
                cls._console_wrapped = False
                if cls._console_stdout is not None:
                    cls._console_stdout.close_capture()
                if cls._console_stderr is not None:
                    cls._console_stderr.close_capture()
                cls._console_stdout = None
                cls._console_stderr = None
                cls._orig_stdout = None
                cls._orig_stderr = None

            if cls.replay_source is not None:
                cls.replay_source.end()

            if cls.tunable_backend is not None:
                cls.tunable_backend.close()
                cls.tunable_backend = None

            if cls._receiver_thread is not None:
                try:
                    cls._receiver_thread.shutdown_and_join(timeout=None)
                finally:
                    cls._receiver_thread = None
        finally:
            LoggedSystemStats.end()
            RadioLogger.end()
            if cls._orig_get_time is not None:
                RobotController.get_time = cls._orig_get_time  # type: ignore[method-assign]
                cls._orig_get_time = None
            if cls._orig_timer_get_timestamp is not None:
                Timer.get_timestamp = cls._orig_timer_get_timestamp  # type: ignore[method-assign]
                cls._orig_timer_get_timestamp = None
            wpiutil.set_now_impl(None)

    @classmethod
    def get_receiver_queue_fault(cls) -> bool:
        """Returns True if the receiver queue overflowed and dropped frames."""
        return cls._receiver_queue_fault

    @classmethod
    def get_console_fault(cls) -> bool:
        """Returns True if console log capture failed."""
        return cls._console_fault

    @classmethod
    def run_every_n(cls, n: int, func: Callable[[], Any]) -> None:
        """Runs `func` once every `n` loop cycles when called periodically."""
        if n > 0 and cls.cycle_count % n == 0:
            func()

    @classmethod
    def get_timestamp(cls) -> int:
        """Returns the current frame timestamp in nanoseconds."""
        if not cls.running:
            return int(RobotController.get_monotonic_time())
        return cls.entry.get_timestamp()

    @classmethod
    def periodic_before_user(cls) -> None:
        """Updates frame timestamp/replay data and dashboard inputs before user periodic."""
        cls.cycle_count += 1
        if not cls.running:
            return

        entry_update_start = RobotController.get_monotonic_time()
        if cls.replay_source is None:
            cls.entry.set_timestamp(RobotController.get_monotonic_time())
        else:
            if not cls.replay_source.update_table(cls.entry):
                print("End of replay reached")
                if cls.cycle_count == 1:
                    print(
                        "[ERROR] This robot did not start properly; is the replay logfile from PyKit?"
                    )
                cls.end()
                raise SystemExit(0)

        ds_start = RobotController.get_monotonic_time()
        if cls.replay_source is not None:
            LoggedDriverStation.load_from_table(cls.entry.get_subtable("DriverStation"))

        tunable_start = RobotController.get_monotonic_time()
        if cls.tunable_backend is not None:
            cls.tunable_backend.update_inputs(
                cls.entry.get_subtable(LoggedTunableBackend.LOG_TABLE_NAME)
            )
        tunable_end = RobotController.get_monotonic_time()

        cls.record_output(
            "Logger/EntryUpdateMS", (ds_start - entry_update_start) / 1_000_000.0
        )
        if cls.replay_source is not None:
            cls.record_output(
                "Logger/DriverStationMS", (tunable_start - ds_start) / 1_000_000.0
            )
        cls.record_output(
            "Logger/TunableInputsMS",
            (tunable_end - tunable_start) / 1_000_000.0,
        )

    @classmethod
    def periodic_after_user(
        cls,
        user_code_length_ns: int = 0,
        periodic_before_length_ns: int = 0,
        extra_console_data: str | None = None,
    ) -> None:
        """Logs DS/SystemStats/PD/AutoLog/Alerts/Radio/Console and enqueues frame to receivers."""
        if not cls.running:
            return

        if cls.tunable_backend is not None:
            cls.tunable_backend.post_user_flush()

        ds_start = RobotController.get_monotonic_time()
        if cls.replay_source is None:
            LoggedDriverStation.save_to_table(cls.entry.get_subtable("DriverStation"))

        system_start = RobotController.get_monotonic_time()
        if cls.replay_source is None:
            LoggedSystemStats.save_to_table(cls.entry.get_subtable("SystemStats"))
            pd = LoggedPowerDistribution.get_instance()
            if pd is not None:
                pd.save_to_table(cls.entry.get_subtable("PowerDistribution"))

        autolog_start = RobotController.get_monotonic_time()
        AutoLogOutputManager.publish_all(cls.output_table)

        alert_start = RobotController.get_monotonic_time()
        AlertLogger.periodic(cls.output_table)

        radio_start = RobotController.get_monotonic_time()
        if cls.replay_source is None:
            RadioLogger.periodic(cls.entry.get_subtable("RadioStatus"))

        console_start = RobotController.get_monotonic_time()
        if cls.check_console:
            if cls._console_source is not None:
                source_data = cls._console_source.get_new_data()
                cls._console_fault = bool(cls._console_source.get_fault())
                if (
                    source_data
                    and extra_console_data
                    and not source_data.endswith("\n")
                ):
                    combined = f"{source_data}\n{extra_console_data}"
                else:
                    combined = source_data + (extra_console_data or "")
            else:
                out_chunk = cls._console_stdout.drain() if cls._console_stdout else ""
                err_chunk = cls._console_stderr.drain() if cls._console_stderr else ""
                combined = out_chunk + err_chunk + (extra_console_data or "")
            cls.record_output("Console", combined.strip())
        elif extra_console_data:
            cls.record_output("Console", extra_console_data.strip())

        gc_start = RobotController.get_monotonic_time()
        cur_gc = sum(s["collections"] for s in gc.get_stats())
        gc_collections = max(0, cur_gc - cls._last_gc_collections)
        cls._last_gc_collections = cur_gc
        cls.record_output(f"{cls.robot_base_prefix}/GCCounts", float(gc_collections))
        end_ns = RobotController.get_monotonic_time()

        if cls.replay_source is None:
            cls.record_output(
                "Logger/DriverStationMS", (system_start - ds_start) / 1_000_000.0
            )
            cls.record_output(
                "Logger/SystemStatsMS", (autolog_start - system_start) / 1_000_000.0
            )

        cls.record_output(
            "Logger/AutoLogOutputMS", (alert_start - autolog_start) / 1_000_000.0
        )
        cls.record_output(
            "Logger/AlertLoggerMS", (radio_start - alert_start) / 1_000_000.0
        )
        cls.record_output(
            "Logger/RadioLogMS", (console_start - radio_start) / 1_000_000.0
        )
        cls.record_output("Logger/ConsoleMS", (gc_start - console_start) / 1_000_000.0)

        periodic_after_ns = end_ns - ds_start
        cls.record_output(
            f"{cls.robot_base_prefix}/UserCodeMS", user_code_length_ns / 1_000_000.0
        )
        cls.record_output(
            f"{cls.robot_base_prefix}/LogPeriodicMS",
            (periodic_before_length_ns + periodic_after_ns) / 1_000_000.0,
        )
        cls.record_output(
            f"{cls.robot_base_prefix}/FullCycleMS",
            (periodic_before_length_ns + user_code_length_ns + periodic_after_ns)
            / 1_000_000.0,
        )

        rt = cls._receiver_thread
        if rt is not None:
            rt.log_outputs(cls)
            enqueued = rt.enqueue(cls.entry, blocking=cls.replay_source is not None)
            cls._receiver_queue_fault = not enqueued

            if cls.replay_source is None:
                now_ns = RobotController.get_monotonic_time()
                if cls._receiver_queue_fault:
                    cls._last_receiver_queue_fault_ns = now_ns
                if rt.queue_size() >= _RECEIVER_QUEUE_WARNING_THRESHOLD:
                    if cls._receiver_queue_warning_start_ns is None:
                        cls._receiver_queue_warning_start_ns = now_ns
                    if (
                        now_ns - cls._receiver_queue_warning_start_ns
                    ) >= _RECEIVER_QUEUE_WARNING_RISE_NS:
                        cls._last_receiver_queue_warning_ns = now_ns
                else:
                    cls._receiver_queue_warning_start_ns = None

                fault_active = (
                    now_ns - cls._last_receiver_queue_fault_ns
                ) < _RECEIVER_QUEUE_ALERT_MIN_NS
                warn_active = (
                    not fault_active
                    and (now_ns - cls._last_receiver_queue_warning_ns)
                    < _RECEIVER_QUEUE_ALERT_MIN_NS
                )
                cls._receiver_queue_alert.set(fault_active)
                cls._receiver_queue_warning_alert.set(warn_active)


atexit.register(Logger.end)
