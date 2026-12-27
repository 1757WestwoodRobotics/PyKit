Installation & Existing Projects
================================

PyKit targets Python ``>=3.12`` and RobotPy ``2027.1.0b1+`` on SystemCore.

Installing PyKit
----------------

Add ``robotpy-pykit`` to your project dependencies (for example with ``uv``):

.. code-block:: bash

   uv add robotpy-pykit

Or in ``pyproject.toml``:

.. code-block:: toml

   [project]
   requires-python = ">=3.12"
   dependencies = [
       "robotpy-pykit",
       "wpilib>=2027.1.0b1",
   ]

If you are starting a new robot project from scratch, prefer starting from one of the :doc:`template_projects`.

Migrating an Existing Robot Project
-----------------------------------

1. Switch the Robot Base Class
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Replace ``wpilib.TimedRobot`` with :class:`~pykit.loggedrobot.LoggedRobot` (or ``wpilib.OpModeRobot`` with :class:`~pykit.loggedopmoderobot.LoggedOpModeRobot`), and use ``wpilib.RobotBase.main`` as the entry point:

.. code-block:: python

   import wpilib
   from pykit.loggedrobot import LoggedRobot


   class Robot(LoggedRobot):
       def __init__(self) -> None:
           super().__init__(period=0.02)
           ...


   if __name__ == "__main__":
       wpilib.RobotBase.main(Robot)

2. Configure ``Logger`` at Startup
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Configure metadata, data receivers (or replay source), and call ``Logger.start()`` in ``Robot.__init__`` **before** constructing subsystems, OpModes, or calling ``Logger.process_inputs``:

.. code-block:: python

   import os
   import wpilib
   from pykit.loggedrobot import LoggedRobot
   from pykit.logger import Logger
   from pykit.networktables.nt4publisher import NT4Publisher
   from pykit.wpilog.wpilogreader import WPILOGReader
   from pykit.wpilog.wpilogwriter import WPILOGWriter


   class Robot(LoggedRobot):
       def __init__(self) -> None:
           super().__init__(period=0.02)

           Logger.record_metadata("ProjectName", "MyRobot")

           log_path = os.environ.get("LOG_PATH")
           if wpilib.RobotBase.is_real():
               Logger.add_data_receiver(WPILOGWriter())
               Logger.add_data_receiver(NT4Publisher())
           elif log_path:
               self.set_use_timing(False)  # Run replay as fast as possible
               Logger.set_replay_source(WPILOGReader(log_path))
               Logger.add_data_receiver(
                   WPILOGWriter(WPILOGWriter.add_path_suffix(log_path, "_sim"))
               )
           else:
               Logger.add_data_receiver(WPILOGWriter())
               Logger.add_data_receiver(NT4Publisher())

           Logger.start()  # Must be called after configuring receivers/replay

           self.container = RobotContainer()

.. note::

   Pass ``NT4Publisher(act_like_akit=True)`` to publish NetworkTables entries under ``/AdvantageKit`` instead of ``/PyKit``.

3. Isolate Hardware Behind IO Interfaces
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Move motor controllers, sensors, and vendor SDK calls out of subsystem logic into dedicated IO classes populated via ``update_inputs(inputs)`` and passed through ``Logger.process_inputs(...)``. See :doc:`../data_flow/recording_inputs` for details.

4. Verify Timestamp & 2027 Conventions
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

* **Nanoseconds everywhere:** ``Logger.get_timestamp()`` and ``RobotController.get_time()`` return integer nanoseconds, while ``Timer.get_timestamp()`` returns seconds as a float (all deterministically patched during replay). Use ``RobotController.get_monotonic_time()`` only for non-deterministic hardware timing inside IO classes.
* **No ``SmartDashboard`` / ``SendableChooser``:** Use WPILib ``2027`` ``tunables`` (``tunables.Selectable``, ``tunables.add_double``, ``tunables.publish``) and ``wpiutil.Alert`` instead; PyKit's :class:`~pykit.loggedtunablebackend.LoggedTunableBackend` automatically logs and replays all ``tunables`` entries.
* **No ``LiveWindow`` or ``wpilib.run()``:** Use ``wpilib.RobotBase.main(Robot)``.
