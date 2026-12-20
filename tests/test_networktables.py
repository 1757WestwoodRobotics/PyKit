import math

import ntcore
import tunables

from pykit.logger import Logger
from pykit.logtable import LogTable
from pykit.logvalue import LogValue
from pykit.networktables.loggednetworkboolean import LoggedNetworkBoolean
from pykit.networktables.loggednetworkchooser import LoggedNetworkChooser
from pykit.networktables.loggednetworknumber import LoggedNetworkNumber
from pykit.networktables.loggednetworkstring import LoggedNetworkString
from pykit.networktables.nt4publisher import NT4Publisher


def _install_mock_logger(monkeypatch, is_replay: bool = False):
    registered = []
    processed = []
    monkeypatch.setattr(
        Logger,
        "register_dashboard_input",
        classmethod(lambda _cls, inp: registered.append(inp)),
    )
    monkeypatch.setattr(Logger, "is_replay", classmethod(lambda _cls: is_replay))
    monkeypatch.setattr(
        Logger,
        "process_inputs",
        classmethod(lambda _cls, prefix, inputs: processed.append((prefix, inputs))),
    )
    return registered, processed


def test_nt4_publisher_properties_and_types():
    inst = ntcore.NetworkTableInstance.get_default()
    inst.start_local()

    pub = NT4Publisher(act_like_akit=True)
    table = LogTable(1_000_000_000, "/")
    table.put("Drive/Speed", 3.5, unit="m/s")
    table.put_value(
        "SkippedChild",
        LogValue.with_type(LogValue.LoggableType.RAW, b"\x01", type_str="log:child"),
    )
    pub.put_table(table)

    ts_topic = inst.get_topic("/AdvantageKit/Timestamp")
    assert ts_topic.get_properties().get("unit") == "nanoseconds"
    assert ts_topic.get_properties().get("mutable") is False

    speed_topic = inst.get_topic("/AdvantageKit/Drive/Speed")
    assert speed_topic.get_properties().get("unit") == "m/s"
    assert speed_topic.get_properties().get("mutable") is False
    assert (
        inst.get_double_topic("/AdvantageKit/Drive/Speed").subscribe(0.0).get() == 3.5
    )
    assert not inst.get_topic("/AdvantageKit/SkippedChild").exists()


def test_logged_network_chooser_with_selectable(monkeypatch):
    inst = ntcore.NetworkTableInstance.get_default()
    inst.start_local()
    registered, processed = _install_mock_logger(monkeypatch, is_replay=False)

    sel = tunables.Selectable()
    sel.add_default("Stay", 0)
    sel.add("Score", 1)

    chooser = LoggedNetworkChooser("/AutoChooser", selectable=sel)
    assert chooser in registered
    assert chooser.get() == 0

    changes = []
    chooser.on_change(changes.append)

    tune_pub = inst.get_string_topic("/AutoChooser/selected/tune").publish()
    tune_pub.set("Score")
    chooser.periodic()

    assert chooser.get_selected() == 1
    assert changes == [1]
    assert len(processed) >= 1
    assert (
        inst.get_string_topic("/AutoChooser/.type").subscribe("").get() == "Selectable"
    )
    assert (
        inst.get_string_topic("/AutoChooser/selected/value").subscribe("").get()
        == "Score"
    )


def test_logged_network_primitives(monkeypatch):
    inst = ntcore.NetworkTableInstance.get_default()
    inst.start_local()
    _install_mock_logger(monkeypatch, is_replay=False)

    b = LoggedNetworkBoolean("/Test/Flag", True)
    n = LoggedNetworkNumber("/Test/Num", 2.5)
    s = LoggedNetworkString("/Test/Text", "init")

    assert b.get() is True
    assert n.get() == 2.5
    assert s.get() == "init"

    b.set(False)
    n.set(9.0)
    s.set("updated")
    b.periodic()
    n.periodic()
    s.periodic()

    assert b.value is False
    assert n.value == 9.0
    assert s.value == "updated"


def test_nt4_publisher_detects_in_place_list_mutation():
    inst = ntcore.NetworkTableInstance.get_default()
    inst.start_local()

    pub = NT4Publisher(act_like_akit=True)
    sub = inst.get_double_array_topic("/AdvantageKit/Speeds").subscribe([])

    speeds = [1.0, 2.0]
    t1 = LogTable(1_000_000_000, "/")
    t1.put("Speeds", speeds)
    pub.put_table(t1)
    assert sub.get() == [1.0, 2.0]

    speeds[0] = 5.0
    t2 = LogTable(2_000_000_000, "/")
    t2.put("Speeds", speeds)
    pub.put_table(t2)
    assert sub.get() == [5.0, 2.0]


