import dataclasses
import enum
import gc
import inspect
from types import NoneType, UnionType
import typing

from wpiutil import Color, Color8Bit

from pykit.logtable import LogTable
from pykit.logvalue import LogValue


class _HasAutoLogInfo(typing.Protocol):
    _autolog_output_info: typing.Dict[str, typing.Any]


class AutoLogInputManager:
    """Manages registered dataclass instances for automatic input logging."""

    logged_classes: typing.List[typing.Any] = []

    @classmethod
    def register_class(cls, class_to_register: typing.Any) -> None:
        """Registers an autologged input instance."""
        cls.logged_classes.append(class_to_register)

    @classmethod
    def get_inputs(cls) -> typing.List[typing.Any]:
        """Returns registered autologged input instances."""
        return cls.logged_classes


class MemberSpec:
    __slots__ = (
        "name",
        "is_method",
        "log_type",
        "key",
        "custom_type",
        "unit",
        "unbound_callable",
    )

    def __init__(
        self,
        name: str,
        is_method: bool,
        log_type: typing.Optional[LogValue.LoggableType],
        key: str,
        custom_type: str,
        unit: typing.Optional[str],
        unbound_callable: typing.Any = None,
    ):
        self.name = name
        self.is_method = is_method
        self.log_type = log_type
        self.key = key
        self.custom_type = custom_type
        self.unit = unit
        self.unbound_callable = unbound_callable


class AutoLogOutputManager:
    """Manages automatic logging of `@autolog_output` members on registered objects."""

    logged_members: typing.Dict[typing.Type, typing.List[MemberSpec]] = {}

    root_cache: typing.List[typing.Any] = []
    _root_scanned: bool = False
    registered_instances: typing.List[typing.Any] = []

    @classmethod
    def register_instance(cls, instance: typing.Any) -> None:
        """Explicitly registers an instance for output logging."""
        if instance not in cls.registered_instances:
            cls.registered_instances.append(instance)

    @classmethod
    def publish_all(cls, table: LogTable, root_instance=None) -> None:
        """Publishes all registered members of tracked instances."""
        if root_instance is None:
            if cls.registered_instances:
                root_instance = cls.registered_instances
            elif cls._root_scanned:
                root_instance = cls.root_cache
            else:
                root_instance = []
                for clS in cls.logged_members:
                    for instance in gc.get_referrers(clS):
                        if instance.__class__ == clS:
                            root_instance.append(instance)
                cls.root_cache = root_instance
                cls._root_scanned = True

        for instance in root_instance:
            cls.publish(instance, table)
            if getattr(instance, "_do_autolog", False) and hasattr(
                instance, "__dict__"
            ):
                for val in instance.__dict__.values():
                    if val is not instance and getattr(val, "_do_autolog", False):
                        cls.publish(val, table)

    @classmethod
    def register_member(
        cls,
        class_type: typing.Type,
        member_name: str,
        is_method: bool,
        log_type: typing.Optional[LogValue.LoggableType],
        key: str = "",
        custom_type: str = "",
        unit: typing.Optional[str] = None,
    ) -> None:
        if class_type not in cls.logged_members:
            cls.logged_members[class_type] = []
            cls.root_cache.clear()
            cls._root_scanned = False

        unbound = getattr(class_type, member_name, None) if is_method else None
        member_spec = MemberSpec(
            member_name,
            is_method,
            log_type,
            key or member_name,
            custom_type,
            unit,
            unbound,
        )
        cls.logged_members[class_type].append(member_spec)

    @classmethod
    def publish(cls, instance: typing.Any, table: LogTable) -> None:
        """Publishes all registered members of `instance` into `table`."""
        class_type = type(instance)
        members = cls.logged_members.get(class_type)
        if members is None:
            return

        for member_spec in members:
            if member_spec.is_method:
                if member_spec.unbound_callable is not None:
                    value = member_spec.unbound_callable(instance)
                else:
                    value = getattr(instance, member_spec.name)()
            else:
                value = getattr(instance, member_spec.name)

            if (
                not member_spec.is_method
                and callable(value)
                and not isinstance(value, type)
            ):
                value = value()

            key = member_spec.key.lstrip("/")

            if member_spec.log_type is not None:
                if value is not None:
                    log_value = LogValue.with_type(
                        member_spec.log_type,
                        value,
                        member_spec.custom_type,
                        member_spec.unit,
                    )
                    table.put_value(key, log_value)
            else:
                table.put(
                    key,
                    value,
                    type_str=member_spec.custom_type,
                    unit=member_spec.unit,
                )


def autolog_output(
    key: str,
    log_type: typing.Optional[LogValue.LoggableType] = None,
    custom_type: str = "",
    unit: typing.Optional[str] = None,
):
    """Decorator marking a getter method or field for automatic output logging."""

    def decorator(member: typing.Any):
        typing.cast(_HasAutoLogInfo, member)._autolog_output_info = {
            "is_method": inspect.isfunction(member),
            "log_type": log_type,
            "custom_type": custom_type,
            "key": key,
            "unit": unit,
        }
        return member

    return decorator


