import typing
import inspect
import gc
import dataclasses
import enum

from wpiutil import wpistruct

from pykit.logtable import LogTable
from pykit.logvalue import LogValue


class _HasAutoLogInfo(typing.Protocol):
    _autolog_output_info: typing.Dict[str, typing.Any]


class AutoLogInputManager:
    """A manager class for handling automatic input loading of dataclass fields."""

    logged_classes: typing.List[typing.Any] = []

    @classmethod
    def register_class(cls, class_to_register: typing.Any):
        """
        Registers a class for automatic input loading.

        :param class_to_register: The class type to register.
        """
        cls.logged_classes.append(class_to_register)

    @classmethod
    def getInputs(cls) -> typing.List[typing.Any]:
        """
        Returns the list of registered classes for input loading.

        :return: A list of registered classes.
        """
        return cls.logged_classes


class MemberSpec:
    __slots__ = ("name", "is_method", "log_type", "key", "custom_type", "unit", "unbound_callable")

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
    """A manager class for handling automatic logging of output members (fields/methods)."""

    logged_members: typing.Dict[
        typing.Type, typing.List[MemberSpec]
    ] = {}

    root_cache: typing.List[typing.Any] = []
    registered_instances: typing.List[typing.Any] = []

    @classmethod
    def register_instance(cls, instance: typing.Any) -> None:
        """Explicitly registers an instance for output logging."""
        if instance not in cls.registered_instances:
            cls.registered_instances.append(instance)

    @classmethod
    def publish_all(cls, table: LogTable, root_instance=None):
        """
        Publishes all registered members of all registered class instances.
        """
        if root_instance is None:
            if cls.registered_instances:
                root_instance = cls.registered_instances
            elif cls.root_cache:
                root_instance = cls.root_cache
            else:
                root_instance = []
                for clS in cls.logged_members:
                    for instance in gc.get_referrers(clS):
                        if instance.__class__ == clS:
                            root_instance.append(instance)
                cls.root_cache = root_instance

        for instance in root_instance:
            cls.publish(instance, table)
            if getattr(instance, "_do_autolog", False) and hasattr(instance, "__dict__"):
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
    ):
        if class_type not in cls.logged_members:
            cls.logged_members[class_type] = []
            cls.root_cache.clear()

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
    def publish(cls, instance: typing.Any, table: LogTable):
        """
        Publishes the values of all registered members of an instance to a LogTable.
        """
        class_type = type(instance)
        members = cls.logged_members.get(class_type)
        if members is None:
            return

        prefix = table.prefix
        if not prefix.endswith("/"):
            prefix = prefix + "/"

        for member_spec in members:
            if member_spec.is_method:
                if member_spec.unbound_callable is not None:
                    value = member_spec.unbound_callable(instance)
                else:
                    value = getattr(instance, member_spec.name)()
            else:
                value = getattr(instance, member_spec.name)

            full_key = prefix + member_spec.key.lstrip("/")

            if hasattr(value, "WPIStruct") or (
                hasattr(value, "__iter__")
                and len(value) > 0
                and hasattr(value[0], "WPIStruct")
            ):
                table.put(full_key, value)
            else:
                if member_spec.log_type is not None:
                    log_value = LogValue.withType(
                        member_spec.log_type, value, member_spec.custom_type, member_spec.unit
                    )
                else:
                    log_value = LogValue(value, member_spec.custom_type, member_spec.unit)
                table.putValue(full_key, log_value)


def autolog_output(
    key: str,
    log_type: typing.Optional[LogValue.LoggableType] = None,
    custom_type: str = "",
    unit: typing.Optional[str] = None,
):
    """
    Method decorator that marks a getter method or field to be automatically logged every cycle.
    """

    def decorator(member: typing.Any):
        if inspect.isfunction(member):
            typing.cast(_HasAutoLogInfo, member)._autolog_output_info = {
                "is_method": True,
                "log_type": log_type,
                "custom_type": custom_type,
                "key": key,
                "unit": unit,
            }
        else:
            typing.cast(_HasAutoLogInfo, member)._autolog_output_info = {
                "is_method": False,
                "log_type": log_type,
                "custom_type": custom_type,
                "key": key,
                "unit": unit,
            }
        return member

    return decorator


