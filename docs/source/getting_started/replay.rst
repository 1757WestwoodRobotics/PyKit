Log Replay
==========

PyKit records all hardware inputs, Driver Station data, dashboard inputs, and deterministic timestamps on every robot loop so your entire robot program can be re-executed offline on your development machine.

How Replay Works
----------------

During normal execution (real robot or physics simulation):

#. :meth:`~pykit.logger.Logger.periodic_before_user` polls Driver Station state, dashboard inputs, system stats, and writes them to the cycle's log table.
#. Your subsystem ``periodic()`` methods (or active OpMode) call ``io.update_inputs(inputs)`` followed by ``Logger.process_inputs("Subsystem", inputs)``, which writes every input field to the log table.
#. Your control logic runs and records outputs with ``Logger.record_output(...)`` or ``@autolog_output``.
#. :meth:`~pykit.logger.Logger.periodic_after_user` enqueues a snapshot of the log table onto a background receiver thread (``WPILOGWriter`` / ``NT4Publisher``).

During **replay**:

* Hardware IO implementations should **not** be instantiated (construct a no-op base IO instance instead).
* ``Logger.process_inputs("Subsystem", inputs)`` skips updating hardware and overwrites ``inputs`` directly from the replay log.
* ``Logger.get_timestamp()``, ``RobotController.get_time()``, ``Timer.get_timestamp()``, ``DriverStation``, and dashboard inputs return the exact values recorded during the real match.
* Your robot code runs with those identical inputs and writes new outputs to ``_sim.wpilog`` for side-by-side comparison in AdvantageScope.

Running Replay
--------------

Set ``LOG_PATH`` to a ``.wpilog`` or XZ-compressed ``.wpilogxz`` file recorded with nanosecond timestamps and start RobotPy simulation:

.. code-block:: bash

   LOG_PATH=/path/to/match.wpilog uv run -- robotpy --main src sim

.. important::

   * Call ``self.set_use_timing(False)`` in replay mode so the loop executes without waiting for real-time 20 ms intervals.
   * Disable physics simulation extensions or GUI hooks in replay mode so simulated hardware does not conflict with replayed inputs.
   * ``WPILOGReader`` reads both uncompressed ``.wpilog`` and XZ-compressed ``.wpilogxz`` files whose ``/Timestamp`` metadata specifies ``unit == "nanoseconds"``.
