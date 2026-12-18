"""Dynamic column profiling, Parquet caching, and sanitized dataset previews."""

import io
import math
import re
from pathlib import Path
from typing import Any
from uuid import UUID

import pandas as pd
from sqlalchemy.orm import Session

from app.core.exceptions import ValidationError
from app.core.storage import StorageService
from app.modules.repository.models import ColumnProfile, DatasetVersion
from app.modules.repository.schemas import PreviewRead

MAX_CELL_LENGTH = 512
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def load_dataframe(
    path: Path,
    file_format: str,
    sheet_name: str | None,
    header_row: int,
) -> pd.DataFrame:
    """Load a verified raw artifact into a DataFrame without mutating it."""
    try:
        if file_format == "csv":
            return pd.read_csv(path, skiprows=header_row, low_memory=False)
        if file_format == "xlsx":
            return pd.read_excel(
                path, sheet_name=sheet_name or 0, header=header_row, engine="openpyxl"
            )
        if file_format == "xls":
            return pd.read_excel(
                path, sheet_name=sheet_name or 0, header=header_row, engine="xlrd"
            )
    except Exception as exc:
        raise ValidationError(
            "Stored dataset artifact could not be parsed for profiling.",
            code="profile_parse_error",
        ) from exc
    raise ValidationError("Unsupported stored file format.", code="unsupported_file_format")


def normalized_column_name(name: str) -> str:
    """Normalize a source column name for display without changing the original."""
    return re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_") or "column"


def infer_semantic_role(name: str, inferred_dtype: str) -> str:
    """Suggest a semantic role from column name and type; users may always override it."""
    tokens = set(re.findall(r"[a-z0-9]+", normalized_column_name(name)))
    if re.search(r"(^|_)(patient|subject|participant|record|sample)_id$|^id$|_id$", normalized_column_name(name)):
        return "identifier"
    if "age" in tokens:
        return "age"
    if "sex" in tokens:
        return "sex"
    if "gender" in tokens:
        return "gender"
    if inferred_dtype == "datetime" or "date" in tokens or "time" in tokens:
        return "date"
    if tokens & {"target", "label", "outcome", "class", "diagnosis"}:
        return "target"
    if tokens & {"bmi", "height", "weight", "pressure", "temperature", "lab", "measurement"}:
        return "measurement"
    if tokens & {"note", "comment", "text", "description", "symptom"}:
        return "free_text"
    if tokens & {"race", "ethnicity", "population", "demographic", "country", "region"}:
        return "demographic"
    return "feature"


def _infer_dtype(series: pd.Series) -> str:
    if pd.api.types.is_bool_dtype(series):
        return "boolean"
    if pd.api.types.is_datetime64_any_dtype(series):
        return "datetime"
    if pd.api.types.is_integer_dtype(series):
        return "integer"
    if pd.api.types.is_float_dtype(series):
        return "decimal"
    return "string"


def _as_finite_number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _summary_stats(series: pd.Series, inferred_dtype: str) -> dict[str, Any]:
    """Store aggregate statistics only; never persist sample cell values."""
    non_null = series.dropna()
    stats: dict[str, Any] = {"non_null_count": int(non_null.size)}
    if non_null.empty:
        return stats

    if inferred_dtype in {"integer", "decimal"}:
        numeric = pd.to_numeric(non_null, errors="coerce").dropna()
        if not numeric.empty:
            stats.update(
                {
                    "min": _as_finite_number(numeric.min()),
                    "max": _as_finite_number(numeric.max()),
                    "mean": _as_finite_number(numeric.mean()),
                    "median": _as_finite_number(numeric.median()),
                    "std": _as_finite_number(numeric.std()),
                }
            )
    elif inferred_dtype == "datetime":
        try:
            dates = pd.to_datetime(non_null, errors="coerce").dropna()
            if not dates.empty:
                stats["min"] = dates.min().isoformat()
                stats["max"] = dates.max().isoformat()
        except (TypeError, ValueError):
            pass
    else:
        lengths = non_null.astype(str).str.len()
        stats["min_length"] = int(lengths.min())
        stats["max_length"] = int(lengths.max())
    return stats


