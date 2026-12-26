import dataclasses
import enum
import inspect
import re
from types import NoneType, UnionType
import typing
import weakref

from wpiutil import Color, Color8Bit
from wpiutil import protobuf as wpiprotobuf
from wpiutil import wpistruct

from pykit.logtable import LogTable
from pykit.logvalue import LogValue


class _HasAutoLogInfo(typing.Protocol):
    _autolog_output_info: typing.Dict[str, typing.Any]


def _register_weak(
    weak_map: weakref.WeakValueDictionary[int, typing.Any],
    fallback_map: dict[int, typing.Any],
    instance: typing.Any,
) -> None:
    obj_id = id(instance)
    try:
        weak_map[obj_id] = instance
    except TypeError:
        fallback_map[obj_id] = instance


def _snapshot_weak(
    weak_map: weakref.WeakValueDictionary[int, typing.Any],
    fallback_map: dict[int, typing.Any],
) -> typing.List[typing.Any]:
    instances = list(weak_map.values())
    if fallback_map:
        instances.extend(fallback_map.values())
    return instances


class AutoLogInputManager:
    """Manages registered dataclass instances for automatic input logging."""

    logged_classes: weakref.WeakValueDictionary[int, typing.Any] = (
        weakref.WeakValueDictionary()
    )
    _unweakrefable_classes: dict[int, typing.Any] = {}

    @classmethod
    def register_class(cls, class_to_register: typing.Any) -> None:
        """Registers an autologged input instance."""
        _register_weak(
            cls.logged_classes, cls._unweakrefable_classes, class_to_register
        )

    @classmethod
    def get_inputs(cls) -> typing.List[typing.Any]:
        """Returns live registered autologged input instances."""
        return _snapshot_weak(cls.logged_classes, cls._unweakrefable_classes)


_TEMPLATE_FIELD_RE = re.compile(r"\{([^{}]+)\}")


def _default_output_key(declaring_cls: typing.Type, member_name: str) -> str:
    stem = (
        member_name[4:]
        if member_name.startswith("get_") and len(member_name) > 4
        else member_name
    )
    if "_" in stem:
        formatted = "".join(
            part[:1].upper() + part[1:] for part in stem.split("_") if part
        )
    else:
        formatted = stem[:1].upper() + stem[1:] if stem else member_name
    return f"{declaring_cls.__name__}/{formatted or member_name}"


class MemberSpec:
    __slots__ = (
        "name",
        "is_method",
        "is_static",
        "log_type",
        "key",
        "has_template",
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
        is_static: bool = False,
    ):
        self.name = name
        self.is_method = is_method
        self.is_static = is_static
        self.log_type = log_type
        self.key = key.lstrip("/")
        self.has_template = "{" in self.key and "}" in self.key
        self.custom_type = custom_type
        self.unit = unit
        self.unbound_callable = unbound_callable


class AutoLogOutputManager:
    """Manages automatic logging of `@autolog_output` members on registered objects."""

    logged_members: typing.Dict[typing.Type, typing.List[MemberSpec]] = {}

    registered_instances: weakref.WeakValueDictionary[int, typing.Any] = (
        weakref.WeakValueDictionary()
    )
    _unweakrefable_instances: dict[int, typing.Any] = {}

    @classmethod
    def register_instance(cls, instance: typing.Any) -> None:
        """Explicitly registers an instance for output logging."""
        _register_weak(cls.registered_instances, cls._unweakrefable_instances, instance)

    @classmethod
    def publish_all(cls, table: LogTable, root_instance=None) -> None:
        """Publishes all registered members of tracked instances."""
        if root_instance is None:
            root_instance = _snapshot_weak(
                cls.registered_instances, cls._unweakrefable_instances
            )

        seen: set[int] = set()
        for instance in root_instance:
            obj_id = id(instance)
            if obj_id not in seen:
                seen.add(obj_id)
                cls.publish(instance, table)
            if getattr(instance, "_do_autolog", False) and hasattr(
                instance, "__dict__"
            ):
                for val in instance.__dict__.values():
                    val_id = id(val)
                    if (
                        val is not instance
                        and val_id not in seen
                        and getattr(val, "_do_autolog", False)
                    ):
                        seen.add(val_id)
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
        *,
        is_static: bool = False,
        unbound_callable: typing.Any = None,
    ) -> None:
        if class_type not in cls.logged_members:
            cls.logged_members[class_type] = []

        if unbound_callable is None and is_method and not is_static:
            unbound_callable = getattr(class_type, member_name, None)
        member_spec = MemberSpec(
            member_name,
            is_method,
            log_type,
            key or _default_output_key(class_type, member_name),
            custom_type,
            unit,
            unbound_callable,
            is_static=is_static,
        )
        cls.logged_members[class_type].append(member_spec)

    @classmethod
    def publish(cls, instance: typing.Any, table: LogTable) -> None:
        """Publishes all registered members of `instance` into `table`."""
        class_type = type(instance)
        members: list[MemberSpec] | None = None
        matched_class: typing.Type | None = None
        for mro_cls in class_type.__mro__:
            members = cls.logged_members.get(mro_cls)
            if members is not None:
                matched_class = mro_cls
                break
        if members is None:
            return

        for member_spec in members:
            if member_spec.is_static:
                value = (
                    member_spec.unbound_callable()
                    if member_spec.unbound_callable is not None
                    else getattr(instance, member_spec.name)()
                )
            elif member_spec.is_method:
                if (
                    matched_class is class_type
                    and member_spec.unbound_callable is not None
                ):
                    value = member_spec.unbound_callable(instance)
                else:
                    value = getattr(instance, member_spec.name)()
            else:
                value = getattr(instance, member_spec.name)

            if (
                not member_spec.is_method
                and not member_spec.is_static
                and callable(value)
                and not isinstance(value, type)
            ):
                value = value()

            key = member_spec.key
            if member_spec.has_template:
                key = _TEMPLATE_FIELD_RE.sub(
                    lambda m: str(getattr(instance, m.group(1), "")), key
                ).lstrip("/")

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


