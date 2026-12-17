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
