import math

import ntcore
import pytest
import tunables
from wpimath import PIDController, Pose2d, Rotation2d, Translation2d
from wpiutil import wpistruct

from pykit.loggedtunablebackend import LoggedTunableBackend, normalize_nt_prefix
from pykit.logger import Logger
from pykit.logtable import LogTable


@pytest.fixture(autouse=True)
def _clean_tunables():
    Logger.end()
    Logger.reset()
    tunables.TunableRegistry.reset()
    yield
    Logger.end()
    Logger.reset()
    tunables.TunableRegistry.reset()


def test_primitives_and_arrays_live_and_replay():
    nt_inst = ntcore.NetworkTableInstance.create()
    try:
        live_backend = LoggedTunableBackend(nt_inst, "/Tunables")
        live_backend.register()
        live_backend.start(False)

        live_double = tunables.add_double("doubleVal", 1.0)
        live_bool = tunables.add_boolean("boolVal", False)
        live_int = tunables.add_int("intVal", 1)
        live_long = tunables.add_long("longVal", 10)
        live_float = tunables.add_float("floatVal", 0.5)
        live_str = tunables.add("strVal", "init")
        live_double_arr = tunables.add("doubleArr", [1.0], element_type=float)
        live_int_arr = tunables.add("intArr", [1], element_type=int)
        live_bool_arr = tunables.add("boolArr", [False], element_type=bool)
        live_str_arr = tunables.add("strArr", ["a"], element_type=str)
        live_raw = tunables.add("rawVal", b"\x01")

        pub_double = nt_inst.get_double_topic("/Tunables/doubleVal").publish()
        pub_bool = nt_inst.get_boolean_topic("/Tunables/boolVal").publish()
        pub_int = nt_inst.get_integer_topic("/Tunables/intVal").publish()
        pub_long = nt_inst.get_integer_topic("/Tunables/longVal").publish()
        pub_float = nt_inst.get_float_topic("/Tunables/floatVal").publish()
        pub_str = nt_inst.get_string_topic("/Tunables/strVal").publish()
        pub_double_arr = nt_inst.get_double_array_topic("/Tunables/doubleArr").publish()
        pub_int_arr = nt_inst.get_integer_array_topic("/Tunables/intArr").publish()
        pub_bool_arr = nt_inst.get_boolean_array_topic("/Tunables/boolArr").publish()
        pub_str_arr = nt_inst.get_string_array_topic("/Tunables/strArr").publish()
        pub_raw = nt_inst.get_raw_topic("/Tunables/rawVal").publish("raw")

        pub_double.set(3.5)
        pub_bool.set(True)
        pub_int.set(42)
        pub_long.set(123_456_789_012)
        pub_float.set(2.25)
        pub_str.set("tuned")
        pub_double_arr.set([2.0, 4.0])
        pub_int_arr.set([7, 8, 9])
        pub_bool_arr.set([True, False])
        pub_str_arr.set(["x", "y"])
        pub_raw.set(b"\x09\x08\x07")
        nt_inst.flush_local()

        cycle1 = LogTable(1_000_000_000, "/")
        live_backend.update_inputs(
            cycle1.get_subtable(LoggedTunableBackend.LOG_TABLE_NAME)
        )

        assert live_double.get() == 3.5
        assert live_bool.get() is True
        assert live_int.get() == 42
        assert live_long.get() == 123_456_789_012
        assert math.isclose(live_float.get(), 2.25)
        assert live_str.get() == "tuned"
        assert live_double_arr.get() == [2.0, 4.0]
        assert live_int_arr.get() == [7, 8, 9]
        assert live_bool_arr.get() == [True, False]
        assert live_str_arr.get() == ["x", "y"]
        assert live_raw.get() == b"\x09\x08\x07"
        live_backend.close()

        # Replay phase
        tunables.TunableRegistry.reset()
        replay_backend = LoggedTunableBackend(nt_inst, "/Tunables")
        replay_backend.register()
        replay_backend.start(True)

        rep_double = tunables.add_double("doubleVal", 1.0)
        rep_bool = tunables.add_boolean("boolVal", False)
        rep_int = tunables.add_int("intVal", 1)
        rep_long = tunables.add_long("longVal", 10)
        rep_float = tunables.add_float("floatVal", 0.5)
        rep_str = tunables.add("strVal", "init")
        rep_double_arr = tunables.add("doubleArr", [1.0], element_type=float)
        rep_int_arr = tunables.add("intArr", [1], element_type=int)
        rep_bool_arr = tunables.add("boolArr", [False], element_type=bool)
        rep_str_arr = tunables.add("strArr", ["a"], element_type=str)
        rep_raw = tunables.add("rawVal", b"\x01")

        replay_backend.update_inputs(
            cycle1.get_subtable(LoggedTunableBackend.LOG_TABLE_NAME)
        )

        assert rep_double.get() == 3.5
        assert rep_bool.get() is True
        assert rep_int.get() == 42
        assert rep_long.get() == 123_456_789_012
        assert math.isclose(rep_float.get(), 2.25)
        assert rep_str.get() == "tuned"
        assert rep_double_arr.get() == [2.0, 4.0]
        assert rep_int_arr.get() == [7, 8, 9]
        assert rep_bool_arr.get() == [True, False]
        assert rep_str_arr.get() == ["x", "y"]
        assert rep_raw.get() == b"\x09\x08\x07"
        replay_backend.close()
    finally:
        ntcore.NetworkTableInstance.destroy(nt_inst)


