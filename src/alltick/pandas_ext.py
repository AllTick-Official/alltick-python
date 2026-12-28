"""Optional pandas conversion helpers."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import fields, is_dataclass
from decimal import Decimal
from typing import Any

from .models import PandasDtype


def result_list_to_pandas(items: Iterable[Any], dtype: PandasDtype = "decimal") -> Any:
    try:
        import pandas as pd  # type: ignore[import-untyped]
    except ImportError as exc:
        raise ImportError(
            'pandas is required. Install with: pip install "AllTick-Real-time-Market-Data-API[pandas]"'
        ) from exc
    if dtype not in {"decimal", "float64"}:
        raise ValueError("dtype must be 'decimal' or 'float64'")
    rows: list[dict[str, Any]] = []
    for item in items:
        if is_dataclass(item):
            row = {
                field.name: getattr(item, field.name)
                for field in fields(item)
                if field.name not in {"raw", "extra", "meta"}
            }
        elif isinstance(item, dict):
            row = dict(item)
        else:
            row = {"value": item}
        if dtype == "float64":
            row = {
                key: float(value) if isinstance(value, Decimal) else value
                for key, value in row.items()
            }
        rows.append(row)
    return pd.DataFrame(rows)
