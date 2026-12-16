"""Unit tests - run with: python -m unittest discover tests

They use fake HTTP responses, so no internet or API key is needed.
"""

from collections.abc import Callable, Mapping
from pathlib import Path
import sys
import tempfile
from typing import cast, final
import unittest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from medtranslator import (  # noqa: E402
    AITranslator,
    DrugNotFoundError,
    EmptyFieldsError,
    FDAClient,
    InvalidDrugNameError,
    Medication,
    NetworkError,
    SearchHistory,
    lookup,
)
from medtranslator.text_utils import (  # noqa: E402
    clean_text,
    extract_warning_keywords,
    validate_drug_name,
)

LABEL: dict[str, object] = {
    "openfda": {
        "brand_name": ["ADVIL"],
        "generic_name": ["IBUPROFEN"],
        "manufacturer_name": ["Pfizer"],
        "route": ["ORAL"],
    },
    "purpose": ["Purpose Pain reliever/fever reducer"],
    "indications_and_usage": ["Uses temporarily relieves minor aches and pains (see Directions)."],
    "warnings": [
        "Warnings Allergy alert: Ibuprofen may cause a severe allergic reaction. "
        + "Stomach bleeding warning: risk is higher if you drink alcohol. "
        + "Heart attack and stroke warning."
    ],
    "dosage_and_administration": [
        "Directions do not take more than directed • adults: take 1 tablet every 4 to 6 hours"
    ],
}

RECALL: dict[str, object] = {
    "recall_number": "D-0001-2026",
    "reason_for_recall": "Failed dissolution specifications",
    "classification": "Class II",
    "status": "Ongoing",
    "report_date": "20260115",
    "product_description": "Ibuprofen Tablets 200 mg",
    "recalling_firm": "Acme Pharma",
}


@final
class FakeResponse(requests.Response):
    _payload: dict[str, object]

    def __init__(self, status: int = 200, payload: dict[str, object] | None = None) -> None:
        super().__init__()
        self.status_code = status
        self._payload = payload if payload is not None else {}

    def json(self, **kwargs: object) -> dict[str, object]:  # pyright: ignore[reportImplicitOverride]
        _ = kwargs
        return self._payload


@final
class FakeSession(requests.Session):
    _get_items: list[FakeResponse | BaseException]
    _post_items: list[FakeResponse | BaseException]
    last_get_params: dict[str, object]

    def __init__(
        self,
        get_items: list[FakeResponse | BaseException] | None = None,
        post_items: list[FakeResponse | BaseException] | None = None,
    ) -> None:
        super().__init__()
        self._get_items = list(get_items) if get_items is not None else []
        self._post_items = list(post_items) if post_items is not None else []
        self.last_get_params = {}

    def get(  # pyright: ignore[reportIncompatibleMethodOverride, reportImplicitOverride]
        self,
        url: str | bytes,
        timeout: object = None,
        *,
        params: object = None,
        **kwargs: object,
    ) -> requests.Response:
        _ = (url, timeout, kwargs)
        if isinstance(params, Mapping):
            raw_map = cast(Mapping[object, object], params)
            self.last_get_params = {str(k): v for k, v in raw_map.items()}
        next_item = self._get_items.pop(0)
        if isinstance(next_item, BaseException):
            raise next_item
        return next_item

    def post(  # pyright: ignore[reportImplicitOverride]
        self,
        url: str | bytes,
        data: object = None,
        json: object = None,
        headers: object = None,
        timeout: object = None,
        **kwargs: object,
    ) -> requests.Response:
        _ = (url, data, json, headers, timeout, kwargs)
        next_item = self._post_items.pop(0)
        if isinstance(next_item, BaseException):
            raise next_item
        return next_item


@final
class TextUtilsTests(unittest.TestCase):
    def test_valid_names(self) -> None:
        self.assertEqual(validate_drug_name("  Tylenol   PM "), "Tylenol PM")
        self.assertEqual(validate_drug_name("co-amoxiclav"), "co-amoxiclav")

    def test_invalid_names(self) -> None:
        bad_names: list[str | None] = [
            "",
            "   ",
            "1abc",
            'aspirin" OR x',
            "a",
            "x" * 60,
            None,
        ]
        for bad in bad_names:
            with self.subTest(bad=bad):
                with self.assertRaises(InvalidDrugNameError):
                    _ = validate_drug_name(bad)

    def test_clean_text(self) -> None:
        raw = "5 WARNINGS AND PRECAUTIONS Liver damage may occur [see Adverse Reactions (6.1)] (5.2)."
        self.assertEqual(clean_text(raw), "Liver damage may occur.")
        self.assertEqual(
            clean_text("Directions • adults: 1 tablet • children: ask a doctor"),
            "- adults: 1 tablet\n- children: ask a doctor",
        )
        self.assertEqual(
            clean_text("Do not use if allergic"),
            "Do not use if allergic",
        )  # meaningful title kept

    def test_keywords(self) -> None:
        kw = extract_warning_keywords("Allergy alert. Avoid ALCOHOL. Stomach bleeding; alcohol again.")
        self.assertEqual(kw, ["allergy", "avoid", "alcohol", "bleeding"])