def test_struct_and_struct_array_live_and_replay():
    nt_inst = ntcore.NetworkTableInstance.create()
    try:
        live_backend = LoggedTunableBackend(nt_inst, "/Tunables")
        live_backend.register()
        live_backend.start(False)

        live_struct = tunables.add("pose", Pose2d())
        live_struct_arr = tunables.add("translations", [], element_type=Translation2d)

        target_pose = Pose2d(1.5, 2.5, Rotation2d.from_degrees(90.0))
        target_translations = [Translation2d(1.0, 2.0), Translation2d(3.0, 4.0)]

        pub_pose = nt_inst.get_raw_topic("/Tunables/pose").publish(
            "struct:" + wpistruct.get_type_name(Pose2d)
        )
        pub_trans = nt_inst.get_raw_topic("/Tunables/translations").publish(
            "struct:" + wpistruct.get_type_name(Translation2d) + "[]"
        )
        pub_pose.set(wpistruct.pack(target_pose))
        pub_trans.set(wpistruct.pack_array(target_translations))
        nt_inst.flush_local()

        cycle1 = LogTable(1_000_000_000, "/")
        live_backend.update_inputs(
            cycle1.get_subtable(LoggedTunableBackend.LOG_TABLE_NAME)
        )

        assert live_struct.get() == target_pose
        assert live_struct_arr.get() == target_translations
        assert "/.schema/struct:Pose2d" in cycle1.data
        live_backend.close()

        # Replay
        tunables.TunableRegistry.reset()
        replay_backend = LoggedTunableBackend(nt_inst, "/Tunables")
        replay_backend.register()
        replay_backend.start(True)

        rep_struct = tunables.add("pose", Pose2d())
        rep_struct_arr = tunables.add("translations", [], element_type=Translation2d)

        replay_backend.update_inputs(
            cycle1.get_subtable(LoggedTunableBackend.LOG_TABLE_NAME)
        )

        assert rep_struct.get() == target_pose
        assert rep_struct_arr.get() == target_translations
        replay_backend.close()
    finally:
        ntcore.NetworkTableInstance.destroy(nt_inst)