def autologgable_output(cls):
    """
    Class decorator that registers a class (e.g. Subsystem) for automatic output logging.
    """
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
                typing.cast(str, info.get("unit", "")),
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
    """
    Class decorator that automatically generates `toLog` and `fromLog` methods for a dataclass.
    """

    def wrap(clS):
        resolved_hints = typing.get_type_hints(clS)
        fields = dataclasses.fields(clS)
        field_specs = [(field.name, "/" + field.name) for field in fields]

        def toLog(self, table: LogTable, prefix: str):
            """
            Recursively logs the fields of the dataclass to a LogTable.
            """
            for name, key_suffix in field_specs:
                value = getattr(self, name)
                field_prefix = prefix + key_suffix
                if hasattr(value, "toLog"):
                    value.toLog(table, field_prefix)
                elif isinstance(value, enum.Enum):
                    table.put(field_prefix, value.name)
                elif isinstance(value, tuple):
                    table.put(field_prefix, list(value))
                else:
                    table.put(field_prefix, value)

        def fromLog(self, table: LogTable, prefix: str):
            """
            Recursively reads fields from a LogTable into the dataclass.
            """
            for name, key_suffix in field_specs:
                field_prefix = prefix + key_suffix

                value = getattr(self, name)
                if hasattr(value, "fromLog"):
                    value.fromLog(table, field_prefix)
                else:
                    field_type = resolved_hints[name]
                    new_value: typing.Any = None

                    origin = typing.get_origin(field_type)

                    # Handle Optional[T] or Union[T, None]
                    if origin is typing.Union:
                        args = [a for a in typing.get_args(field_type) if a is not type(None)]
                        if args:
                            field_type = args[0]
                            origin = typing.get_origin(field_type)

                    if origin is list or origin is tuple:
                        args = typing.get_args(field_type)
                        list_type = args[0] if args else float
                        if list_type is bool:
                            raw_list = table.getBooleanArray(field_prefix, list(value) if value is not None else [])
                        elif list_type is int:
                            raw_list = table.getIntegerArray(field_prefix, list(value) if value is not None else [])
                        elif list_type is float:
                            raw_list = table.getDoubleArray(field_prefix, list(value) if value is not None else [])
                        elif list_type is str:
                            raw_list = table.getStringArray(field_prefix, list(value) if value is not None else [])
                        elif hasattr(list_type, "WPIStruct"):
                            raw_list = wpistruct.unpackArray(
                                list_type, table.getRaw(field_prefix, b"")
                            )
                        else:
                            raw_list = table.get(field_prefix, value)
                        new_value = tuple(raw_list) if origin is tuple else raw_list
                    elif inspect.isclass(field_type) and issubclass(field_type, enum.Enum):
                        enum_str = table.getString(field_prefix, "")
                        if enum_str in field_type.__members__:
                            new_value = field_type[enum_str]
                    else:
                        if field_type is bool:
                            new_value = table.getBoolean(field_prefix, value if value is not None else False)
                        elif field_type is int:
                            new_value = table.getInteger(field_prefix, value if value is not None else 0)
                        elif field_type is float:
                            new_value = table.getDouble(field_prefix, value if value is not None else 0.0)
                        elif field_type is str:
                            new_value = table.getString(field_prefix, value if value is not None else "")
                        elif hasattr(field_type, "WPIStruct"):
                            new_value = wpistruct.unpack(
                                field_type, table.getRaw(field_prefix, b"")
                            )

                    if new_value is not None:
                        setattr(self, name, new_value)

        def registerAutologged(self) -> None:
            AutoLogInputManager.register_class(self)

        setattr(clS, "toLog", toLog)
        setattr(clS, "fromLog", fromLog)
        setattr(clS, f"_{clS.__class__.__name__}__post_init__", registerAutologged)

        return clS

    if cls is None:
        return wrap

    return wrap(cls)


