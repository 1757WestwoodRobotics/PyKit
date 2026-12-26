import queue
import threading
import time
from typing import Any, Protocol

from pykit.logdatareceiver import LogDataReceiver
from pykit.logtable import LogTable

RECEIVER_QUEUE_CAPACITY = 2000


class _OutputRecorder(Protocol):
    def set_output_metadata(self, key: str, prop: str, value: Any) -> None: ...

    def record_output(
        self,
        key: str,
        value: Any,
        unit: str | None = None,
        type_str: str = "",
    ) -> None: ...


class ReceiverThread:
    """Background daemon thread that drains cloned `LogTable` frames to data receivers."""

    def __init__(self, receivers: list[LogDataReceiver]) -> None:
        self._queue: queue.Queue[LogTable | None] = queue.Queue(
            maxsize=RECEIVER_QUEUE_CAPACITY
        )
        self._receivers: list[LogDataReceiver] = list(receivers)
        self._receiver_names: list[str] = []
        for rec in self._receivers:
            base = type(rec).__name__
            if base not in self._receiver_names:
                self._receiver_names.append(base)
            else:
                idx = 1
                while f"{base}({idx})" in self._receiver_names:
                    idx += 1
                self._receiver_names.append(f"{base}({idx})")

        self._trace_lock = threading.Lock()
        self._trace_times: dict[str, float] = {}
        self._logged_receiver_metadata: set[str] = set()
        self._is_started = False
        self._started_event = threading.Event()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """Starts the background thread and waits until receivers have started."""
        if self._thread is not None:
            return
        self._thread = threading.Thread(
            target=self._run, name="PyKit_LogReceiver", daemon=True
        )
        self._thread.start()
        self._started_event.wait()

    def queue_size(self) -> int:
        """Returns the current number of queued cycle tables."""
        return self._queue.qsize()

    def enqueue(self, table: LogTable, *, blocking: bool) -> bool:
        """Queues a cloned `LogTable` for receivers; returns False if full in live mode."""
        cloned = LogTable.clone(table)
        if blocking:
            self._queue.put(cloned)
            return True
        try:
            self._queue.put_nowait(cloned)
            return True
        except queue.Full:
            return False

    def get_file_fault(self) -> bool:
        """Returns True if receivers haven't started or any receiver reports a file fault."""
        if not self._is_started:
            return True
        return any(rec.get_file_fault() for rec in self._receivers)

    def log_outputs(self, logger_cls: _OutputRecorder) -> None:
        """Records receiver queue size and per-receiver execution times."""
        logger_cls.record_output(
            "Logger/DataReceivers/QueuedCycles", self._queue.qsize()
        )
        with self._trace_lock:
            items = list(self._trace_times.items())
        for name, ms in items:
            key = f"Logger/DataReceivers/{name}MS"
            if name not in self._logged_receiver_metadata:
                self._logged_receiver_metadata.add(name)
                logger_cls.set_output_metadata(
                    key,
                    "detail",
                    f"Time spent processing the latest cycle in the {name} log data receiver, in milliseconds.",
                )
            logger_cls.record_output(key, ms)

    def _process_table(self, table: LogTable) -> None:
        local_times: dict[str, float] = {}
        for name, rec in zip(self._receiver_names, self._receivers):
            t0 = time.perf_counter_ns()
            try:
                rec.put_table(table)
            except Exception as exc:  # pylint: disable=broad-exception-caught
                print(f"[ReceiverThread] {name}.put_table failed: {exc}")
            t1 = time.perf_counter_ns()
            local_times[name] = (t1 - t0) / 1_000_000.0
        with self._trace_lock:
            self._trace_times = local_times

    def _run(self) -> None:
        for name, rec in zip(self._receiver_names, self._receivers):
            try:
                rec.start()
            except Exception as exc:  # pylint: disable=broad-exception-caught
                print(f"[ReceiverThread] {name}.start failed: {exc}")
        self._is_started = True
        self._started_event.set()

        while not self._stop_event.is_set():
            try:
                item = self._queue.get(timeout=0.05)
            except queue.Empty:
                continue
            if item is None:
                break
            self._process_table(item)

        while True:
            try:
                item = self._queue.get_nowait()
            except queue.Empty:
                break
            if item is None:
                continue
            self._process_table(item)

        for name, rec in zip(self._receiver_names, self._receivers):
            try:
                rec.end()
            except Exception as exc:  # pylint: disable=broad-exception-caught
                print(f"[ReceiverThread] {name}.end failed: {exc}")

    def shutdown_and_join(self, timeout: float | None = 2.0) -> None:
        """Signals shutdown, drains remaining queued frames, and joins the worker thread."""
        if self._thread is None:
            return
        self._stop_event.set()
        try:
            self._queue.put_nowait(None)
        except queue.Full:
            pass
        self._thread.join(timeout=timeout)
        if not self._thread.is_alive():
            self._thread = None
        self._is_started = False
