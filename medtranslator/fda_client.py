# Member 1 - Ahmad: FDA client
# Fetches drug label + recall data from openFDA and cleans it for the app.

"""FDAClient: talks to the openFDA Drug Labeling and Recall (Enforcement) APIs."""

from collections.abc import Mapping
from datetime import date, timedelta
from typing import Final, cast, final
import requests
from .exceptions import APIError, DrugNotFoundError, EmptyFieldsError, NetworkError
from .models import Medication, Recall
from .text_utils import clean_text, validate_drug_name

# Which openFDA label fields feed each section shown to the user.
SECTION_FIELDS: Final[dict[str, list[str]]] = {
    "Uses": ["indications_and_usage", "purpose"],
    "Warnings": [
        "boxed_warning",
        "warnings",
        "warnings_and_cautions",
        "do_not_use",
        "stop_use",
        "when_using",
        "ask_doctor",
        "ask_doctor_or_pharmacist",
        "pregnancy_or_breast_feeding",
    ],
    "Side effects": ["adverse_reactions"],
    "How to take it": ["dosage_and_administration"],
}

MAX_SECTION_CHARS: Final[int] = 3000  # labels can be very long; keep reports and AI prompts manageable


def _as_str_dict(obj: object) -> dict[str, object]:
    """Return obj as a dict with string keys, or {} if it is not a mapping."""
    if isinstance(obj, Mapping):
        raw_map = cast("Mapping[object, object]", obj)
        return {str(k): v for k, v in raw_map.items()}
    return {}


def _as_list(obj: object) -> list[object]:
    """Return obj as a list, or [] if it is not a list."""
    if isinstance(obj, list):
        raw_list = cast("list[object]", obj)
        return list(raw_list)
    return []


@final
class FDAClient:
    BASE_URL: Final[str] = "https://api.fda.gov/drug"
    api_key: str | None
    timeout: int
    session: requests.Session

    def __init__(
        self,
        api_key: str | None = None,
        timeout: int = 15,
        session: requests.Session | None = None,
    ) -> None:
        self.api_key = api_key  # optional; raises the openFDA daily limit
        self.timeout = timeout
        self.session = session or requests.Session()

    # --- low-level request ---
    def _get(
        self,
        endpoint: str,
        search: str,
        limit: int = 5,
        sort: str | None = None,
    ) -> list[dict[str, object]]:
        params: dict[str, str | int] = {"search": search, "limit": limit}
        if sort:
            params["sort"] = sort
        if self.api_key:
            params["api_key"] = self.api_key

        url = f"{self.BASE_URL}/{endpoint}"
        try:
            response = self.session.get(url, params=params, timeout=self.timeout)
        except requests.exceptions.Timeout as exc:
            raise NetworkError("openFDA took too long to respond. Please try again.") from exc
        except requests.exceptions.ConnectionError as exc:
            raise NetworkError("Could not reach openFDA. Check your internet connection.") from exc
        except requests.exceptions.RequestException as exc:
            raise NetworkError(f"Network problem: {exc}") from exc

        if response.status_code == 404:  # openFDA uses 404 for "no matches"
            return []
        if response.status_code == 429:
            raise APIError("openFDA rate limit reached. Wait a minute, or add a free openFDA API key.")
        if not response.ok:
            raise APIError(f"openFDA returned an error (HTTP {response.status_code}).")

        try:
            raw_json = cast("object", response.json())
        except ValueError as exc:
            raise APIError("openFDA sent back data that could not be read.") from exc

        payload = _as_str_dict(raw_json)
        raw_results = _as_list(payload.get("results"))
        return [_as_str_dict(item) for item in raw_results]

    # --- drug label ---
    def get_medication(self, name: str) -> Medication:
        cleaned_name = validate_drug_name(name)
        search = f'openfda.brand_name:"{cleaned_name}" OR openfda.generic_name:"{cleaned_name}"'
        results = self._get("label.json", search, limit=10)
        if not results:
            raise DrugNotFoundError(
                f"No FDA label found for '{cleaned_name}'. Check the spelling, or try the generic name "
                + "(e.g. 'paracetamol' is 'acetaminophen' in the U.S.)."
            )

        label = self._pick_best(results, cleaned_name)
        openfda = _as_str_dict(label.get("openfda"))
        sections = {
            title: self._section_text(label, fields) for title, fields in SECTION_FIELDS.items()
        }
        if not any(sections.values()):
            raise EmptyFieldsError(f"The FDA label for '{cleaned_name}' has no usable information.")

        return Medication(
            query=cleaned_name,
            brand_name=_first(openfda.get("brand_name")).title(),
            generic_name=_first(openfda.get("generic_name")).title(),
            manufacturer=_first(openfda.get("manufacturer_name")),
            route=_first(openfda.get("route")).title(),
            sections=sections,
        )

    @staticmethod
    def _pick_best(results: list[dict[str, object]], name: str) -> dict[str, object]:
        """Prefer a label whose brand or generic name matches exactly and has warnings text."""
        target = name.lower()

        def score(label: dict[str, object]) -> tuple[bool, bool]:
            ofda = _as_str_dict(label.get("openfda"))
            brand_names = _as_list(ofda.get("brand_name"))
            generic_names = _as_list(ofda.get("generic_name"))
            names = [str(n).lower() for n in (brand_names + generic_names)]
            has_warnings = bool(label.get("warnings") or label.get("warnings_and_cautions"))
            return (target in names, has_warnings)

        return max(results, key=score)

    @staticmethod
    def _section_text(label: dict[str, object], fields: list[str]) -> str:
        parts: list[str] = []
        for field_name in fields:
            value = label.get(field_name)
            items = _as_list(value)
            joined = " ".join(str(v) for v in items) if items else str(value or "")
            cleaned = clean_text(joined)
            if cleaned:
                parts.append(cleaned)
        text = "\n\n".join(parts)
        if len(text) > MAX_SECTION_CHARS:
            text = text[:MAX_SECTION_CHARS].rsplit(" ", 1)[0] + "... (shortened)"
        return text

    # --- recalls ---
    def get_recalls(self, names: list[str], years: int = 3, limit: int = 25) -> list[Recall]:
        """Recall notices from the last `years` years whose product description mentions any name."""
        unique_names = list(dict.fromkeys(x.strip() for x in names if x.strip()))
        if not unique_names:
            return []

        since = (date.today() - timedelta(days=365 * years)).strftime("%Y%m%d")
        today = date.today().strftime("%Y%m%d")
        name_query = " OR ".join(f'product_description:"{n}"' for n in unique_names)
        search = f"({name_query}) AND report_date:[{since} TO {today}]"

        recalls: list[Recall] = []
        seen: set[str] = set()
        for item in self._get("enforcement.json", search, limit=limit, sort="report_date:desc"):
            number = str(item.get("recall_number") or "")
            if number in seen:
                continue
            seen.add(number)
            recalls.append(
                Recall(
                    recall_number=number,
                    reason=str(item.get("reason_for_recall") or "Not stated"),
                    classification=str(item.get("classification") or ""),
                    status=str(item.get("status") or ""),
                    report_date=_format_date(str(item.get("report_date") or "")),
                    product_description=str(item.get("product_description") or ""),
                    recalling_firm=str(item.get("recalling_firm") or ""),
                )
            )
        return recalls


def _first(value: object) -> str:
    items = _as_list(value)
    if items:
        return str(items[0])
    if isinstance(value, list):
        return ""
    return str(value or "")


def _format_date(raw: str) -> str:
    return f"{raw[:4]}-{raw[4:6]}-{raw[6:8]}" if raw and len(raw) == 8 and raw.isdigit() else raw