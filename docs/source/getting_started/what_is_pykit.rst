What is PyKit?
==============

PyKit (``robotpy-pykit``) is a pure-Python logging, telemetry, and deterministic log replay framework for FRC robots running RobotPy ``2027`` on SystemCore. It brings the architecture of `AdvantageKit <https://docs.advantagekit.org>`_ to Python.

Why Input-Driven Logging?
-------------------------

Every robot program fundamentally converts **inputs** (sensors, Driver Station joysticks, dashboard selections, timestamps) into **outputs** (motor voltage/velocity commands, solenoids, calculated poses, alerts).

Traditional logging records a curated set of calculated outputs. When an unexpected issue occurs in a match, the missing intermediate value is almost always the one field you forgot to log.

PyKit flips that model:

#. **Record every input every loop:** Sensor readings, Driver Station inputs, dashboard inputs, and deterministic timestamps are captured every cycle before user logic runs.
#. **Isolate hardware behind IO interfaces:** Subsystems depend on an abstract IO interface rather than vendor classes directly, separating hardware I/O from control and odometry logic.
#. **Replay matches locally:** Feed a recorded ``.wpilog`` (or ``.wpilogxz``) back into your Python robot code in simulation with ``LOG_PATH=/path/to/log.wpilog``. Because every input and timestamp matches the real match, your Python logic executes identically—allowing you to inspect new ``Logger.record_output(...)`` fields, diagnose edge cases, or test bug fixes against real match data.

2027 & SystemCore Focus
-----------------------

PyKit ``2027`` is built specifically for WPILib ``2027`` and SystemCore:

* **Pythonic API:** ``snake_case`` methods, ``CAPS_CASE`` enums, ``@dataclass`` + ``@autolog``, and zero-arg callable outputs.
* **Nanosecond precision:** ``Logger.get_timestamp()`` and ``RobotController.get_time()`` return integer nanoseconds (``Timer.get_timestamp()`` returns float seconds derived from the same deterministic clock).
* **Non-blocking receiver pipeline:** ``WPILOGWriter`` and ``NT4Publisher`` run on a background thread so disk and NetworkTables I/O never stall the main robot loop on SystemCore.
* **Both Robot Bases Supported:** Use :class:`~pykit.loggedrobot.LoggedRobot` (``IterativeRobotBase`` / ``commands2``) or :class:`~pykit.loggedopmoderobot.LoggedOpModeRobot` (``OpModeRobot``).
