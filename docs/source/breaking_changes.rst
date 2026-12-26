Breaking Changes (2026 → 2027)
================================

PyKit 2027 targets **RobotPy** ``2027.1.0b1+``, **Python** ``>=3.12``, and **SystemCore** hardware, matching **AdvantageKit** ``v27.0.0-alpha-7``.

All legacy 2026 names and shims have been removed.

Requirements
------------

* **Python** ``>=3.12`` (up from ``>=3.10``).
* **RobotPy** ``>=2027.1.0b1`` for ``wpilib``, ``pyntcore``, ``robotpy-wpimath``, ``robotpy-wpiutil``, ``robotpy-wpilog``, and ``robotpy-hal`` (with ``[tool.uv] prerelease = "allow"``).
* ``pyfrc`` **removed from runtime dependencies** because it is being sunset overall.

Nanosecond Timestamps
---------------------

* **All timestamps are now nanoseconds**, not microseconds (``Logger``, ``LogTable``, ``LoggedRobot``, ``LoggedOpModeRobot``, ``WPILOGWriter``, ``WPILOGReader``, and ``NT4Publisher``).
* **Old** ``.wpilog`` **files are rejected.** ``WPILOGReader`` raises ``RuntimeError`` if ``/Timestamp`` does not have ``unit == "nanoseconds"``.
* ``*MS`` **diagnostic metrics** divide nanosecond deltas by ``1_000_000.0``.
* **Color values stay hex strings.** ``Color`` and ``Color8Bit`` are still logged as ``#RRGGBB`` strings for AdvantageScope compatibility, even though ``2027.1.0b1`` added ``WPIStruct`` support.

.. note::
   ``RobotController.set_time_source()`` currently crashes at Python shutdown in ``wpilib 2027.1.0b1``.
   ``Logger.start()`` works around this with ``wpiutil.set_now_impl()`` and Python-level time patching, restored in ``Logger.end()``.
   C++ ``Timer`` instances inside ``libwpilibc.so`` will not see replay timestamps until upstream fixes teardown.

Renamed & Removed APIs
----------------------

Public modules, classes, methods, and enums now use consistent ``snake_case`` (and ``CAPS_CASE`` for enums).

Modules & Removed Classes
^^^^^^^^^^^^^^^^^^^^^^^^^

.. list-table::
   :header-rows: 1
   :widths: 45 55

   * - 2026
     - 2027
   * - ``pykit.logdatareciever.LogDataReciever``
     - ``pykit.logdatareceiver.LogDataReceiver``
   * - ``pykit.networktables.nt4Publisher``
     - ``pykit.networktables.nt4publisher``
   * - ``LoggedDashboardChooser`` & ``loggednetwork*.py``
     - Removed — use WPILib's ``tunables`` API (``tunables.Selectable``, ``tunables.add_*``, ``tunables.publish``)
   * - ``LoggedNetworkValue`` (``setDefault``, ``toLog``, ``fromLog``)
     - Removed — use ``tunables.Tunable`` (logged automatically under ``TunableInputs/``)
   * - ``AlertLogger.registerGroup()``
     - Removed — use ``wpiutil.Alert`` directly

``Logger`` Methods
^^^^^^^^^^^^^^^^^^

.. list-table::
   :header-rows: 1
   :widths: 45 55

   * - 2026
     - 2027
   * - ``setReplaySource``
     - ``set_replay_source``
   * - ``isReplay``
     - ``is_replay`` (also ``has_replay_source``)
   * - ``recordOutput``
     - ``record_output``
   * - ``recordMetadata``
     - ``record_metadata``
   * - ``processInputs``
     - ``process_inputs``
   * - ``addDataReciever``
     - ``add_data_receiver``
   * - ``registerDashboardInput``
     - ``register_tunable_backend`` (also ``set_tunable_prefix``)
   * - ``getTimestamp``
     - ``get_timestamp``
   * - ``periodicBeforeUser`` / ``periodicAfterUser``
     - ``periodic_before_user`` / ``periodic_after_user``

Other Classes & Enums
^^^^^^^^^^^^^^^^^^^^^

.. list-table::
   :header-rows: 1
   :widths: 45 55

   * - 2026
     - 2027
   * - ``LogTable`` camelCase (``getTimestamp``, ``getSubTable``, ``getDouble``, ...)
     - ``snake_case`` (``get_timestamp``, ``get_subtable``, ``get_double``, ...)
   * - ``LogValue`` (``withType``, ``getWPILOGType``, ``getNT4Type``)
     - ``with_type``, ``get_wpilog_type``, ``get_nt4_type``
   * - ``LoggableType.Integer`` (PascalCase)
     - ``LoggableType.INTEGER`` (``CAPS_CASE``)
   * - ``AutoLogInputManager.getInputs``, ``toLog`` / ``fromLog``
     - ``get_inputs``, ``to_log`` / ``from_log``
   * - ``LoggedDriverStation.saveToTable`` / ``loadFromTable``
     - ``save_to_table`` / ``load_from_table``
   * - ``LoggedSystemStats.saveToTable``
     - ``save_to_table``
   * - ``LoggedPowerDistribution.getInstance`` / ``saveToTable``
     - ``get_instance`` / ``save_to_table``
   * - ``WPILOGWriter.putTable`` / ``WPILOGReader.updateTable``
     - ``put_table`` / ``update_table``
   * - ``LogDataReceiver`` methods
     - ``put_table``, ``get_file_fault``
   * - ``LoggedRobot.robotInit()`` / ``robotPeriodic()`` / ``useTiming``
     - ``__init__`` / ``robot_periodic()`` / ``simulation_start()`` and ``set_use_timing()``

