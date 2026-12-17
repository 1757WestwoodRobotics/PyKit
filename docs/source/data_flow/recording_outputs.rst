Recording Outputs
=================

Outputs represent values computed by your robot logic (target setpoints, estimated poses, PID state, mechanisms). Outputs are stored under ``/RealOutputs`` during real/sim runs and ``/ReplayOutputs`` during replay.

.. note::

   Outputs are **write-only** from user code and are not overwritten during replay—instead, replay re-computes outputs from replayed inputs so you can inspect new or modified calculations against real match logs.

``Logger.record_output``
------------------------

Record any :doc:`supported type <supported_types>` directly with :meth:`~pykit.logger.Logger.record_output`:

.. code-block:: python

   from pykit.logger import Logger

   Logger.record_output("Odometry/Robot", self.pose)
   Logger.record_output("Drive/LeftVelocity", velocity, unit="rad/s")
   Logger.record_output("Vision/Target", lambda: self.latest_target)

Pass ``unit="json"`` when logging JSON strings so AdvantageScope formats the entry as JSON.

``@autologgable_output`` & ``@autolog_output``
----------------------------------------------

To periodically log properties, zero-argument methods, or callable attributes on a subsystem or helper class automatically:

#. Decorate the class with ``@autologgable_output``.
#. Decorate each method or attribute you want logged with ``@autolog_output(...)``.

.. code-block:: python

   from wpimath import Pose2d
   from pykit.autolog import autolog_output, autologgable_output


   @autologgable_output
   class Odometry:
       def __init__(self) -> None:
           self.pose = Pose2d()

       @autolog_output(key="Odometry/EstimatedPose")
       def get_pose(self) -> Pose2d:
           return self.pose

       @autolog_output(key="Odometry/HeadingRad", unit="radians")
       def get_heading(self) -> float:
           return self.pose.rotation().radians()

* ``@autologgable_output`` registers each instance with ``AutoLogOutputManager`` when constructed (unlike AdvantageKit Java's classpath scanner, there is no package auto-scanner; classes must carry ``@autologgable_output`` or be passed to ``AutoLogOutputManager.register_instance(obj)``).
* Optional parameters on ``@autolog_output`` include ``key`` (defaults to class/member path), ``unit``, ``log_type``, and ``custom_type``.
* Non-method attributes decorated with ``@autolog_output`` also support zero-argument callables.
