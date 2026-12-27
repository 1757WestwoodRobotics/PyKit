Built-In Logging
================

Even before you add subsystem inputs or outputs, PyKit automatically logs core robot diagnostics, timing data, and inputs on every cycle.

Deterministic Timestamps
------------------------

``Logger.start()`` synchronizes WPILib's Python time sources with PyKit's nanosecond clock:

* :meth:`~pykit.logger.Logger.get_timestamp` (integer **nanoseconds**)
* ``wpilib.RobotController.get_time()`` (integer **nanoseconds**)
* ``wpiutil.now()`` (integer **nanoseconds**)
* ``wpilib.Timer.get_timestamp()`` (float **seconds**, derived from the same nanosecond clock)

All of these replay deterministically from the ``/Timestamp`` column of the ``.wpilog`` / ``.wpilogxz`` file. For non-deterministic wall-clock measurements strictly inside IO classes (such as sensor latency checks), use ``wpilib.RobotController.get_monotonic_time()``.

.. note::

   PyKit restores ``wpiutil.set_now_impl(None)`` automatically inside :meth:`~pykit.logger.Logger.end` when the competition loop exits.

Driver Station
--------------

Under ``/DriverStation``, PyKit logs alliance/station mode, enabled/autonomous/test/estop state, match info, attached joysticks (for ``DriverStationBackend.JOYSTICK_PORTS`` ports under ``Joystick0/``..``Joystick{N-1}/``, including buttons, axes, and POVs), and touchpad data. ``RobotMode`` is recorded by enum ``.name``.

Tunables & Dashboard Inputs
---------------------------

All WPILib ``tunables`` entries (``tunables.Selectable``, ``tunables.add_double``, ``tunables.publish``, ``PIDController``, etc.) publish to ``/Tunables`` in NetworkTables by default and record/replay remote tune changes deterministically under ``TunableInputs/`` via :class:`~pykit.loggedtunablebackend.LoggedTunableBackend`. See :doc:`recording_inputs` for details.

Alerts
------

WPILib ``wpiutil.Alert`` instances are collected automatically by :class:`~pykit.alertlogger.AlertLogger` and published under ``RealOutputs/Alerts`` (and ``RealOutputs/AlertGroups/<group>``).

Console Output
--------------

Console output is captured from ``Logger.start()`` onward and logged under the ``Console`` key (using ``_SystemcoreConsoleSource`` on real SystemCore hardware and wrapping ``sys.stdout`` / ``sys.stderr`` in simulation and replay). Call :meth:`~pykit.logger.Logger.disable_console_capture` before ``Logger.start()`` to opt out.

Radio Status (VH-109)
---------------------

On real SystemCore hardware, :class:`~pykit.radiologger.RadioLogger` polls the VH-109 radio endpoint (``http://10.<te>.<am>.1/status``) every ``5.0`` seconds in the background and logs:

* ``RadioStatus/Connected`` (boolean)
* ``RadioStatus/Status`` (JSON string)

Power Distribution
------------------

Instantiate :class:`~pykit.inputs.loggablepowerdistribution.LoggedPowerDistribution` **before** calling ``Logger.start()`` to enable deterministic logging of battery/rail telemetry under ``PowerDistribution/``:

.. code-block:: python

   from wpilib import CANPort, PowerDistribution
   from pykit.inputs.loggablepowerdistribution import LoggedPowerDistribution

   # Uses CANPort.CAN_S0 and auto-detects module type/ID by default
   LoggedPowerDistribution(
       bus_id=CANPort.CAN_S0,
       module_id=None,
       module_type=None,
   )

Logged keys under ``PowerDistribution/`` include ``Temperature``, ``Voltage``, ``ChannelCurrent``, ``TotalCurrent``, ``TotalPower``, ``TotalEnergy``, ``ChannelCount``, ``Faults``, and ``StickyFaults``.

System Stats
------------

PyKit logs SystemCore and runtime health under ``/SystemStats``:

* ``BatteryVoltage`` (``volts``)
* ``3v3Current`` (``amps``)
* ``CPU/Temperature`` (``celsius``)
* ``TeamNumber``, ``EpochTimeValid``
* ``Faults/Brownout``
* ``Versions/WPILib``, ``Versions/PyKit``
* ``NTClients/*``

Performance Diagnostics
-----------------------

PyKit automatically records loop timing and queue metrics (all durations in milliseconds):

* **Robot loop (``LoggedRobot/`` or ``LoggedOpModeRobot/``):** ``FullCycleMS``, ``UserCodeMS``, ``LogPeriodicMS``, ``GCCounts``
* **Logger breakdown (``Logger/``):** ``EntryUpdateMS``, ``DriverStationMS``, ``TunableInputsMS``, ``SystemStatsMS``, ``AutoLogOutputMS``, ``AlertLoggerMS``, ``RadioLogMS``, ``ConsoleMS``
* **Receiver pipeline (``Logger/DataReceivers/``):** ``QueuedCycles`` (capacity ``2000``; non-blocking drop in live mode, blocking in replay mode so zero frames are dropped) and ``<Receiver>MS`` per receiver.
