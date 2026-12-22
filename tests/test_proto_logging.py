# pylint: disable=no-member
from dataclasses import dataclass

from google.protobuf import descriptor_pb2, descriptor_pool, message_factory
from wpiutil import protobuf as wpiprotobuf

from pykit.autolog import autolog
from pykit.logger import Logger
from pykit.logtable import LogTable
from pykit.logvalue import LogValue


def _make_sample_message_type():
    fdp = descriptor_pb2.FileDescriptorProto()
    fdp.name = "test_sample.proto"
    fdp.package = "pykit.test"
    fdp.syntax = "proto3"
    msg = fdp.message_type.add()
    msg.name = "SampleProtoMsg"
    f1 = msg.field.add()
    f1.name = "label"
    f1.number = 1
    f1.label = descriptor_pb2.FieldDescriptorProto.LABEL_OPTIONAL
    f1.type = descriptor_pb2.FieldDescriptorProto.TYPE_STRING
    f2 = msg.field.add()
    f2.name = "count"
    f2.number = 2
    f2.label = descriptor_pb2.FieldDescriptorProto.LABEL_OPTIONAL
    f2.type = descriptor_pb2.FieldDescriptorProto.TYPE_INT32

    pool = descriptor_pool.Default()
    try:
        file_desc = pool.FindFileByName("test_sample.proto")
    except KeyError:
        file_desc = pool.AddSerializedFile(fdp.SerializeToString())
    return message_factory.GetMessageClass(
        file_desc.message_types_by_name["SampleProtoMsg"]
    )


SampleProtoMsg = _make_sample_message_type()


class SampleItem:
    def __init__(self, label: str = "", count: int = 0) -> None:
        self.label = label
        self.count = count


class SampleItemProto(wpiprotobuf.ProtobufDescriptor[SampleItem, SampleProtoMsg]):  # type: ignore[valid-type]
    message_type = SampleProtoMsg

    @classmethod
    def pack(cls, msg, value: SampleItem) -> None:
        msg.Clear()
        msg.label = value.label
        msg.count = value.count

    @classmethod
    def unpack(cls, msg) -> SampleItem:
        return SampleItem(label=msg.label, count=msg.count)


def test_logtable_wpiproto_roundtrip_and_schema() -> None:
    table = LogTable(0)
    item = SampleItem("arm", 42)
    table.put("Sample", item)

    schema_key = "/.schema/proto:test_sample.proto"
    assert schema_key in table.data
    assert table.data[schema_key].log_type == LogValue.LoggableType.RAW
    assert table.data[schema_key].custom_type == wpiprotobuf.SCHEMA_TYPE

    entry = table.data["/Sample"]
    assert entry.log_type == LogValue.LoggableType.RAW
    assert entry.custom_type == "proto:pykit.test.SampleProtoMsg"

    unpacked = table.get_proto("Sample", SampleItem, SampleItem())
    assert unpacked.label == "arm"
    assert unpacked.count == 42


def test_logtable_raw_protobuf_message_roundtrip() -> None:
    table = LogTable(0)
    msg = SampleProtoMsg(label="direct", count=7)
    table.put("DirectMsg", msg)

    unpacked = table.get_proto("DirectMsg", SampleProtoMsg, SampleProtoMsg())
    assert unpacked.label == "direct"
    assert unpacked.count == 7


@autolog
@dataclass
class ProtoInputs:
    item: SampleItem


def test_autolog_wpiproto_roundtrip() -> None:
    table = LogTable(0)
    src = ProtoInputs(item=SampleItem("intake", 9))
    src.to_log(table, "Inputs")  # type: ignore[attr-defined]

    dst = ProtoInputs(item=SampleItem())
    dst.from_log(table, "Inputs")  # type: ignore[attr-defined]
    assert dst.item.label == "intake"
    assert dst.item.count == 9


def test_logger_record_output_wpiproto() -> None:
    Logger.reset()
    Logger.AdvancedHooks.disable_robot_base_check()
    Logger.start()
    try:
        Logger.record_output("Proto/Sample", SampleItem("elevator", 3))
        entry = Logger.output_table.data["/RealOutputs/Proto/Sample"]
        assert entry.custom_type == "proto:pykit.test.SampleProtoMsg"
        assert "/.schema/proto:test_sample.proto" in Logger.output_table.data
    finally:
        Logger.end()
        Logger.reset()
