import math

import ntcore

from pykit.logtable import LogTable
from pykit.logvalue import LogValue
from pykit.networktables.nt4publisher import NT4Publisher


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


def test_nt4_publisher_syncs_late_metadata_when_value_unchanged():
    inst = ntcore.NetworkTableInstance.get_default()
    inst.start_local()

    pub = NT4Publisher(act_like_akit=True)
    t1 = LogTable(1_000_000_000, "/")
    t1.put("MetaField", 1.0)
    pub.put_table(t1)

    t2 = LogTable(2_000_000_000, "/")
    t2.put("MetaField", 1.0)
    t2.data["/MetaField"] = t1.data["/MetaField"]
    t2.set_metadata("MetaField", "detail", "Updated description")
    pub.put_table(t2)

    topic = inst.get_topic("/AdvantageKit/MetaField")
    assert topic.get_properties().get("detail") == "Updated description"
