Supported Telemetry Types
=========================

PyKit supports logging and replaying primitives, byte buffers, 1D/2D sequences, WPILib structs, colors, enums, ``TelemetryLoggable`` widgets, and zero-argument output callables.

Primitives
----------

The following primitive Python types map directly to WPILOG / NetworkTables entries:

* ``bool`` (boolean)
* ``int`` (64-bit integer)
* ``float`` (64-bit double by default; pass ``LogValue.LoggableType.FLOAT`` to ``log_type`` or ``LogValue.with_type(...)`` for 32-bit float)
* ``str`` (string)
* ``bytes``, ``bytearray``, ``memoryview`` (``raw`` byte arrays)

.. note::

   Passing ``None`` to :meth:`~pykit.logtable.LogTable.put` is ignored safely without writing an entry.

1D Sequences
------------

Homogeneous ``list`` and ``tuple`` values are supported for:

* ``bool`` (``bool[]``)
* ``int`` (``int64[]``; ``bool`` elements are rejected from ``int`` arrays)
* ``float`` (``float[]`` / ``double[]``; mixed ``int`` and ``float`` lists promote to ``double[]``)
* ``str`` (``string[]``)
* ``Enum`` / WPILib pybind11 enums (``string[]`` of ``.name`` values)
* ``wpiutil.Color`` / ``wpiutil.Color8Bit`` (``string[]`` of ``"#RRGGBB"`` hex strings)
* ``WPIStruct`` objects (``struct:<Type>[]``)

2D Sequences (``byte[][]`` & Nested Arrays)
-------------------------------------------

Nested ``list``/``tuple`` values (2D arrays of primitives, enums, colors, or structs) and ``list[bytes]`` (``byte[][]``) are stored using AdvantageScope-compatible subkeys:

* ``<key>/length`` stores the row count.
* ``<key>/0``, ``<key>/1``, ... store each row, preserving typed empty rows when sibling rows are non-empty.

Read 2D values back from a :class:`~pykit.logtable.LogTable` with ``table.get_2d(key, elem_type, default)``.

WPILib Structs (``WPIStruct``)
------------------------------

Any WPILib geometry/kinematics struct (such as ``Pose2d``, ``Pose3d``, ``SwerveModuleState``, or custom ``@wpistruct.dataclass`` types) and 1D/2D sequences of structs are logged natively using WPILib struct serialization. PyKit automatically publishes schema definitions under ``/.schema/struct:...``.

Colors & Enums
--------------

* **Colors:** ``wpiutil.Color`` and ``wpiutil.Color8Bit`` (and 1D/2D sequences of them) serialize as ``"#RRGGBB"`` hex strings and can be read back with ``table.get_color(...)`` / ``table.get_color8bit(...)``.
* **Enums:** Python ``enum.Enum`` subclasses and WPILib pybind11 enums (such as ``hal.RobotMode``) serialize using each member's ``.name`` string so logs stay human-readable and version-stable.

``TelemetryLoggable`` Widgets (``Mechanism2d`` & ``Field2d``)
-------------------------------------------------------------

Objects implementing ``TelemetryLoggable``—including standard ``wpilib.Mechanism2d`` and ``wpilib.Field2d`` (as well as custom Python ``TelemetryLoggable`` subclasses)—are bridged automatically into subtables containing ``.type``, child values, ``unit`` metadata, and ``/.schema/`` entries.

.. note::

   Unlike AdvantageKit (Java), PyKit logs standard ``wpilib.Mechanism2d`` directly; there is no separate ``LoggedMechanism2d`` wrapper class.

Zero-Argument Output Callables
------------------------------

When recording outputs with :meth:`~pykit.logger.Logger.record_output` or callable non-method attributes decorated with ``@autolog_output``, you may supply a zero-argument callable (such as ``lambda: self.target_pose``). PyKit evaluates the callable each cycle on the main loop.

Metadata Units
--------------

Both :meth:`~pykit.logger.Logger.record_output` and ``@autolog_output`` accept an optional ``unit`` string (for example ``unit="meters"`` or ``unit="radians"``). Pass ``unit="json"`` when logging JSON-encoded strings so AdvantageScope interprets them as JSON entries.