@final
class FDAClientTests(unittest.TestCase):
    def client(self, *responses: FakeResponse | BaseException) -> tuple[FDAClient, FakeSession]:
        session = FakeSession(get_items=list(responses))
        return FDAClient(session=session), session

    def test_get_medication(self) -> None:
        fda, _ = self.client(FakeResponse(payload={"results": [LABEL]}))
        med = fda.get_medication("ibuprofen")
        self.assertEqual(med.display_name, "Advil (Ibuprofen)")
        self.assertTrue(med.sections["Warnings"].startswith("Allergy alert"))
        self.assertEqual(med.sections["Side effects"], "")
        self.assertEqual(med.missing_sections(), ["Side effects"])

    def test_not_found(self) -> None:
        fda, _ = self.client(FakeResponse(404))
        with self.assertRaises(DrugNotFoundError):
            _ = fda.get_medication("notarealdrug")

    def test_empty_fields(self) -> None:
        fda, _ = self.client(FakeResponse(payload={"results": [{"openfda": {}}]}))
        with self.assertRaises(EmptyFieldsError):
            _ = fda.get_medication("ibuprofen")

    def test_network_error(self) -> None:
        fda, _ = self.client(requests.exceptions.ConnectionError())
        with self.assertRaises(NetworkError):
            _ = fda.get_medication("ibuprofen")

    def test_recalls(self) -> None:
        fda, session = self.client(FakeResponse(payload={"results": [RECALL, RECALL]}))
        recalls = fda.get_recalls(["ibuprofen", "Ibuprofen", ""], years=3)
        self.assertEqual(len(recalls), 1)  # duplicate removed
        self.assertEqual(recalls[0].report_date, "2026-01-15")
        self.assertIn("Moderate", recalls[0].severity)
        search = str(session.last_get_params.get("search") or "")
        self.assertIn('product_description:"ibuprofen"', search)
        self.assertIn("report_date:[", search)


@final
class TranslatorTests(unittest.TestCase):
    def med(self) -> Medication:
        return Medication(
            query="ibuprofen",
            generic_name="Ibuprofen",
            sections={"Uses": "Relieves pain. Administer orally.", "Side effects": ""},
        )

    def test_offline_when_no_key(self) -> None:
        result = AITranslator(api_key="").translate(self.med())
        self.assertEqual(result.source, "offline simplifier")
        self.assertIn("Give by mouth", result.text)
        self.assertIn("Not provided", result.text)

    def test_gemini_success(self) -> None:
        session = FakeSession(
            post_items=[
                FakeResponse(
                    payload={"candidates": [{"content": {"parts": [{"text": "It helps with pain."}]}}]}
                )
            ]
        )
        result = AITranslator(api_key="k", session=session).translate(self.med())
        self.assertEqual((result.source, result.text), ("Gemini AI", "It helps with pain."))

    def test_gemini_failure_falls_back(self) -> None:
        session = FakeSession(post_items=[FakeResponse(403)])
        result = AITranslator(api_key="bad", session=session).translate(self.med())
        self.assertEqual(result.source, "offline simplifier")
        self.assertIn("rejected", result.note)


@final
class HistoryTests(unittest.TestCase):
    def test_add_load_dedupe_and_report(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            h = SearchHistory(Path(d) / "h.json", Path(d) / "reports")
            _ = h.add(Medication(query="ibuprofen", sections={"Uses": "x"}))
            _ = h.add(Medication(query="Metformin", sections={"Uses": "x"}))
            _ = h.add(Medication(query="IBUPROFEN", sections={"Uses": "x"}))
            queries = [str(e.get("query") or "") for e in h.load()]
            self.assertEqual(queries, ["IBUPROFEN", "Metformin"])
            path = h.save_report(Medication(query="ibuprofen", sections={"Uses": "x"}))
            self.assertIn("# Medication report", path.read_text(encoding="utf-8"))

    def test_corrupt_file_is_backed_up(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "h.json"
            _ = p.write_text("{not json", encoding="utf-8")
            self.assertEqual(SearchHistory(p).load(), [])
            self.assertTrue((Path(d) / "h.corrupt.json").exists())


@final
class LookupTests(unittest.TestCase):
    def test_recall_failure_does_not_stop_lookup(self) -> None:
        session = FakeSession(
            get_items=[
                FakeResponse(payload={"results": [LABEL]}),
                requests.exceptions.Timeout(),
            ]
        )
        med = lookup("advil", FDAClient(session=session), AITranslator(api_key=""))
        self.assertIn("too long", med.recall_error)
        self.assertIn("alcohol", med.warning_keywords)
        self.assertIn("Recall check could not be completed", med.to_report())


def _run_tests() -> None:
    main_fn: Callable[..., object] = unittest.main
    _ = main_fn()


if __name__ == "__main__":
    _run_tests()