def autologgable_output(cls):
    """Class decorator registering a class for automatic output logging."""
    for name in dir(cls):
        member = getattr(cls, name)
        info = getattr(member, "_autolog_output_info", None)
        if isinstance(info, dict):
            AutoLogOutputManager.register_member(
                cls,
                name,
                bool(info.get("is_method", False)),
                typing.cast(
                    typing.Optional[LogValue.LoggableType], info.get("log_type")
                ),
                typing.cast(str, info.get("key", name)),
                typing.cast(str, info.get("custom_type", "")),
                typing.cast(typing.Optional[str], info.get("unit")),
            )

    setattr(cls, "_do_autolog", True)

    orig_init = getattr(cls, "__init__", None)
    if orig_init is not None:

        def __init__(self, *args, **kwargs):
            orig_init(self, *args, **kwargs)
            AutoLogOutputManager.register_instance(self)

        setattr(cls, "__init__", __init__)

    return cls


def autolog(cls=None, /):
    """Class decorator generating `to_log` and `from_log` methods for a dataclass."""

    def wrap(clS):
        resolved_hints = typing.get_type_hints(clS)
        fields = dataclasses.fields(clS)
        field_specs: list[
            tuple[str, str, typing.Any, typing.Any, typing.Any, typing.Any, typing.Any]
        ] = []
        for field in fields:
            field_type = resolved_hints[field.name]
            origin = typing.get_origin(field_type)
            if origin in (typing.Union, UnionType):
                args = [a for a in typing.get_args(field_type) if a is not NoneType]
                if args:
                    field_type = args[0]
                    origin = typing.get_origin(field_type)
            elem_type = None
            nested_origin = None
            nested_elem = None
            if origin in (list, tuple):
                args = typing.get_args(field_type)
                elem_type = args[0] if args else float
                nested_origin = typing.get_origin(elem_type)
                if nested_origin in (list, tuple):
                    nested_args = typing.get_args(elem_type)
                    nested_elem = nested_args[0] if nested_args else float
            field_specs.append(
                (
                    field.name,
                    "/" + field.name,
                    field_type,
                    origin,
                    elem_type,
                    nested_origin,
                    nested_elem,
                )
            )

        def to_log(self, table: LogTable, prefix: str) -> None:
            for name, key_suffix, _, _, _, _, _ in field_specs:
                value = getattr(self, name)
                field_prefix = prefix + key_suffix
                if hasattr(value, "to_log"):
                    value.to_log(table, field_prefix)
                else:
                    table.put(field_prefix, value)

        def from_log(self, table: LogTable, prefix: str) -> None:
            for (
                name,
                key_suffix,
                field_type,
                origin,
                elem_type,
                nested_origin,
                nested_elem,
            ) in field_specs:
                field_prefix = prefix + key_suffix
                value = getattr(self, name)
                if hasattr(value, "from_log"):
                    value.from_log(table, field_prefix)
                    continue

                new_value: typing.Any = None
                if origin in (list, tuple):
                    if nested_origin in (list, tuple):
                        raw_rows = table.get_2d(
                            field_prefix,
                            nested_elem,
                            list(value) if value is not None else [],
                        )
                        if nested_origin is tuple:
                            raw_rows = [tuple(row) for row in raw_rows]
                        new_value = tuple(raw_rows) if origin is tuple else raw_rows
                    elif elem_type is bytes:
                        raw_bytes_list = table.get_2d(
                            field_prefix,
                            bytes,
                            list(value) if value is not None else [],
                        )
                        new_value = (
                            tuple(raw_bytes_list) if origin is tuple else raw_bytes_list
                        )
                    else:
                        raw_list = table.get_typed_list(
                            field_prefix,
                            elem_type,
                            list(value) if value is not None else [],
                        )
                        new_value = tuple(raw_list) if origin is tuple else raw_list
                elif inspect.isclass(field_type) and (
                    issubclass(field_type, enum.Enum)
                    or hasattr(field_type, "__members__")
                ):
                    enum_str = table.get_string(field_prefix, "")
                    members = field_type.__members__
                    if enum_str in members:
                        new_value = members[enum_str]
                elif field_type is Color:
                    if f"{table.prefix}{field_prefix}" in table.data:
                        new_value = table.get_color(field_prefix, value)
                elif field_type is Color8Bit:
                    if f"{table.prefix}{field_prefix}" in table.data:
                        new_value = table.get_color8bit(field_prefix, value)
                elif field_type is bytes:
                    if f"{table.prefix}{field_prefix}" in table.data:
                        new_value = table.get_raw(
                            field_prefix, value if value is not None else b""
                        )
                elif field_type is bool:
                    new_value = table.get_boolean(
                        field_prefix, value if value is not None else False
                    )
                elif field_type is int:
                    new_value = table.get_integer(
                        field_prefix, value if value is not None else 0
                    )
                elif field_type is float:
                    new_value = table.get_double(
                        field_prefix, value if value is not None else 0.0
                    )
                elif field_type is str:
                    new_value = table.get_string(
                        field_prefix, value if value is not None else ""
                    )
                elif hasattr(field_type, "WPIStruct"):
                    if f"{table.prefix}{field_prefix}" in table.data:
                        new_value = table.get_struct(field_prefix, field_type, value)

                if new_value is not None:
                    setattr(self, name, new_value)

        orig_init = clS.__init__

        def __init__(self, *args, **kwargs) -> None:
            orig_init(self, *args, **kwargs)
            AutoLogInputManager.register_class(self)

        setattr(clS, "to_log", to_log)
        setattr(clS, "from_log", from_log)
        setattr(clS, "__init__", __init__)

        return clS

    if cls is None:
        return wrap

    return wrap(cls)
