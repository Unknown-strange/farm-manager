"""CSV downloads."""

import csv
import io
from typing import Any, List

from fastapi import Response


def _safe(value: Any) -> Any:
    """Stops spreadsheet programs from running text that someone typed as a formula."""
    return f"'{value}" if isinstance(value, str) and value[:1] in ("=", "+", "-", "@") and not _is_number(value) else value


def _is_number(value: str) -> bool:
    try:
        float(value)
        return True
    except ValueError:
        return False


def csv_response(rows: List[List[Any]], filename: str) -> Response:
    output = io.StringIO()
    csv.writer(output).writerows([_safe(v) for v in row] for row in rows)
    # The BOM makes Excel read the cedi sign and accented names correctly
    return Response(
        "\ufeff" + output.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )
