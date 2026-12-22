Common Issues
=============

This page covers the most frequent sources of non-determinism, initialization bugs, and replay mismatches in PyKit.

Initialization Order
--------------------

``Logger.start()`` must run **after** all ``Logger.record_metadata(...)``, ``Logger.add_data_receiver(...)``, and ``Logger.set_replay_source(...)`` calls, and **before** any code calls ``Logger.process_inputs(...)``, constructs subsystems/OpModes, or relies on ``Logger.get_timestamp()``.

No receivers or metadata keys may be added once ``Logger.start()`` has started the background receiver thread.

Uninitialized Inputs
--------------------

Always run ``io.update_inputs(inputs)`` and ``Logger.process_inputs(key, inputs)`` before reading fields from ``inputs`` (such as sensor angles or encoder positions) inside subsystem logic or constructors.

If a subsystem reads an unpopulated default field during initialization or before its first ``periodic()`` call, real and replayed runs will diverge. Either populate inputs before constructing dependent state or perform initial reads inside ``periodic()``.

Non-Deterministic Data Sources
------------------------------

Replay only guarantees identical outputs when all decisions in robot logic depend solely on logged inputs and deterministic PyKit clocks. Avoid reading these sources directly outside an IO layer:

* **Wall / monotonic clocks:** Never use ``time.monotonic()``, ``time.time()``, or ``RobotController.get_monotonic_time()`` in control logic. Use ``Logger.get_timestamp()``, ``RobotController.get_time()``, or ``Timer.get_timestamp()`` instead.
* **Unlogged NetworkTables reads:** Do not read directly from ``ntcore.NetworkTableInstance`` in control logic; use WPILib's ``tunables`` API (:doc:`Tunables & Dashboard Inputs <../data_flow/recording_inputs>`) or an IO class.
* **Non-deterministic ``tunables`` usage:** Do not register custom backends on ``tunables.TunableRegistry`` (which replaces PyKit's backend) or access/mutate tunables from background threads.
* **Local files or environment state:** File reads or environment queries should either run behind an IO class or be recorded at startup via ``Logger.record_metadata(...)``.
* **Random numbers & unordered iteration:** Seed any RNG deterministically or move randomness into IO. Prefer deterministic ordering when iterating collections whose order affects control outputs.
* **Vendor high-level kinematics/swerve wrappers:** High-level vendor classes that talk directly to CAN devices inside internal background threads bypass IO logging. Keep vendor SDK calls inside ``*IO`` classes and compute kinematics/odometry in Python robot code.

Multithreading
--------------

``Logger.process_inputs``, ``Logger.record_output``, ``LogTable``, and WPILib commands/subsystems are **not thread-safe** and must only be accessed from the main robot thread.

When an IO class uses a background thread (for example, high-frequency sensor polling or network cameras):

* Keep the background thread completely encapsulated inside the IO implementation.
* Transfer buffered samples to the main thread under a lock during ``update_inputs(inputs)`` before calling ``Logger.process_inputs(...)``.
* Note that ``Logger.get_timestamp()`` is also main-thread/replay-time; timestamp hardware reads on a background thread using the monotonic clock only if you log those timestamps through the ``inputs`` dataclass.