def test_coalescing_and_canonical_order():
    nt_inst = ntcore.NetworkTableInstance.create()
    try:
        live_backend = LoggedTunableBackend(nt_inst, "/Tunables")
        live_backend.register()
        live_backend.start(False)

        z = tunables.add_double("z", 0.0)
        a = tunables.add_double("a", 0.0)

        pub_z = nt_inst.get_double_topic("/Tunables/z").publish()
        pub_a = nt_inst.get_double_topic("/Tunables/a").publish()
        pub_z.set(1.0)
        pub_z.set(2.0)
        pub_z.set(3.0)
        pub_a.set(10.0)
        nt_inst.flush_local()

        cycle1 = LogTable(1_000_000_000, "/")
        live_backend.update_inputs(
            cycle1.get_subtable(LoggedTunableBackend.LOG_TABLE_NAME)
        )

        assert a.get() == 10.0
        assert z.get() == 3.0
        assert tunables.TunableRegistry.get_tune_revision(a) >= 1
        assert tunables.TunableRegistry.get_tune_revision(z) >= 1
        sub = cycle1.get_subtable(LoggedTunableBackend.LOG_TABLE_NAME)
        assert sub.get_string_array(LoggedTunableBackend.TUNED_PATHS_KEY, []) == [
            "/a",
            "/z",
        ]
        live_backend.close()

        # Replay executes callbacks in exact canonical sorted order: /a before /z.
        tunables.TunableRegistry.reset()
        replay_backend = LoggedTunableBackend(nt_inst, "/Tunables")
        replay_backend.register()
        replay_backend.start(True)

        replay_order: list[str] = []
        rep_z = tunables.add_double(
            "z", 0.0, on_tune=lambda _v: replay_order.append("z")
        )
        rep_a = tunables.add_double(
            "a", 0.0, on_tune=lambda _v: replay_order.append("a")
        )

        replay_backend.update_inputs(
            cycle1.get_subtable(LoggedTunableBackend.LOG_TABLE_NAME)
        )

        assert replay_order == ["a", "z"]
        assert rep_a.get() == 10.0
        assert rep_z.get() == 3.0
        assert tunables.TunableRegistry.get_tune_revision(rep_a) == 1
        assert tunables.TunableRegistry.get_tune_revision(rep_z) == 1
        replay_backend.close()
    finally:
        ntcore.NetworkTableInstance.destroy(nt_inst)


def test_same_value_consecutive_tunes_and_local_mutation_preserved():
    nt_inst = ntcore.NetworkTableInstance.create()
    try:
        live_backend = LoggedTunableBackend(nt_inst, "/Tunables")
        live_backend.register()
        live_backend.start(False)

        live_hits = 0

        def _hit(_v: bool) -> None:
            nonlocal live_hits
            live_hits += 1

        live_cmd = tunables.add_boolean("cmd/running", False, on_tune=_hit)

        pub = nt_inst.get_boolean_topic("/Tunables/cmd/running").publish()
        # Cycle 1: remote tunes to True
        pub.set(True)
        nt_inst.flush_local()
        cycle1 = LogTable(1_000_000_000, "/")
        live_backend.update_inputs(
            cycle1.get_subtable(LoggedTunableBackend.LOG_TABLE_NAME)
        )
        assert live_hits == 1
        assert live_cmd.get() is True

        # Cycle 2: local code sets False and pushes to NT; no remote tune
        live_cmd.set(False)
        tunables.TunableRegistry.update()
        nt_inst.flush_local()
        cycle2 = LogTable.clone(cycle1)
        cycle2.set_timestamp(2_000_000_000)
        live_backend.update_inputs(
            cycle2.get_subtable(LoggedTunableBackend.LOG_TABLE_NAME)
        )
        assert live_hits == 1
        assert not (
            cycle2.get_subtable(LoggedTunableBackend.LOG_TABLE_NAME).get_string_array(
                LoggedTunableBackend.TUNED_PATHS_KEY, []
            )
        )

        # Cycle 3: remote tunes to True AGAIN
        pub.set(True)
        nt_inst.flush_local()
        cycle3 = LogTable.clone(cycle2)
        cycle3.set_timestamp(3_000_000_000)
        live_backend.update_inputs(
            cycle3.get_subtable(LoggedTunableBackend.LOG_TABLE_NAME)
        )
        assert live_hits == 2
        assert live_cmd.get() is True
        live_backend.close()

        # Replay all 3 cycles
        tunables.TunableRegistry.reset()
        replay_backend = LoggedTunableBackend(nt_inst, "/Tunables")
        replay_backend.register()
        replay_backend.start(True)

        rep_hits = 0

        def _rep_hit(_v: bool) -> None:
            nonlocal rep_hits
            rep_hits += 1

        rep_cmd = tunables.add_boolean("cmd/running", False, on_tune=_rep_hit)

        replay_backend.update_inputs(
            cycle1.get_subtable(LoggedTunableBackend.LOG_TABLE_NAME)
        )
        assert rep_hits == 1
        assert rep_cmd.get() is True

        # Local mutation during cycle 2 must NOT be overwritten
        rep_cmd.set(False)
        replay_backend.update_inputs(
            cycle2.get_subtable(LoggedTunableBackend.LOG_TABLE_NAME)
        )
        assert rep_hits == 1
        assert rep_cmd.get() is False

        # Cycle 3 re-triggers with same value
        replay_backend.update_inputs(
            cycle3.get_subtable(LoggedTunableBackend.LOG_TABLE_NAME)
        )
        assert rep_hits == 2
        assert rep_cmd.get() is True
        assert tunables.TunableRegistry.get_tune_revision(rep_cmd) == 2
        replay_backend.close()
    finally:
        ntcore.NetworkTableInstance.destroy(nt_inst)


