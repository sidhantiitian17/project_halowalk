"""Minimal pydantic v2 subset for halo/api.py on routers: BaseModel, Field, StrictInt, ValidationError."""
import typing

_MISSING = object()


class StrictInt(int):
    pass


class FieldInfo:
    def __init__(self, default=_MISSING, *, ge=None, le=None, min_length=None, max_length=None, description=None, **_):
        self.default = _MISSING if default is Ellipsis else default
        self.ge, self.le, self.min_length, self.max_length = ge, le, min_length, max_length


def Field(default=_MISSING, **kw):
    return FieldInfo(default, **kw)


class ValidationError(ValueError):
    def __init__(self, errors):
        super().__init__("validation failed")
        self._errors = errors

    def errors(self):
        return self._errors


def _err(loc, msg, typ="value_error"):
    return {"type": typ, "loc": list(loc), "msg": msg}


def _coerce(tp, v, loc):
    """returns value or raises ValidationError; lax mode like pydantic v2 for the types api.py uses"""
    origin = typing.get_origin(tp)
    if tp is typing.Any:
        return v
    if origin in (typing.Union, getattr(__import__("types"), "UnionType", None)):
        args = typing.get_args(tp)
        if v is None and type(None) in args:
            return None
        errs = []
        for a in args:
            if a is type(None):
                continue
            try:
                return _coerce(a, v, loc)
            except ValidationError as e:
                errs += e.errors()
        raise ValidationError(errs or [_err(loc, "invalid value")])
    if origin is typing.Literal:
        if v in typing.get_args(tp) and not isinstance(v, bool):
            return v
        raise ValidationError([_err(loc, "Input should be one of %s" % (typing.get_args(tp),), "literal_error")])
    if tp is StrictInt:
        if type(v) is int:
            return v
        raise ValidationError([_err(loc, "Input should be a valid integer", "int_type")])
    if tp is bool:
        if isinstance(v, bool):
            return v
        raise ValidationError([_err(loc, "Input should be a valid boolean", "bool_type")])
    if tp is int:
        if isinstance(v, bool):
            return int(v)
        if isinstance(v, int):
            return v
        if isinstance(v, float) and v.is_integer():
            return int(v)
        if isinstance(v, str):
            try:
                return int(v.strip())
            except ValueError:
                pass
        raise ValidationError([_err(loc, "Input should be a valid integer", "int_parsing")])
    if tp is float:
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return float(v)
        if isinstance(v, str):
            try:
                return float(v)
            except ValueError:
                pass
        raise ValidationError([_err(loc, "Input should be a valid number", "float_parsing")])
    if tp is str:
        if isinstance(v, str):
            return v
        raise ValidationError([_err(loc, "Input should be a valid string", "string_type")])
    if tp is list or origin is list:
        if isinstance(v, (list, tuple)):
            return list(v)
        raise ValidationError([_err(loc, "Input should be a valid list", "list_type")])
    if tp is dict or origin is dict:
        if isinstance(v, dict):
            return v
        raise ValidationError([_err(loc, "Input should be a valid dictionary", "dict_type")])
    if isinstance(tp, type) and issubclass(tp, BaseModel):
        return tp.model_validate(v, loc)
    return v


class BaseModel:
    __halo_fields__ = {}

    def __init_subclass__(cls, **kw):
        super().__init_subclass__(**kw)
        hints = typing.get_type_hints(cls)
        fields = {}
        for name, tp in hints.items():
            if name.startswith("_"):
                continue
            d = cls.__dict__.get(name, _MISSING)
            info = d if isinstance(d, FieldInfo) else FieldInfo(d)
            fields[name] = (tp, info)
        cls.__halo_fields__ = fields

    def __init__(self, **data):
        v = type(self).model_validate(data)
        self.__dict__.update(v.__dict__)

    @classmethod
    def model_validate(cls, data, loc=("body",)):
        if not isinstance(data, dict):
            raise ValidationError([_err(loc, "Input should be a valid dictionary or object", "model_type")])
        out, errs = {}, []
        for name, (tp, info) in cls.__halo_fields__.items():
            here = tuple(loc) + (name,)
            if name not in data:
                if info.default is _MISSING:
                    errs.append(_err(here, "Field required", "missing"))
                else:
                    out[name] = info.default
                continue
            try:
                val = _coerce(tp, data[name], here)
            except ValidationError as e:
                errs += e.errors()
                continue
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                if info.ge is not None and val < info.ge:
                    errs.append(_err(here, "Input should be greater than or equal to %s" % info.ge, "greater_than_equal"))
                if info.le is not None and val > info.le:
                    errs.append(_err(here, "Input should be less than or equal to %s" % info.le, "less_than_equal"))
            if isinstance(val, str):
                if info.min_length is not None and len(val) < info.min_length:
                    errs.append(_err(here, "String should have at least %d characters" % info.min_length, "string_too_short"))
                if info.max_length is not None and len(val) > info.max_length:
                    errs.append(_err(here, "String should have at most %d characters" % info.max_length, "string_too_long"))
            out[name] = val
        if errs:
            raise ValidationError(errs)
        obj = cls.__new__(cls)
        obj.__dict__.update(out)
        return obj

    def model_copy(self, update=None, deep=False):
        obj = type(self).__new__(type(self))
        obj.__dict__.update(self.__dict__)
        obj.__dict__.update(update or {})
        return obj

    def model_dump(self, exclude=None):
        ex = set(exclude or ())
        return {k: v.model_dump() if isinstance(v, BaseModel) else v
                for k, v in self.__dict__.items() if k in self.__halo_fields__ and k not in ex}

    def __repr__(self):
        return "%s(%s)" % (type(self).__name__, ", ".join("%s=%r" % kv for kv in self.model_dump().items()))