def test_nt4_publisher_nan_and_type_change(capsys):
    inst = ntcore.NetworkTableInstance.get_default()
    inst.start_local()

    pub = NT4Publisher(act_like_akit=True)
    nan_sub = inst.get_double_topic("/AdvantageKit/NaNVal").subscribe(0.0)
    nan_arr_sub = inst.get_double_array_topic("/AdvantageKit/NaNArr").subscribe([])
    flag_sub = inst.get_integer_topic("/AdvantageKit/FlagOrInt").subscribe(-1)

    t1 = LogTable(1_000_000_000, "/")
    t1.put("NaNVal", float("nan"))
    t1.put("NaNArr", [1.0, float("nan")])
    t1.put("FlagOrInt", 0)
    pub.put_table(t1)

    assert len(nan_sub.read_queue()) == 1
    assert len(nan_arr_sub.read_queue()) == 1
    assert flag_sub.get() == 0

    # Repeated NaN should not re-publish; 0 -> False is a type change and must be skipped
    t2 = LogTable(2_000_000_000, "/")
    t2.put("NaNVal", float("nan"))
    t2.put("NaNArr", [1.0, float("nan")])
    t2.put("FlagOrInt", False)
    pub.put_table(t2)

    assert not nan_sub.read_queue()
    assert not nan_arr_sub.read_queue()
    assert flag_sub.get() == 0
    captured = capsys.readouterr()
    assert "Type of /FlagOrInt changed" in captured.out

    # Changing NaN to a real number should publish
    t3 = LogTable(3_000_000_000, "/")
    t3.put("NaNVal", 2.5)
    pub.put_table(t3)
    assert math.isclose(nan_sub.get(), 2.5)


def test_logged_network_chooser_remove_clear_and_replay(monkeypatch):
    inst = ntcore.NetworkTableInstance.get_default()
    inst.start_local()
    _install_mock_logger(monkeypatch, is_replay=False)

    chooser = LoggedNetworkChooser("/ReplayChooser")
    chooser.add_default("Stay", 10)
    chooser.add("Left", 20)
    chooser.add("Right", 30)

    options_sub = inst.get_string_array_topic("/ReplayChooser/options").subscribe([])
    default_sub = inst.get_string_topic("/ReplayChooser/default").subscribe("")

    chooser.remove("Left")
    assert options_sub.get() == ["Stay", "Right"]
    assert chooser.get() == 10

    # Removing the default option clears default
    chooser.remove("Stay")
    assert options_sub.get() == ["Right"]
    assert default_sub.get() == ""

    chooser.clear()
    assert not options_sub.get()
    assert default_sub.get() == ""
    assert chooser.get() is None

    # Replay mode: from_log + on_change
    chooser.add_default("Stay", 10)
    chooser.add("Score", 20)
    replay_table = LogTable(1_000_000_000, "/")
    replay_table.put("NetworkInputs/ReplayChooser", "Score")

    monkeypatch.setattr(Logger, "is_replay", classmethod(lambda _cls: True))
    monkeypatch.setattr(
        Logger,
        "process_inputs",
        classmethod(lambda _cls, prefix, inputs: inputs.from_log(replay_table, prefix)),
    )

    changes = []
    chooser.on_change(changes.append)
    chooser.periodic()
    assert chooser.get() == 20
    assert changes == [20]


def test_logged_network_value_init_symmetry_and_typed_from_log(monkeypatch):
    inst = ntcore.NetworkTableInstance.get_default()
    inst.start_local()
    _install_mock_logger(monkeypatch, is_replay=False)

    # Pre-existing NT4 value must not be overwritten by __init__
    pre_pub = inst.get_double_topic("/Test/PreExisting").publish()
    pre_pub.set(42.0)
    pre_num = LoggedNetworkNumber("/Test/PreExisting", 1.0)
    assert pre_num.get() == 42.0
    assert inst.get_double_topic("/Test/PreExisting").subscribe(0.0).get() == 42.0

    # set() and value.setter symmetry
    num_sub = inst.get_double_topic("/Test/SymNum").subscribe(0.0)
    num = LoggedNetworkNumber("/Test/SymNum", 1.5)
    num.set(7.5)
    assert num.value == 7.5
    assert num.get() == 7.5
    assert num_sub.get() == 7.5

    num.value = 9.5
    assert num.get() == 9.5
    assert num_sub.get() == 9.5

    # Typed from_log() ignores mismatched types and falls back to default
    b = LoggedNetworkBoolean("/Test/TypedBool", True)
    s = LoggedNetworkString("/Test/TypedStr", "fallback")
    bad_table = LogTable(1_000_000_000, "/")
    bad_table.put("DashboardInputs/Test/SymNum", "not_a_number")
    bad_table.put("DashboardInputs/Test/TypedBool", 123)
    bad_table.put("DashboardInputs/Test/TypedStr", False)

    num.from_log(bad_table, "DashboardInputs")
    b.from_log(bad_table, "DashboardInputs")
    s.from_log(bad_table, "DashboardInputs")
    assert num.get() == 1.5
    assert b.get() is True
    assert s.get() == "fallback"

    good_table = LogTable(2_000_000_000, "/")
    good_table.put("DashboardInputs/Test/SymNum", 3.25)
    good_table.put("DashboardInputs/Test/TypedBool", False)
    good_table.put("DashboardInputs/Test/TypedStr", "ok")
    num.from_log(good_table, "DashboardInputs")
    b.from_log(good_table, "DashboardInputs")
    s.from_log(good_table, "DashboardInputs")
    assert num.get() == 3.25
    assert b.get() is False
    assert s.get() == "ok"
