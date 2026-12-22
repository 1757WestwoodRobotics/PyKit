Recording Inputs
================

Every hardware sensor, motor feedback value, and dashboard control consumed by robot logic should enter through a logged input layer so matches can be replayed deterministically.

IO Interfaces & ``@autolog``
----------------------------

PyKit separates hardware SDK calls from subsystem logic using an **IO class** and an ``@autolog`` input dataclass:

.. code-block:: python

   from dataclasses import dataclass
   from wpimath import Rotation2d
   from pykit.autolog import autolog


   @autolog
   @dataclass
   class DriveInputs:
       left_position_rad: float = 0.0
       left_velocity_rad_per_sec: float = 0.0
       right_position_rad: float = 0.0
       right_velocity_rad_per_sec: float = 0.0
       gyro_yaw: Rotation2d = Rotation2d()


   class DriveIO:
       def update_inputs(self, inputs: DriveInputs) -> None:
           pass

#. **Hardware / Sim Implementations:** Subclass ``DriveIO`` in ``DriveIOReal`` (hardware CAN/HAL devices) and ``DriveIOSim`` (WPILib physics simulation), populating fields inside ``update_inputs(self, inputs)``.
#. **Replay Mode:** Instantiate the no-op ``DriveIO()`` base class when replaying logs so no hardware or physics sim runs.
#. **Subsystem Usage:** In the subsystem's ``periodic()``, call ``self.io.update_inputs(self.inputs)`` followed by ``Logger.process_inputs("Drive", self.inputs)``:

.. code-block:: python

   from commands2 import Subsystem
   from pykit.logger import Logger


   class Drive(Subsystem):
       def __init__(self, io: DriveIO) -> None:
           super().__init__()
           self.io = io
           self.inputs = DriveInputs()

       def periodic(self) -> None:
           self.io.update_inputs(self.inputs)
           Logger.process_inputs("Drive", self.inputs)

           # Read self.inputs fields after process_inputs(...)
           ...

How ``@autolog`` Differs from AdvantageKit (Java)
-------------------------------------------------

* ``@autolog`` attaches ``to_log`` and ``from_log`` methods **directly on the decorated dataclass**—you do not reference a generated ``*AutoLogged`` subclass.
* Nested ``@autolog`` dataclasses, ``Optional[T]`` / ``T | None``, 1D and 2D ``list`` / ``tuple``, ``list[bytes]``, ``Enum`` / pybind11 enums, ``wpiutil.Color`` / ``Color8Bit``, and ``WPIStruct`` objects (such as ``Pose2d`` and ``Rotation2d``) are supported automatically.

Tunables & Dashboard Inputs (``tunables``)
------------------------------------------

Because WPILib ``2027`` replaced ``SmartDashboard`` and ``SendableChooser`` with the native ``tunables`` API, PyKit automatically registers :class:`~pykit.loggedtunablebackend.LoggedTunableBackend` on ``tunables.TunableRegistry`` inside :class:`~pykit.loggedrobot.LoggedRobot`, :class:`~pykit.loggedopmoderobot.LoggedOpModeRobot`, and :meth:`~pykit.logger.Logger.start`.

* Standard ``tunables`` entries (``tunables.add_double``, ``tunables.add_boolean``, ``tunables.add_int``, ``tunables.add_long``, ``tunables.add_float``, ``tunables.add``, ``tunables.Selectable``, ``wpimath.PIDController``, ``wpilib.Field2d``, etc.) are logged under ``TunableInputs/`` in live mode and replayed deterministically without reading or writing NetworkTables.
* All tunables publish to NetworkTables under ``/Tunables`` by default. Call :meth:`~pykit.logger.Logger.set_tunable_prefix` (for example ``Logger.set_tunable_prefix("/Custom")`` or ``""``) before ``Logger.start()`` to customize the NetworkTables prefix.

.. code-block:: python

   import tunables
   from wpimath import PIDController

   auto_chooser: tunables.Selectable[str] = tunables.Selectable()
   auto_chooser.add_default("Do Nothing", "none")
   auto_chooser.add("Drive Forward", "forward")
   tunables.publish("Auto Choices", auto_chooser)

   max_speed = tunables.add_double("Tuning/MaxSpeed", 3.5)
   current_limit = max_speed.get()

   pid = PIDController(0.1, 0.0, 0.0)
   tunables.publish("Flywheel/PID", pid)

.. note::

   Remote NetworkTables tuning writes are coalesced once per cycle during :meth:`~pykit.logger.Logger.periodic_before_user` into ``TunableInputs/`` in sorted canonical path order. Avoid registering custom backends on ``tunables.TunableRegistry`` or mutating tunables from background threads.
