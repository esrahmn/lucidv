"""Shared primitives for LucidV patcher modules."""

from __future__ import annotations

from typing import Any


class LucidVError(RuntimeError):
    """Error that can be explained to the user."""


def split_ending(line: str) -> tuple[str, str]:
    if line.endswith("\r\n"):
        return line[:-2], "\r\n"
    if line.endswith("\n"):
        return line[:-1], "\n"
    if line.endswith("\r"):
        return line[:-1], "\r"
    return line, ""


def value_to_str(value: Any, *, timecycle: bool) -> str:
    if isinstance(value, bool):
        raise LucidVError(f"Boolean values are not supported: {value!r}")
    if isinstance(value, str):
        return value
    if timecycle and isinstance(value, (int, float)):
        return f"{float(value):.4f}"
    if isinstance(value, (int, float)):
        return str(value)
    raise LucidVError(f"Unsupported value: {value!r}")