def profile_dataframe(frame: pd.DataFrame) -> list[dict[str, Any]]:
    """Profile every column dynamically, returning JSON-safe dictionaries."""
    total_rows = max(len(frame), 1)
    profiles: list[dict[str, Any]] = []
    for index, column in enumerate(frame.columns):
        original_name = str(column)
        series = frame.iloc[:, index]
        inferred_dtype = _infer_dtype(series)
        null_count = int(series.isna().sum())
        profiles.append(
            {
                "column_index": index,
                "original_name": original_name,
                "normalized_name": normalized_column_name(original_name),
                "inferred_dtype": inferred_dtype,
                "semantic_role": infer_semantic_role(original_name, inferred_dtype),
                "unit": None,
                "null_count": null_count,
                "null_percentage": float(null_count * 100 / total_rows),
                "unique_count": int(series.nunique(dropna=True)),
                "summary_stats": _summary_stats(series, inferred_dtype),
            }
        )
    return profiles


def persist_profiles(
    db: Session,
    version: DatasetVersion,
    profiles: list[dict[str, Any]],
) -> None:
    """Insert or refresh profiles in place, preserving user semantic labels and all rows."""
    existing = {profile.column_index: profile for profile in version.columns}
    for item in profiles:
        profile = existing.get(item["column_index"])
        if profile is None:
            db.add(ColumnProfile(version_id=version.id, **item))
            continue
        profile.normalized_name = item["normalized_name"]
        profile.inferred_dtype = item["inferred_dtype"]
        profile.null_count = item["null_count"]
        profile.null_percentage = item["null_percentage"]
        profile.unique_count = item["unique_count"]
        profile.summary_stats = item["summary_stats"]
        if profile.semantic_role is None:
            profile.semantic_role = item["semantic_role"]
    db.commit()


def write_parquet_cache(
    storage: StorageService,
    dataset_id: UUID,
    version_id: UUID,
    frame: pd.DataFrame,
) -> str:
    """Write a derived Parquet cache in the mutable cache zone (never into raw/)."""
    buffer = io.BytesIO()
    frame.to_parquet(buffer, index=False)
    relative_uri, _checksum = storage.write_artifact(
        "cache", dataset_id, f"{version_id}.parquet", buffer.getvalue()
    )
    return relative_uri


def load_preview_frame(
    raw_path: Path,
    parquet_path: Path | None,
    file_format: str,
    sheet_name: str | None,
    header_row: int,
) -> tuple[list[str], pd.DataFrame, str]:
    """Prefer the Parquet cache; otherwise read the verified raw artifact."""
    if parquet_path is not None and parquet_path.is_file():
        frame = pd.read_parquet(parquet_path)
        return list(frame.columns), frame, "parquet_cache"
    frame = load_dataframe(raw_path, file_format, sheet_name, header_row)
    return list(frame.columns), frame, "raw"


def safe_cell(value: Any) -> str | None:
    """Convert one cell to a bounded, formula-safe string for authenticated previews."""
    if value is None:
        return None
    try:
        if bool(pd.isna(value)):
            return None
    except (TypeError, ValueError):
        pass
    text = str(value)
    if len(text) > MAX_CELL_LENGTH:
        text = f"{text[:MAX_CELL_LENGTH]}…"
    if text.startswith(FORMULA_PREFIXES):
        text = f"'{text}"
    return text


def build_preview(
    frame: pd.DataFrame,
    columns: list[str],
    *,
    dataset_id: UUID,
    version_id: UUID,
    offset: int,
    limit: int,
    source: str,
) -> PreviewRead:
    """Return a bounded preview; no cell values are ever written to application logs."""
    total_rows = len(frame)
    end = min(offset + limit, total_rows)
    rows = [
        [safe_cell(value) for value in row]
        for row in frame.iloc[offset:end].itertuples(index=False, name=None)
    ]
    return PreviewRead(
        dataset_id=dataset_id,
        version_id=version_id,
        columns=[str(column) for column in columns],
        rows=rows,
        offset=offset,
        limit=limit,
        total_rows=total_rows,
        truncated=end < total_rows,
        source=source,
    )
