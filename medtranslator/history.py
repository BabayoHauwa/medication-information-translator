"""SearchHistory: saves past searches to a local JSON file and writes reports."""

from collections.abc import Mapping
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
from typing import cast, final
from .exceptions import HistoryError
from .models import Medication
from .text_utils import slugify


def _as_str_dict(obj: object) -> dict[str, object]:
    """Return obj as a dict with string keys, or {} if it is not a mapping."""
    if isinstance(obj, Mapping):
        mapping = cast("Mapping[object, object]", obj)
        return {str(k): v for k, v in mapping.items()}
    return {}


@final
class SearchHistory:
    path: Path
    reports_dir: Path
    max_entries: int

    def __init__(
        self,
        path: str | Path = "data/search_history.json",
        reports_dir: str | Path = "reports",
        max_entries: int = 100,
    ) -> None:
        self.path = Path(path)
        self.reports_dir = Path(reports_dir)
        self.max_entries = max_entries

    def load(self) -> list[dict[str, object]]:
        """Return saved searches, newest first. A damaged file is backed up and reset."""
        if not self.path.exists():
            return []
        try:
            with self.path.open("r", encoding="utf-8") as f:
                data = cast("object", json.load(f))
            if not isinstance(data, list):
                raise ValueError("history file is not a list")
            items = cast("list[object]", data)
            entries: list[dict[str, object]] = []
            for item in items:
                entry = _as_str_dict(item)
                if entry:
                    entries.append(entry)
            return entries
        except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
            backup = self.path.with_suffix(".corrupt.json")
            _ = shutil.move(str(self.path), str(backup))
            return []
        except OSError as exc:
            raise HistoryError(f"Could not read search history: {exc}") from exc

    def add(self, med: Medication) -> dict[str, object]:
        entry: dict[str, object] = {
            "query": med.query,
            "name": med.display_name,
            "searched_at": med.searched_at,
            "recall_count": len(med.recalls),
            "warning_keywords": med.warning_keywords[:8],
        }
        entries = [
            e for e in self.load() if str(e.get("query") or "").lower() != med.query.lower()
        ]
        entries.insert(0, entry)
        self._save(entries[: self.max_entries])
        return entry

    def clear(self) -> None:
        self._save([])

    def _save(self, entries: list[dict[str, object]]) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            with tmp.open("w", encoding="utf-8") as f:
                json.dump(entries, f, indent=2, ensure_ascii=False)
            os.replace(tmp, self.path)  # atomic: never leaves a half-written file
        except OSError as exc:
            raise HistoryError(f"Could not save search history: {exc}") from exc

    def save_report(self, med: Medication) -> Path:
        """Write the medication report to reports/<name>_<timestamp>.md and return its path."""
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = self.reports_dir / f"{slugify(med.display_name)}_{stamp}.md"
        try:
            self.reports_dir.mkdir(parents=True, exist_ok=True)
            _ = path.write_text(med.to_report(), encoding="utf-8")
        except OSError as exc:
            raise HistoryError(f"Could not save the report: {exc}") from exc
        return path