def test_selectable_prestart_registration_and_robust_initial_value():
    nt_inst = ntcore.NetworkTableInstance.create()
    try:
        # Pre-populate NT before backend starts
        pre_pub = nt_inst.get_string_topic("/Tunables/Auto/selected/tune").publish()
        pre_pub.set("Auto B")
        nt_inst.flush_local()

        live_backend = LoggedTunableBackend(nt_inst, "/Tunables")
        live_backend.register()

        live_chooser: tunables.Selectable[int] = tunables.Selectable()
        live_chooser.add_default("Auto A", 1)
        live_chooser.add("Auto B", 2)
        live_events: list[str] = []
        live_chooser.on_change(lambda name, val: live_events.append(f"{name}:{val}"))
        tunables.publish("Auto", live_chooser)

        # Must NOT have read NT synchronously inside publish()
        assert live_chooser.get_selected_name() == "Auto A"
        assert not live_events

        live_backend.start(False)
        cycle0 = LogTable(1_000_000_000, "/")
        live_backend.update_inputs(
            cycle0.get_subtable(LoggedTunableBackend.LOG_TABLE_NAME)
        )
        tunables.TunableRegistry.update()

        assert live_chooser.get_selected_name() == "Auto B"
        assert live_chooser.get_selected() == 2
        assert live_events == ["Auto B:2"]
        pre_pub.close()
        live_backend.close()

        # Replay ignores decoy NT topic and restores log value
        decoy_pub = nt_inst.get_string_topic("/Tunables/Auto/selected/tune").publish()
        decoy_pub.set("Auto A")
        nt_inst.flush_local()

        tunables.TunableRegistry.reset()
        replay_backend = LoggedTunableBackend(nt_inst, "/Tunables")
        replay_backend.register()

        rep_chooser: tunables.Selectable[int] = tunables.Selectable()
        rep_chooser.add_default("Auto A", 1)
        rep_chooser.add("Auto B", 2)
        rep_events: list[str] = []
        rep_chooser.on_change(lambda name, val: rep_events.append(f"{name}:{val}"))
        tunables.publish("Auto", rep_chooser)

        replay_backend.start(True)
        replay_backend.update_inputs(
            cycle0.get_subtable(LoggedTunableBackend.LOG_TABLE_NAME)
        )
        tunables.TunableRegistry.update()

        assert rep_chooser.get_selected_name() == "Auto B"
        assert rep_chooser.get_selected() == 2
        assert rep_events == ["Auto B:2"]
        decoy_pub.close()
        replay_backend.close()
    finally:
        ntcore.NetworkTableInstance.destroy(nt_inst)


def test_pid_controller_and_complex_update_in_replay():
    nt_inst = ntcore.NetworkTableInstance.create()
    try:
        live_backend = LoggedTunableBackend(nt_inst, "/Tunables")
        live_backend.register()
        live_backend.start(False)

        live_pid = PIDController(1.0, 0.0, 0.0)
        tunables.publish("pid", live_pid)

        pub_p = nt_inst.get_double_topic("/Tunables/pid/p").publish()
        pub_d = nt_inst.get_double_topic("/Tunables/pid/d").publish()
        pub_p.set(4.2)
        pub_d.set(0.15)
        nt_inst.flush_local()

        cycle1 = LogTable(1_000_000_000, "/")
        live_backend.update_inputs(
            cycle1.get_subtable(LoggedTunableBackend.LOG_TABLE_NAME)
        )
        assert live_pid.get_p() == 4.2
        assert live_pid.get_d() == 0.15
        live_backend.close()

        # Replay
        tunables.TunableRegistry.reset()
        replay_backend = LoggedTunableBackend(nt_inst, "/Tunables")
        replay_backend.register()
        replay_backend.start(True)

        rep_pid = PIDController(1.0, 0.0, 0.0)
        tunables.publish("pid", rep_pid)

        complex_updates = 0

        class CountingComplex(tunables.ComplexTunable):
            def publish_tunable(self, table: tunables.TunableTable) -> None:
                pass

            def update_tunable(self) -> None:
                nonlocal complex_updates
                complex_updates += 1

        tunables.publish("customComplex", CountingComplex())

        replay_backend.update_inputs(
            cycle1.get_subtable(LoggedTunableBackend.LOG_TABLE_NAME)
        )
        tunables.TunableRegistry.update()

        assert rep_pid.get_p() == 4.2
        assert rep_pid.get_d() == 0.15
        assert complex_updates >= 1
        replay_backend.close()
    finally:
        ntcore.NetworkTableInstance.destroy(nt_inst)


def test_custom_nt_prefix_configured_before_start():
    assert normalize_nt_prefix("/Tunables") == "/Tunables"
    assert normalize_nt_prefix("Tunables/") == "/Tunables"
    assert normalize_nt_prefix("//Custom//Sub//") == "/Custom/Sub"
    assert normalize_nt_prefix("") == ""
    assert normalize_nt_prefix("/") == ""
    assert normalize_nt_prefix(None) == ""

    nt_inst = ntcore.NetworkTableInstance.create()
    try:
        live_backend = LoggedTunableBackend(nt_inst, "/Tunables")
        live_backend.register()

        live_val = tunables.add_double("gain", 1.0)
        live_pid = PIDController(0.5, 0.0, 0.0)
        tunables.publish("pid", live_pid)

        live_backend.set_nt_prefix("CustomTuning/")
        live_backend.start(False)
        live_backend.set_nt_prefix("/IgnoredAfterStart")

        sub_val = nt_inst.get_double_topic("/CustomTuning/gain").subscribe(0.0)
        sub_type = nt_inst.get_string_topic("/CustomTuning/pid/.type").subscribe("")
        sub_default = nt_inst.get_double_topic("/Tunables/gain").subscribe(-1.0)
        assert sub_val.get() == 1.0
        assert sub_type.get() == "PIDController"
        assert sub_default.get() == -1.0

        pub_val = nt_inst.get_double_topic("/CustomTuning/gain").publish()
        pub_p = nt_inst.get_double_topic("/CustomTuning/pid/p").publish()
        pub_val.set(2.5)
        pub_p.set(3.0)
        nt_inst.flush_local()

        cycle1 = LogTable(1_000_000_000, "/")
        live_backend.update_inputs(
            cycle1.get_subtable(LoggedTunableBackend.LOG_TABLE_NAME)
        )
        assert live_val.get() == 2.5
        assert live_pid.get_p() == 3.0
        live_backend.close()

        # Replay works regardless of NT prefix because TunableInputs logs normalized paths
        tunables.TunableRegistry.reset()
        replay_backend = LoggedTunableBackend(nt_inst, "/DifferentPrefix")
        replay_backend.register()
        replay_backend.start(True)

        rep_val = tunables.add_double("gain", 1.0)
        rep_pid = PIDController(0.5, 0.0, 0.0)
        tunables.publish("pid", rep_pid)

        replay_backend.update_inputs(
            cycle1.get_subtable(LoggedTunableBackend.LOG_TABLE_NAME)
        )
        assert rep_val.get() == 2.5
        assert rep_pid.get_p() == 3.0
        replay_backend.close()
    finally:
        ntcore.NetworkTableInstance.destroy(nt_inst)