WPILib 2027 Hardware & Telemetry Changes
----------------------------------------

* **System Stats:** Removed roboRIO-only ``getFPGAVersion``, ``getFPGARevision``, and ``getFPGAButton``. Added ``BatteryVoltage``, ``SystemActive``, ``3v3Current``, ``CPU/Temperature``, ``CPU/Utilization``, ``Memory/*``, ``Storage/*``, ``Network/*``, ``Faults/*``, ``FaultCounts/*``, ``EpochTimeValid``, ``IMU/*``, ``Versions/OS/*``, ``Versions/WPILib``, and ``Versions/PyKit``.
* **Power Distribution:** Now requires a ``CANPort``: ``LoggedPowerDistribution(bus_id=CANPort.CAN_S0, module_id=None, module_type=None)``. Logs ``ChannelCurrent``, ``ChannelCount``, ``Faults``, and ``StickyFaults`` instead of ``ChannelCurrentsList`` / ``ChannelCurrentsTotal``.
* **Driver Station:** Uses ``DriverStationBackend``, ``MatchState``, ``DriverStationSim``, and ``hal.get_all_joystick_data()``.

  * ``Autonomous`` / ``Test`` booleans replaced by ``RobotMode``, ``OpModeId``, and ``OpMode``.
  * ``GameSpecificMessage`` renamed to ``GameData``.
  * Joystick logs use SDL fields (``IsGamepad``, ``SupportedOutputs``, ``ButtonsAvailable``, ``POVsAvailable``, ``POVValues``, ``AxesAvailable``, ``AxisValues``, ``Touchpad/*``).
* **Tunables:** ``LoggedTunableBackend`` automatically logs WPILib's ``tunables`` API under ``TunableInputs/`` (prefix configurable via ``Logger.set_tunable_prefix()``).
* **Alerts:** ``AlertLogger`` reads ``wpiutil.AlertSim.get_all()`` and logs ``Alerts/{.type, errors, warnings, infos}`` plus ``AlertGroups/{group}/...`` (note: ``infos``, not ``info``).

What's New in 2027
------------------

* ``LoggedOpModeRobot``: New OpMode robot base class with ``@autonomous``, ``@teleop``, ``@utility`` decorators and ``add_opmode()``.
* **Background** ``ReceiverThread``: Moves ``put_table()`` disk and NT4 I/O off the main loop (queue size ``2000``). Blocks in replay so no frames are dropped; warns via ``wpiutil.Alert`` on overflow in live mode.
* **Safety checks:** Replay is refused on real robots (``RobotBase.is_real()``). ``Logger.start()`` enforces using ``LoggedRobot`` or ``LoggedOpModeRobot`` unless ``Logger.AdvancedHooks.disable_robot_base_check()`` is called. Unhandled loop exceptions are logged to ``Console`` before re-raising.
* **USB Drive & Open Behavior:** ``WPILOGWriter`` normalizes ``/U``–``/Z`` paths, waits up to 15s for ``/proc/mounts``, reports faults via ``get_file_fault()``, and supports ``with_advantage_scope_open_behavior(...)``.
* ``RadioLogger``: Polls VH-109 ``/status`` JSON every 5 seconds via a ``Notifier``.
* ``NT4Publisher``: Publishes ``mutable: False`` and ``unit`` topic properties (``"nanoseconds"`` on ``/Timestamp``) and skips ``log:*`` custom types.
* **Performance:** Pre-allocated HAL joystick buffers, NT4 dirty-gating in ``LoggedSystemStats``, cached alert snapshots, and lazy ``gc.get_referrers()`` scanning in ``AutoLogOutputManager``.

Known Limits & Out of Scope
---------------------------

* **Supports both uncompressed** ``.wpilog`` **and XZ-compressed** ``.wpilogxz``. Uncompressed logs use C++ ``DataLogWriter`` / ``DataLogReader`` directly; ``.wpilogxz`` uses Python ``WPILOGEncoder`` + ``lzma`` (``with_xz_compression_preset()`` / ``with_no_compression()``) and streaming decompression in ``WPILOGReader``.
* **No** ``ConduitApi`` **or** ``VendorLogCapture``. Uses RobotPy's native bindings directly instead of Java/C++ vendor log wrappers.
