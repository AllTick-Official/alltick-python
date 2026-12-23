"""Optional pandas conversion helpers."""

from __future__ import annotations

import contextlib
from collections.abc import Iterable
from typing import Any


def result_list_to_pandas(items: Iterable[Any], dtype: str = "decimal") -> Any:
    try:
        import pandas as pd  # type: ignore[import-untyped]
    except ImportError as exc:
        raise ImportError(
            'pandas is required. Install with: pip install "alltick[pandas]"'
        ) from exc
    if dtype not in {"decimal", "float64"}:
        raise ValueError("dtype must be 'decimal' or 'float64'")
    rows: list[dict[str, Any]] = []
    for item in items:
        if hasattr(item, "to_float") and dtype == "float64":
            converted = item.to_float()
            if isinstance(converted, dict):
                row = converted
            elif hasattr(item, "__dataclass_fields__"):
                row = {
                    name: getattr(item, name)
                    for name in item.__dataclass_fields__
                    if name not in {"raw", "extra", "meta"}
                }
            else:
                row = {"value": converted}
        elif hasattr(item, "__dataclass_fields__"):
            row = {
                name: getattr(item, name)
                for name in item.__dataclass_fields__
                if name not in {"raw", "extra", "meta"}
            }
        elif isinstance(item, dict):
            row = dict(item)
        else:
            row = {"value": item}
        rows.append(row)
    frame = pd.DataFrame(rows)
    if dtype == "float64":
        for column in frame.columns:
            # ``errors="ignore"`` was removed in pandas 3.0.  Casting each
            # column keeps textual symbols intact while converting Decimal and
            # integer columns to the explicitly requested float dtype.
            with contextlib.suppress(TypeError, ValueError):
                frame[column] = frame[column].astype("float64")
    return frame
