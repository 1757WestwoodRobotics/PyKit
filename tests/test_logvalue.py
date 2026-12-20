from enum import Enum, IntEnum

import pytest
from wpiutil import Color, Color8Bit

from pykit.logvalue import LogValue


class _SampleState(Enum):
    IDLE = 0
    ACTIVE = 1


class _SamplePriority(IntEnum):
    LOW = 1
    HIGH = 2


def test_logvalue_construction_and_types():
    v1 = LogValue(123)
    assert v1.log_type == LogValue.LoggableType.INTEGER
    assert v1.value == 123

    v2 = LogValue(45.67)
    assert v2.log_type == LogValue.LoggableType.DOUBLE
    assert v2.value == 45.67

    v3 = LogValue(True)
    assert v3.log_type == LogValue.LoggableType.BOOLEAN
    assert v3.value is True

    v4 = LogValue("hello")
    assert v4.log_type == LogValue.LoggableType.STRING
    assert v4.value == "hello"

    v5 = LogValue(b"rawbytes")
    assert v5.log_type == LogValue.LoggableType.RAW
    assert v5.value == b"rawbytes"

    v6 = LogValue([1, 2, 3])
    assert v6.log_type == LogValue.LoggableType.INTEGER_ARRAY
    assert v6.value == [1, 2, 3]

    v7 = LogValue([1.1, 2.2])
    assert v7.log_type == LogValue.LoggableType.DOUBLE_ARRAY
    assert v7.value == [1.1, 2.2]

    v8 = LogValue([True, False])
    assert v8.log_type == LogValue.LoggableType.BOOLEAN_ARRAY
    assert v8.value == [True, False]

    v9 = LogValue(["a", "b"])
    assert v9.log_type == LogValue.LoggableType.STRING_ARRAY
    assert v9.value == ["a", "b"]


def test_logvalue_wpilog_and_nt4_type_strings():
    v_int = LogValue.with_type(LogValue.LoggableType.INTEGER, 42)
    assert v_int.get_wpilog_type() == "int64"
    assert v_int.get_nt4_type() == "int"

    v_dbl = LogValue.with_type(LogValue.LoggableType.DOUBLE, 3.14)
    assert v_dbl.get_wpilog_type() == "double"
    assert v_dbl.get_nt4_type() == "double"

    v_bool = LogValue.with_type(LogValue.LoggableType.BOOLEAN, False)
    assert v_bool.get_wpilog_type() == "boolean"
    assert v_bool.get_nt4_type() == "boolean"

    v_str = LogValue.with_type(LogValue.LoggableType.STRING, "test")
    assert v_str.get_wpilog_type() == "string"
    assert v_str.get_nt4_type() == "string"

    v_json = LogValue('{"ok":true}', type_str="json")
    assert v_json.get_wpilog_type() == "json"
    assert v_json.get_nt4_type() == "json"

    v_custom = LogValue.with_type(
        LogValue.LoggableType.RAW, b"\x00\x01", type_str="MyStruct"
    )
    assert v_custom.get_wpilog_type() == "MyStruct"
    assert v_custom.get_nt4_type() == "MyStruct"
    assert (
        LogValue.LoggableType.from_wpilog_type("int64") == LogValue.LoggableType.INTEGER
    )
    assert LogValue.LoggableType.from_nt4_type("int") == LogValue.LoggableType.INTEGER
    assert LogValue.with_type(LogValue.LoggableType.INTEGER, 42) == v_int


def test_logvalue_color_types():
    c = Color(0.5, 0.25, 0.75)
    c8 = Color8Bit(10, 20, 30)
    assert LogValue(c).value == c.hex_string()
    assert LogValue(c8).value == c8.hex_string()
    assert LogValue([c, c8]).log_type == LogValue.LoggableType.STRING_ARRAY
    assert LogValue([c, c8]).value == [c.hex_string(), c8.hex_string()]


def test_logvalue_extended_types():
    v_ba = LogValue(bytearray(b"\x01\x02"))
    assert v_ba.log_type == LogValue.LoggableType.RAW
    assert v_ba.value == b"\x01\x02"

    v_mv = LogValue(memoryview(b"\x03\x04"))
    assert v_mv.log_type == LogValue.LoggableType.RAW
    assert v_mv.value == b"\x03\x04"

    v_enum = LogValue(_SampleState.ACTIVE)
    assert v_enum.log_type == LogValue.LoggableType.STRING
    assert v_enum.value == "ACTIVE"

    v_enums = LogValue((_SampleState.IDLE, _SampleState.ACTIVE))
    assert v_enums.log_type == LogValue.LoggableType.STRING_ARRAY
    assert v_enums.value == ["IDLE", "ACTIVE"]

    v_mixed = LogValue([1, 2.5])
    assert v_mixed.log_type == LogValue.LoggableType.DOUBLE_ARRAY
    assert v_mixed.value == [1.0, 2.5]

    with pytest.raises(TypeError):
        LogValue([True, 1])


def test_logvalue_int_enum_list():
    v_int_enums = LogValue([_SamplePriority.LOW, _SamplePriority.HIGH])
    assert v_int_enums.log_type == LogValue.LoggableType.STRING_ARRAY
    assert v_int_enums.value == ["LOW", "HIGH"]


def test_logvalue_copies_input_list():
    samples = [1.0, 2.0]
    v_list = LogValue(samples)
    samples[0] = 99.0
    assert v_list.value == [1.0, 2.0]


def test_logvalue_with_type_normalizes_raw_bytes():
    v_ba = LogValue.with_type(LogValue.LoggableType.RAW, bytearray(b"\x01\x02"))
    assert isinstance(v_ba.value, bytes)
    assert v_ba.value == b"\x01\x02"

    v_mv = LogValue.with_type(LogValue.LoggableType.RAW, memoryview(b"\x03\x04"))
    assert isinstance(v_mv.value, bytes)
    assert v_mv.value == b"\x03\x04"