_MemberT = typing.TypeVar("_MemberT")


@typing.overload
def autolog_output(key: _MemberT, /) -> _MemberT: ...


@typing.overload
def autolog_output(
    key: str = "",
    log_type: typing.Optional[LogValue.LoggableType] = None,
    custom_type: str = "",
    unit: typing.Optional[str] = None,
) -> typing.Callable[[_MemberT], _MemberT]: ...


def autolog_output(
    key: typing.Any = "",
    log_type: typing.Optional[LogValue.LoggableType] = None,
    custom_type: str = "",
    unit: typing.Optional[str] = None,
) -> typing.Any:
    """Decorator marking a getter method, property, staticmethod, or field for automatic output logging."""

    resolved_key = key if isinstance(key, str) else ""

    def decorator(member: typing.Any) -> typing.Any:
        is_prop = isinstance(member, property)
        is_static = isinstance(member, staticmethod)
        is_cls = isinstance(member, classmethod)
        if is_prop and member.fget is not None:
            target = member.fget
        elif is_static or is_cls:
            target = member.__func__
        else:
            target = member
        typing.cast(_HasAutoLogInfo, target)._autolog_output_info = {
            "is_method": (
                False
                if (is_prop or is_static or is_cls)
                else inspect.isfunction(member)
            ),
            "is_static": is_static,
            "log_type": log_type,
            "custom_type": custom_type,
            "key": resolved_key,
            "unit": unit,
        }
        return member

    if not isinstance(key, str):
        return decorator(key)

    return decorator


def _find_declaring_class(cls: typing.Type, member_name: str) -> typing.Type:
    for base in cls.__mro__:
        if member_name in base.__dict__:
            return base
    return cls


def autologgable_output(cls):
    """Class decorator registering a class for automatic output logging."""
    for name in dir(cls):
        raw_member = inspect.getattr_static(cls, name)
        info = getattr(raw_member, "_autolog_output_info", None)
        is_prop = isinstance(raw_member, property)
        is_static = isinstance(raw_member, staticmethod)
        is_cls = isinstance(raw_member, classmethod)
        unbound_callable: typing.Any = None

        if info is None:
            if is_prop and raw_member.fget is not None:
                info = getattr(raw_member.fget, "_autolog_output_info", None)
            elif is_static or is_cls:
                info = getattr(raw_member.__func__, "_autolog_output_info", None)

        if isinstance(info, dict):
            declaring_cls = _find_declaring_class(cls, name)
            raw_key = typing.cast(str, info.get("key") or "")
            resolved_key = raw_key or _default_output_key(declaring_cls, name)
            if is_static:
                unbound_callable = raw_member.__func__
            elif is_cls:
                unbound_callable = getattr(cls, name)
            AutoLogOutputManager.register_member(
                cls,
                name,
                (
                    False
                    if (is_prop or is_static or is_cls)
                    else bool(info.get("is_method", False))
                ),
                typing.cast(
                    typing.Optional[LogValue.LoggableType], info.get("log_type")
                ),
                resolved_key,
                typing.cast(str, info.get("custom_type", "")),
                typing.cast(typing.Optional[str], info.get("unit")),
                is_static=(is_static or is_cls),
                unbound_callable=unbound_callable,
            )

    setattr(cls, "_do_autolog", True)

    orig_init = getattr(cls, "__init__", None)
    if orig_init is not None:

        def __init__(self, *args, **kwargs):
            orig_init(self, *args, **kwargs)
            AutoLogOutputManager.register_instance(self)

        setattr(cls, "__init__", __init__)

    return cls


