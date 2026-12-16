"""Data classes for a medication and its recall notices."""

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import final


@final
@dataclass
class Recall:
    recall_number: str
    reason: str
    classification: str
    status: str
    report_date: str  # formatted YYYY-MM-DD
    product_description: str
    recalling_firm: str

    @property
    def severity(self) -> str:
        """Plain-language meaning of the FDA recall class."""
        return {
            "Class I": "Serious - could cause serious harm or death",
            "Class II": "Moderate - could cause temporary or reversible harm",
            "Class III": "Low - unlikely to cause harm",
        }.get(self.classification, self.classification or "Unknown")


@final
@dataclass
class Medication:
    query: str
    brand_name: str = ""
    generic_name: str = ""
    manufacturer: str = ""
    route: str = ""
    sections: dict[str, str] = field(default_factory=dict)  # title -> cleaned FDA text
    recalls: list[Recall] = field(default_factory=list)
    recall_error: str = ""
    recall_years: int = 3
    simplified: str = ""
    simplified_by: str = ""
    translation_note: str = ""  # "Gemini AI" or "offline simplifier"
    warning_keywords: list[str] = field(default_factory=list)
    searched_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))

    @property
    def display_name(self) -> str:
        if (
            self.brand_name
            and self.generic_name
            and self.brand_name.lower() != self.generic_name.lower()
        ):
            return f"{self.brand_name} ({self.generic_name})"
        return self.brand_name or self.generic_name or self.query

    @property
    def has_recalls(self) -> bool:
        return bool(self.recalls)

    def missing_sections(self) -> list[str]:
        return [title for title, text in self.sections.items() if not text]

    def to_dict(self) -> dict[str, object]:
        return asdict(self)

    def to_report(self) -> str:
        """Build a Markdown report the user can download or save."""
        lines = [
            f"# Medication report: {self.display_name}",
            f"- Searched for: {self.query}",
            f"- Date: {self.searched_at.replace('T', ' ')}",
        ]
        if self.manufacturer:
            lines.append(f"- Manufacturer: {self.manufacturer}")
        if self.route:
            lines.append(f"- Route: {self.route}")

        lines += ["", "## Recall check", ""]
        if self.recall_error:
            lines.append(f"Recall check could not be completed: {self.recall_error}")
        elif self.recalls:
            lines.append(
                f"WARNING: {len(self.recalls)} recall notice(s) in the last {self.recall_years} year(s)."
            )
            for r in self.recalls:
                lines.append(
                    f"- {r.report_date} | {r.classification} ({r.severity}) | {r.recalling_firm} | {r.reason}"
                )
        else:
            lines.append(f"No recall notices found in the last {self.recall_years} year(s).")

        lines += [
            "",
            f"## In plain language ({self.simplified_by})",
            "",
            self.simplified or "Not available.",
        ]
        if self.warning_keywords:
            lines += ["", "Warning keywords: " + ", ".join(self.warning_keywords)]

        lines += ["", "## Original FDA label text", ""]
        for title, text in self.sections.items():
            lines += [f"### {title}", "", text or "Not provided on this label.", ""]

        lines += [
            "---",
            "Source: U.S. FDA (openFDA). For information only - not medical advice.",
            "Always follow your doctor's or pharmacist's instructions.",
        ]
        return "\n".join(lines)