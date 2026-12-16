"""Medication Information Translator core package."""

from .ai_translator import AITranslator as AITranslator
from .ai_translator import TranslationResult as TranslationResult
from .exceptions import APIError as APIError
from .exceptions import DrugNotFoundError as DrugNotFoundError
from .exceptions import EmptyFieldsError as EmptyFieldsError
from .exceptions import HistoryError as HistoryError
from .exceptions import InvalidDrugNameError as InvalidDrugNameError
from .exceptions import MedAppError as MedAppError
from .exceptions import NetworkError as NetworkError
from .exceptions import TranslationError as TranslationError
from .fda_client import FDAClient as FDAClient
from .history import SearchHistory as SearchHistory
from .models import Medication as Medication
from .models import Recall as Recall
from .text_utils import extract_warning_keywords as extract_warning_keywords


def lookup(
    name: str,
    fda: FDAClient,
    translator: AITranslator,
    recall_years: int = 3,
) -> Medication:
    """Full search: label -> recalls -> plain-language rewrite -> warning keywords.

    Label errors are raised (nothing to show without a label). A failed recall
    check is recorded on the Medication instead, so the rest still displays.
    """
    med = fda.get_medication(name)
    med.recall_years = recall_years
    try:
        med.recalls = fda.get_recalls(
            [med.query, med.generic_name, med.brand_name],
            years=recall_years,
        )
    except MedAppError as exc:
        med.recall_error = str(exc)

    result = translator.translate(med)
    med.simplified, med.simplified_by, med.translation_note = (
        result.text,
        result.source,
        result.note,
    )
    med.warning_keywords = extract_warning_keywords(med.sections.get("Warnings", ""))
    return med


__all__ = [
    "AITranslator",
    "APIError",
    "DrugNotFoundError",
    "EmptyFieldsError",
    "FDAClient",
    "HistoryError",
    "InvalidDrugNameError",
    "MedAppError",
    "Medication",
    "NetworkError",
    "Recall",
    "SearchHistory",
    "TranslationError",
    "TranslationResult",
    "extract_warning_keywords",
    "lookup",
]