class _TypeSpec:
    __slots__ = (
        "field_type",
        "origin",
        "elem_type",
        "nested_origin",
        "nested_elem",
        "is_enum",
        "is_struct",
        "is_proto",
        "is_autolog",
    )

    def __init__(self, field_type: typing.Any) -> None:
        self.field_type = field_type
        self.origin = typing.get_origin(field_type)
        self.elem_type: typing.Any = None
        self.nested_origin: typing.Any = None
        self.nested_elem: typing.Any = None
        if self.origin in (list, tuple):
            args = typing.get_args(field_type)
            self.elem_type = args[0] if args else float
            self.nested_origin = typing.get_origin(self.elem_type)
            if self.nested_origin in (list, tuple):
                nested_args = typing.get_args(self.elem_type)
                self.nested_elem = nested_args[0] if nested_args else float

        self.is_enum = inspect.isclass(field_type) and (
            issubclass(field_type, enum.Enum) or hasattr(field_type, "__members__")
        )
        self.is_struct = hasattr(field_type, "WPIStruct") and field_type not in (
            Color,
            Color8Bit,
        )
        self.is_proto = (
            not self.is_struct
            and inspect.isclass(field_type)
            and wpiprotobuf.get_serializer(field_type) is not None
        )
        self.is_autolog = dataclasses.is_dataclass(field_type) and hasattr(
            field_type, "from_log"
        )


def _is_enum_type(tp: typing.Any) -> bool:
    return inspect.isclass(tp) and (
        issubclass(tp, enum.Enum) or hasattr(tp, "__members__")
    )


def _spec_matches_log_value(spec: _TypeSpec, log_value: LogValue) -> bool:
    lt = log_value.log_type
    ft = spec.field_type
    matched = False
    if lt == LogValue.LoggableType.BOOLEAN:
        matched = ft is bool
    elif lt == LogValue.LoggableType.INTEGER:
        matched = ft is int
    elif lt in (LogValue.LoggableType.FLOAT, LogValue.LoggableType.DOUBLE):
        matched = ft is float
    elif lt == LogValue.LoggableType.STRING:
        if spec.is_enum:
            matched = log_value.value in ft.__members__
        elif ft in (Color, Color8Bit):
            matched = isinstance(log_value.value, str) and log_value.value.startswith(
                "#"
            )
        else:
            matched = ft is str
    elif lt == LogValue.LoggableType.RAW:
        if log_value.custom_type.startswith("struct:"):
            matched = spec.is_struct and wpistruct.get_type_name(
                ft
            ) == log_value.custom_type.removeprefix("struct:")
        elif log_value.custom_type.startswith("proto:"):
            ser = wpiprotobuf.get_serializer(ft) if spec.is_proto else None
            matched = (
                ser is not None
                and wpiprotobuf.get_type_string(ser.message_type)
                == log_value.custom_type
            )
        else:
            matched = ft is bytes
    elif spec.origin in (list, tuple):
        if lt == LogValue.LoggableType.BOOLEAN_ARRAY:
            matched = spec.elem_type is bool
        elif lt == LogValue.LoggableType.INTEGER_ARRAY:
            matched = spec.elem_type is int
        elif lt in (
            LogValue.LoggableType.FLOAT_ARRAY,
            LogValue.LoggableType.DOUBLE_ARRAY,
        ):
            matched = spec.elem_type is float
        elif lt == LogValue.LoggableType.STRING_ARRAY:
            matched = (
                spec.elem_type is str
                or _is_enum_type(spec.elem_type)
                or spec.elem_type in (Color, Color8Bit)
            )
    return matched


