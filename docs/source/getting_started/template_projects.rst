Template Projects
=================

PyKit provides ready-to-run template projects under ``template_projects/`` in the repository (and packaged archives under ``template_projects/dist/``). Every template targets Python ``>=3.12`` and RobotPy ``2027.0.0a8.post1`` using ``uv``.

Available Templates
-------------------

* **``skeleton``**: Minimal :class:`~pykit.loggedrobot.LoggedRobot` starter wiring ``Logger``, ``WPILOGWriter``, ``NT4Publisher``, and ``LOG_PATH`` replay handling.
* **``diff_drive``**: Command-based differential drivetrain using :class:`~pykit.loggedrobot.LoggedRobot`, ``commands2``, ``DriveIO`` / ``DriveIOSim`` (or real hardware IO), ``@autolog`` inputs, and :class:`~pykit.networktables.loggednetworkchooser.LoggedNetworkChooser`.
* **``diff_drive_opmode``**: Differential drivetrain built on :class:`~pykit.loggedopmoderobot.LoggedOpModeRobot` with ``@teleop`` and ``@autonomous`` OpModes auto-discovered from ``src/opmodes/``, plus ``@autolog`` ``DriveIO`` / ``DriveIOSim`` simulation.
* **``kitbot_2025``**: Complete 2025 KitBot project with command-based drive and roller subsystems configured for PyKit ``2027``.
* **``kitbot_2026``**: Complete 2026 KitBot project with drive and fuel subsystems configured for PyKit ``2027``.

Running a Template
------------------

Sync dependencies from inside a template folder:

.. code-block:: bash

   uv sync

Run physics simulation:

.. code-block:: bash

   uv run -- robotpy --main src sim

Run deterministic log replay against a recorded ``.wpilog`` file:

.. code-block:: bash

   LOG_PATH=/path/to/file.wpilog uv run -- robotpy --main src sim

Deploy to SystemCore:

.. code-block:: bash

   uv run -- robotpy --main src deploy

Choosing ``LoggedRobot`` vs ``LoggedOpModeRobot``
-------------------------------------------------

* Use :class:`~pykit.loggedrobot.LoggedRobot` (``skeleton``, ``diff_drive``, ``kitbot_2025``, ``kitbot_2026``) for traditional ``IterativeRobotBase`` / ``commands2`` robot code.
* Use :class:`~pykit.loggedopmoderobot.LoggedOpModeRobot` (``diff_drive_opmode``) if your team writes WPILib ``OpMode`` classes with ``@teleop`` / ``@autonomous`` decorators; PyKit hooks ``Logger.periodic_before_user()`` and ``Logger.periodic_after_user()`` around every OpMode cycle automatically.