def test_logger_set_tunable_prefix_and_metrics():
    Logger.AdvancedHooks.disable_robot_base_check()
    Logger.set_tunable_prefix("/Custom")
    assert Logger.tunable_prefix == "/Custom"

    Logger.start()
    Logger.set_tunable_prefix("/IgnoredWhileRunning")
    assert Logger.tunable_prefix == "/Custom"
    assert "/RealOutputs/Logger/TunableInputsMS" in Logger.entry.data
    Logger.end()


def test_tunable_table_empty_struct_array_on_tune_and_immutable_tune_guard():
    nt_inst = ntcore.NetworkTableInstance.create()
    try:
        live_backend = LoggedTunableBackend(nt_inst, "/Tunables")
        live_backend.register()

        sub = tunables.get_table("Sub")
        live_gain = sub.add_double("gain", 1.0)
        live_imm = sub.add_double("imm", 2.0, robust=True, mutable=False)
        live_pts = sub.add(
            "pts",
            [Translation2d(1.0, 2.0)],
            element_type=Translation2d,
        )
        assert live_gain.get() == 1.0
        assert live_imm.get() == 2.0

        live_backend.start(False)

        # Immutable robust tunable must ignore /tune writes
        pub_imm_tune = nt_inst.get_double_topic("/Tunables/Sub/imm/tune").publish()
        pub_imm_tune.set(99.0)
        pub_pts = nt_inst.get_raw_topic("/Tunables/Sub/pts").publish(
            "struct:" + wpistruct.get_type_name(Translation2d) + "[]"
        )
        pub_pts.set(b"")
        nt_inst.flush_local()

        cycle1 = LogTable(1_000_000_000, "/")
        live_backend.update_inputs(
            cycle1.get_subtable(LoggedTunableBackend.LOG_TABLE_NAME)
        )
        assert live_imm.get() == 2.0
        assert live_pts.get() == []
        tuned = cycle1.get_subtable(
            LoggedTunableBackend.LOG_TABLE_NAME
        ).get_string_array(LoggedTunableBackend.TUNED_PATHS_KEY, [])
        assert "/Sub/imm" not in tuned
        assert "/Sub/pts" in tuned
        live_backend.close()

        # Replay empty struct array via TunableTable must clear and fire on_tune
        tunables.TunableRegistry.reset()
        replay_backend = LoggedTunableBackend(nt_inst, "/Tunables")
        replay_backend.register()
        replay_backend.start(True)

        hits: list[object] = []
        rep_sub = tunables.get_table("Sub")
        rep_pts = rep_sub.add(
            "pts",
            [Translation2d(1.0, 2.0)],
            element_type=Translation2d,
            on_tune=hits.append,
        )
        replay_backend.update_inputs(
            cycle1.get_subtable(LoggedTunableBackend.LOG_TABLE_NAME)
        )
        assert rep_pts.get() == []
        assert hits == [[]]
        replay_backend.close()
    finally:
        ntcore.NetworkTableInstance.destroy(nt_inst)