def _read_spec_from_table(
    table: LogTable,
    field_prefix: str,
    spec: _TypeSpec,
    value: typing.Any,
    log_value: LogValue,
) -> typing.Any:
    ft = spec.field_type
    result: typing.Any = None
    if spec.origin in (list, tuple):
        default_seq = list(value) if isinstance(value, (list, tuple)) else []
        if spec.nested_origin in (list, tuple):
            raw_rows = table.get_2d(field_prefix, spec.nested_elem, default_seq)
            if spec.nested_origin is tuple:
                raw_rows = [tuple(row) for row in raw_rows]
            result = tuple(raw_rows) if spec.origin is tuple else raw_rows
        elif spec.elem_type is bytes:
            raw_bytes_list = table.get_2d(field_prefix, bytes, default_seq)
            result = tuple(raw_bytes_list) if spec.origin is tuple else raw_bytes_list
        else:
            raw_list = table.get_typed_list(field_prefix, spec.elem_type, default_seq)
            result = tuple(raw_list) if spec.origin is tuple else raw_list
    elif spec.is_enum:
        enum_str = table.get_string(field_prefix, "")
        members = ft.__members__
        if enum_str in members:
            result = members[enum_str]
    elif ft is Color:
        result = table.get_color(field_prefix, value)
    elif ft is Color8Bit:
        result = table.get_color8bit(field_prefix, value)
    elif ft is bytes:
        result = table.get_raw(field_prefix, value if isinstance(value, bytes) else b"")
    elif ft is bool:
        result = table.get_boolean(
            field_prefix, value if isinstance(value, bool) else False
        )
    elif ft is int:
        default_int = (
            value if isinstance(value, int) and not isinstance(value, bool) else 0
        )
        result = table.get_integer(field_prefix, default_int)
    elif ft is float:
        default_float = (
            float(value)
            if isinstance(value, (int, float)) and not isinstance(value, bool)
            else 0.0
        )
        if log_value.log_type == LogValue.LoggableType.FLOAT:
            result = table.get_float(field_prefix, default_float)
        else:
            result = table.get_double(field_prefix, default_float)
    elif ft is str:
        result = table.get_string(field_prefix, value if isinstance(value, str) else "")
    elif spec.is_struct:
        result = table.get_struct(field_prefix, ft, value)
    elif spec.is_proto:
        result = table.get_proto(field_prefix, ft, value)
    return result


def _is_2d_or_bytes_spec(specs: tuple[_TypeSpec, ...]) -> bool:
    return (
        len(specs) == 1
        and specs[0].origin in (list, tuple)
        and (specs[0].nested_origin in (list, tuple) or specs[0].elem_type is bytes)
    )


_FieldSpec = tuple[str, str, bool, tuple[_TypeSpec, ...]]
_AUTOLOG_FIELD_SPECS: dict[type[typing.Any], list[_FieldSpec]] = {}
_AUTOLOG_SUBKEYS_CACHE: dict[type[typing.Any], tuple[str, ...] | None] = {}


def _get_autolog_subkeys(
    target_cls: type[typing.Any], seen: frozenset[type[typing.Any]] = frozenset()
) -> tuple[str, ...] | None:
    if not seen and target_cls in _AUTOLOG_SUBKEYS_CACHE:
        return _AUTOLOG_SUBKEYS_CACHE[target_cls]
    if target_cls in seen:
        return None
    specs_list = _AUTOLOG_FIELD_SPECS.get(target_cls)
    if specs_list is None:
        return None

    next_seen = seen | {target_cls}
    keys: list[str] = []
    for _, key_suffix, _, f_specs in specs_list:
        nested_specs = [s for s in f_specs if s.is_autolog]
        if nested_specs:
            for spec in nested_specs:
                child_keys = _get_autolog_subkeys(spec.field_type, next_seen)
                if child_keys is None:
                    return None
                keys.extend(f"{key_suffix}{sub}" for sub in child_keys)
            if len(nested_specs) < len(f_specs):
                keys.append(key_suffix)
        elif _is_2d_or_bytes_spec(f_specs):
            keys.append(f"{key_suffix}/length")
            keys.append(key_suffix)
        else:
            keys.append(key_suffix)

    result = tuple(dict.fromkeys(keys))
    if not seen:
        _AUTOLOG_SUBKEYS_CACHE[target_cls] = result
    return result


_ClsT = typing.TypeVar("_ClsT", bound=type[typing.Any])


@typing.overload
def autolog(cls: _ClsT, /) -> _ClsT: ...


@typing.overload
def autolog(cls: None = None, /) -> typing.Callable[[_ClsT], _ClsT]: ...


