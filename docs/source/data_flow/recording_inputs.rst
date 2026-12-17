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

Dashboard Inputs (NetworkTables)
--------------------------------

Because WPILib ``2027`` removed ``SmartDashboard`` and ``SendableChooser``, PyKit provides logged NetworkTables inputs under ``pykit.networktables`` that publish under ``/DashboardInputs/<key>`` and replay identically from logs:

* :class:`~pykit.networktables.loggednetworkchooser.LoggedNetworkChooser`: Replacement for ``SendableChooser`` using ``tunables.Selectable`` (``.add``, ``.add_default``, ``.remove``, ``.set_default``, ``.clear``, ``.get``, ``.on_change``).
* :class:`~pykit.networktables.loggednetworknumber.LoggedNetworkNumber`: Tunable/loggable ``float`` entry.
* :class:`~pykit.networktables.loggednetworkboolean.LoggedNetworkBoolean`: Tunable/loggable ``bool`` entry.
* :class:`~pykit.networktables.loggednetworkstring.LoggedNetworkString`: Tunable/loggable ``str`` entry.

All scalar dashboard values support ``.get()``, calling ``instance()``, ``.set(...)``, and ``.set_default(...)``:

.. code-block:: python

   from pykit.networktables.loggednetworkchooser import LoggedNetworkChooser
   from pykit.networktables.loggednetworknumber import LoggedNetworkNumber

   auto_chooser: LoggedNetworkChooser[str] = LoggedNetworkChooser("Auto Choices")
   auto_chooser.add_default("Do Nothing", "none")
   auto_chooser.add("Drive Forward", "forward")

   max_speed = LoggedNetworkNumber("Tuning/MaxSpeed", 3.5)
   current_limit = max_speed.get()  # or max_speed()
