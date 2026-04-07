from __future__ import annotations

from collections.abc import Callable, Sequence
from functools import wraps
from inspect import signature
from typing import Any, cast

from opentelemetry import trace

TraceAttrValue = str | int | float | bool | Sequence[str] | Sequence[int] | Sequence[float]
TraceAttrTransform = Callable[[Any], Any]
TraceAttrSpec = str | tuple[str, TraceAttrTransform]
TraceResultAttrs = Callable[[Any], dict[str, Any]]


def _coerce_trace_value(value: Any) -> TraceAttrValue | None:
    if value is None:
        return None
    if isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        if all(isinstance(item, str) for item in value):
            return cast(Sequence[str], list(value))
        if all(isinstance(item, bool) for item in value):
            return cast(Sequence[int], [int(item) for item in value])
        if all(isinstance(item, int) for item in value):
            return cast(Sequence[int], list(value))
        if all(isinstance(item, (int, float)) for item in value):
            return cast(Sequence[float], [float(item) for item in value])
    return str(value)


def _build_attrs_from_map(
    arguments: dict[str, Any], attrs: dict[str, TraceAttrSpec]
) -> dict[str, TraceAttrValue]:
    resolved: dict[str, TraceAttrValue] = {}
    for arg_name, spec in attrs.items():
        if arg_name not in arguments:
            continue

        raw_value = arguments[arg_name]
        if isinstance(spec, tuple):
            attr_name, transform = spec
            raw_value = transform(raw_value)
        else:
            attr_name = spec

        coerced = _coerce_trace_value(raw_value)
        if coerced is not None:
            resolved[attr_name] = coerced

    return resolved


def traced(
    name: str,
    attrs: dict[str, TraceAttrSpec] | None = None,
    attr_getter: Callable[..., dict[str, Any]] | None = None,
    result_attrs: TraceResultAttrs | None = None,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        func_signature = signature(func)

        @wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            tracer = trace.get_tracer(func.__module__)
            span_attrs: dict[str, TraceAttrValue] = {}
            bound = func_signature.bind_partial(*args, **kwargs)
            bound.apply_defaults()

            if attrs is not None:
                span_attrs.update(_build_attrs_from_map(bound.arguments, attrs))

            if attr_getter is not None:
                raw_attrs = attr_getter(**bound.arguments)
                span_attrs.update(
                    {
                        key: coerced
                        for key, value in raw_attrs.items()
                        if (coerced := _coerce_trace_value(value)) is not None
                    }
                )

            with tracer.start_as_current_span(name, attributes=span_attrs) as span:
                result = func(*args, **kwargs)
                if result_attrs is not None:
                    raw_result_attrs = result_attrs(result)
                    for key, value in raw_result_attrs.items():
                        coerced = _coerce_trace_value(value)
                        if coerced is not None:
                            span.set_attribute(key, coerced)
                return result

        return wrapper

    return decorator