def autolog(
    cls: typing.Optional[_ClsT] = None, /
) -> typing.Union[_ClsT, typing.Callable[[_ClsT], _ClsT]]:
    """Class decorator generating `to_log` and `from_log` methods for a dataclass."""

    def wrap(clS: _ClsT) -> _ClsT:
        resolved_hints = typing.get_type_hints(clS)
        fields = dataclasses.fields(clS)
        field_specs: list[tuple[str, str, bool, tuple[_TypeSpec, ...]]] = []
        for field in fields:
            field_type = resolved_hints[field.name]
            origin = typing.get_origin(field_type)
            allows_none = False
            candidate_types: tuple[typing.Any, ...] = (field_type,)
            if origin in (typing.Union, UnionType):
                args = typing.get_args(field_type)
                allows_none = NoneType in args
                non_none = tuple(a for a in args if a is not NoneType)
                if non_none:
                    candidate_types = non_none
            specs = tuple(_TypeSpec(t) for t in candidate_types)
            field_specs.append((field.name, "/" + field.name, allows_none, specs))
        _AUTOLOG_FIELD_SPECS[clS] = field_specs
        _AUTOLOG_SUBKEYS_CACHE.pop(clS, None)

        def to_log(self: typing.Any, table: LogTable, prefix: str) -> None:
            for name, key_suffix, _, specs in field_specs:
                value = getattr(self, name)
                field_prefix = prefix + key_suffix
                if hasattr(value, "to_log"):
                    value.to_log(table, field_prefix)
                else:
                    table.put(field_prefix, value)
                    if (
                        isinstance(value, (list, tuple))
                        and len(value) == 0
                        and _is_2d_or_bytes_spec(specs)
                    ):
                        table.put(f"{field_prefix}/length", 0)

        def from_log(self: typing.Any, table: LogTable, prefix: str) -> None:
            for name, key_suffix, allows_none, specs in field_specs:
                field_prefix = prefix + key_suffix
                full_key = f"{table.prefix}{field_prefix}"
                value = getattr(self, name)

                autolog_specs = [s for s in specs if s.is_autolog]
                if autolog_specs:
                    target_cls = autolog_specs[0].field_type
                    subkeys = _get_autolog_subkeys(target_cls)
                    if subkeys is not None:
                        has_nested = any(
                            f"{full_key}{sub}" in table.data for sub in subkeys
                        )
                    else:
                        sub_prefix = f"{full_key}/"
                        has_nested = any(k.startswith(sub_prefix) for k in table.data)
                    if has_nested:
                        if value is None or not isinstance(value, target_cls):
                            value = target_cls()
                        value.from_log(table, field_prefix)
                        setattr(self, name, value)
                        continue
                    if len(specs) == 1:
                        if allows_none:
                            setattr(self, name, None)
                        elif hasattr(value, "from_log"):
                            value.from_log(table, field_prefix)
                        continue
                elif hasattr(value, "from_log"):
                    value.from_log(table, field_prefix)
                    continue

                if _is_2d_or_bytes_spec(specs):
                    length_val = table.data.get(f"{full_key}/length")
                    if length_val is not None:
                        new_value = _read_spec_from_table(
                            table, field_prefix, specs[0], value, length_val
                        )
                        if new_value is not None:
                            setattr(self, name, new_value)
                    elif (
                        full_key in table.data
                        and isinstance(table.data[full_key].value, list)
                        and len(table.data[full_key].value) == 0
                    ):
                        setattr(self, name, () if specs[0].origin is tuple else [])
                    elif allows_none:
                        setattr(self, name, None)
                    continue

                log_value = table.data.get(full_key)
                if log_value is None:
                    if allows_none:
                        setattr(self, name, None)
                    continue

                matched_spec: _TypeSpec | None = None
                if len(specs) == 1:
                    matched_spec = specs[0]
                else:
                    for spec in specs:
                        if _spec_matches_log_value(spec, log_value):
                            matched_spec = spec
                            break
                    if matched_spec is None:
                        if log_value.log_type == LogValue.LoggableType.INTEGER:
                            matched_spec = next(
                                (s for s in specs if s.field_type is float), None
                            )
                        elif log_value.log_type == LogValue.LoggableType.INTEGER_ARRAY:
                            matched_spec = next(
                                (
                                    s
                                    for s in specs
                                    if s.origin in (list, tuple)
                                    and s.elem_type is float
                                ),
                                None,
                            )

                if matched_spec is not None:
                    new_value = _read_spec_from_table(
                        table, field_prefix, matched_spec, value, log_value
                    )
                    if new_value is not None:
                        setattr(self, name, new_value)

        orig_init = clS.__init__

        def __init__(self: typing.Any, *args: typing.Any, **kwargs: typing.Any) -> None:
            orig_init(self, *args, **kwargs)
            AutoLogInputManager.register_class(self)

        setattr(clS, "to_log", to_log)
        setattr(clS, "from_log", from_log)
        setattr(clS, "__init__", __init__)

        return clS

    if cls is None:
        return wrap

    return wrap(cls)
