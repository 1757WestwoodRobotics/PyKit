import pytest
from pykit.logvalue import LogValue


def test_logvalue_construction_and_types():
    v1 = LogValue(123)
    assert v1.log_type == LogValue.LoggableType.Integer
    assert v1.value == 123

    v2 = LogValue(45.67)
    assert v2.log_type == LogValue.LoggableType.Double
    assert v2.value == 45.67

    v3 = LogValue(True)
    assert v3.log_type == LogValue.LoggableType.Boolean
    assert v3.value is True

    v4 = LogValue("hello")
    assert v4.log_type == LogValue.LoggableType.String
    assert v4.value == "hello"

    v5 = LogValue(b"rawbytes")
    assert v5.log_type == LogValue.LoggableType.Raw
    assert v5.value == b"rawbytes"

    v6 = LogValue([1, 2, 3])
    assert v6.log_type == LogValue.LoggableType.IntegerArray
    assert v6.value == [1, 2, 3]

    v7 = LogValue([1.1, 2.2])
    assert v7.log_type == LogValue.LoggableType.DoubleArray
    assert v7.value == [1.1, 2.2]

    v8 = LogValue([True, False])
    assert v8.log_type == LogValue.LoggableType.BooleanArray
    assert v8.value == [True, False]

    v9 = LogValue(["a", "b"])
    assert v9.log_type == LogValue.LoggableType.StringArray
    assert v9.value == ["a", "b"]


def test_logvalue_wpilog_and_nt4_type_strings():
    v_int = LogValue.withType(LogValue.LoggableType.Integer, 42)
    assert v_int.getWPILOGType() == "int64"
    assert v_int.getNT4Type() == "int"

    v_dbl = LogValue.withType(LogValue.LoggableType.Double, 3.14)
    assert v_dbl.getWPILOGType() == "double"
    assert v_dbl.getNT4Type() == "double"

    v_bool = LogValue.withType(LogValue.LoggableType.Boolean, False)
    assert v_bool.getWPILOGType() == "boolean"
    assert v_bool.getNT4Type() == "boolean"

    v_str = LogValue.withType(LogValue.LoggableType.String, "test")
    assert v_str.getWPILOGType() == "string"
    assert v_str.getNT4Type() == "string"

    v_custom = LogValue.withType(LogValue.LoggableType.Raw, b"\x00\x01", typeStr="MyStruct")
    assert v_custom.getWPILOGType() == "MyStruct"
    assert v_custom.getNT4Type() == "MyStruct"
