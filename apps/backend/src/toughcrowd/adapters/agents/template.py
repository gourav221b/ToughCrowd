"""Fill a request template and read values out of a reply.

Deliberately tiny. Templates can only insert named values: there are no
expressions, so a template can never run code.
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from ...domain.model import ToolCall

_SLOT = re.compile(r"\{\{\s*([\w.\-]+)\s*\}\}")


class TemplateError(ValueError):
    pass


def render(template: Any, values: Mapping[str, Any]) -> Any:
    if isinstance(template, dict):
        return {key: render(item, values) for key, item in template.items()}
    if isinstance(template, list):
        return [render(item, values) for item in template]
    if not isinstance(template, str):
        return template
    whole = _SLOT.fullmatch(template.strip())
    if whole:  # keep lists and numbers as they are
        return _value(whole[1], values)
    return _SLOT.sub(lambda match: str(_value(match[1], values)), template)


def _value(name: str, values: Mapping[str, Any]) -> Any:
    if name not in values:
        known = ", ".join(sorted(key for key in values if not key.startswith("secret.")))
        raise TemplateError(f"unknown value '{name}'. You can use: {known}")
    return values[name]


def pick(path: str, data: Any) -> Any:
    """Read `$.data.items[0].text`. Returns None when something is missing."""
    if not re.fullmatch(r"\$(?:\.[\w\-]+|\[\d+\])*", path):
        raise TemplateError(f"'{path}' is not a path like $.data.answer or $.items[0].text")
    for name, index in re.findall(r"\.([\w\-]+)|\[(\d+)\]", path):
        if name and isinstance(data, dict):
            data = data.get(name)
        elif index and isinstance(data, list) and int(index) < len(data):
            data = data[int(index)]
        else:
            return None
    return data


def read_tool_calls(raw: Any) -> list[ToolCall]:
    """Accept both {name, arguments} and the OpenAI {function: {...}} shape."""
    import json

    calls = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        body = item["function"] if isinstance(item.get("function"), dict) else item
        arguments = body.get("arguments", body.get("args", body.get("input", {})))
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except ValueError:
                arguments = {"raw": arguments}
        if body.get("name"):
            calls.append(ToolCall(str(body["name"]), arguments if isinstance(arguments, dict) else {}))
    return calls
