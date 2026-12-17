# Member 2 - [Amina Danmaliki]: AI translator
# Translate FDA drug information...

"""AITranslator: rewrites FDA label text in plain language with the Gemini API.

If there is no API key, or Gemini fails, it falls back to a simple offline
simplifier so the app still works.
"""

from collections.abc import Mapping
from dataclasses import dataclass
import os
import re
from typing import Final, cast, final
import requests
from .exceptions import TranslationError
from .models import Medication
from .text_utils import split_sentences

DEFAULT_GEMINI_MODEL: Final[str] = "gemini-2.5-flash"

# Medical words -> everyday words (used by the offline simplifier).
JARGON: Final[dict[str, str]] = {
    r"adverse reactions?": "side effects",
    r"hypersensitivity": "allergic reaction",
    r"contraindicated": "must not be used",
    r"concomitant(?:ly)?": "at the same time",
    r"administered": "given",
    r"administer": "give",
    r"discontinue": "stop",
    r"physician": "doctor",
    r"hepatic": "liver",
    r"renal": "kidney",
    r"gastrointestinal": "stomach and gut",
    r"pruritus": "itching",
    r"emesis": "vomiting",
    r"nausea": "feeling sick",
    r"dyspepsia": "indigestion",
    r"hypotension": "low blood pressure",
    r"hypertension": "high blood pressure",
    r"pediatric": "children's",
    r"orally": "by mouth",
    r"prior to": "before",
    r"in excess of": "more than",
    r"efficacy": "how well it works",
}


def _as_str_dict(obj: object) -> dict[str, object]:
    """Return obj as a dict with string keys, or {} if it is not a mapping."""
    if isinstance(obj, Mapping):
        mapping = cast("Mapping[object, object]", obj)
        return {str(k): v for k, v in mapping.items()}
    return {}


def _as_list(obj: object) -> list[object]:
    """Return obj as a list, or [] if it is not a list."""
    if isinstance(obj, list):
        return list(cast("list[object]", obj))
    return []


def _normalize_model(raw_model: str | None) -> str:
    """Normalize a Gemini model name and fall back to the default if blank."""
    cleaned = (raw_model or "").strip()
    if cleaned.startswith("models/"):
        cleaned = cleaned[len("models/") :].strip()
    return cleaned or DEFAULT_GEMINI_MODEL


@final
@dataclass
class TranslationResult:
    text: str
    source: str  # "Gemini AI" or "offline simplifier"
    note: str = ""


@final
class AITranslator:
    API_URL: Final[str] = (
        "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    )
    api_key: str
    model: str
    timeout: int
    session: requests.Session

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        timeout: int = 45,
        session: requests.Session | None = None,
    ) -> None:
        raw_key = api_key if api_key is not None else os.getenv("GEMINI_API_KEY", "")
        self.api_key = raw_key.strip()
        raw_model = model if model is not None else os.getenv("GEMINI_MODEL")
        self.model = _normalize_model(raw_model)
        self.timeout = timeout
        self.session = session or requests.Session()

    @property
    def available(self) -> bool:
        return bool(self.api_key.strip())

    def build_prompt(self, med: Medication) -> str:
        sections = "\n\n".join(
            f"### {title}\n{text}" for title, text in med.sections.items() if text
        )
        return (
            "You are helping an ordinary person understand an official U.S. FDA drug label.\n"
            + f"Medication: {med.display_name}\n\n"
            + "Rewrite the label below in simple, everyday English (about a 12-year-old reading level).\n"
            + "Rules:\n"
            + "- Use these headings: What it is for, How to take it, Important warnings, Possible side effects.\n"
            + "- Short bullet points. Explain any medical word you must keep.\n"
            + "- Use ONLY information in the label. Do not add doses, advice or facts that are not there.\n"
            + "- Keep every serious warning; put the most serious first.\n"
            + "- If a section is missing from the label, say it was not provided.\n"
            + "- End with: 'Always check with a doctor or pharmacist before starting or changing a medicine.'\n\n"
            + f"FDA LABEL:\n{sections}"
        )

    def translate(self, med: Medication) -> TranslationResult:
        """Return a TranslationResult. Never raises: falls back offline on any AI error."""
        if not self.available:
            return TranslationResult(
                self.simplify_offline(med),
                "offline simplifier",
                "No Gemini API key set, so a basic offline simplifier was used.",
            )
        try:
            return TranslationResult(self._call_gemini(self.build_prompt(med)), "Gemini AI")
        except TranslationError as exc:
            return TranslationResult(
                self.simplify_offline(med),
                "offline simplifier",
                f"Gemini was unavailable ({exc}). A basic offline simplifier was used instead.",
            )

    def _call_gemini(self, prompt: str) -> str:
        active_model = _normalize_model(self.model)
        url = self.API_URL.format(model=active_model)
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.2},
        }
        headers = {"x-goog-api-key": self.api_key.strip(), "Content-Type": "application/json"}

        try:
            response = self.session.post(url, json=payload, headers=headers, timeout=self.timeout)
        except requests.exceptions.Timeout as exc:
            raise TranslationError("request timed out") from exc
        except requests.exceptions.RequestException as exc:
            raise TranslationError("network error") from exc

        if response.status_code in (400, 401, 403):
            raise TranslationError("API key rejected or request invalid")
        if response.status_code == 404:
            raise TranslationError(f"model '{active_model}' not found (HTTP 404)")
        if response.status_code == 429:
            raise TranslationError("rate limit reached")
        if not response.ok:
            raise TranslationError(f"HTTP {response.status_code}")

        try:
            raw_json = cast("object", response.json())
            root = _as_str_dict(raw_json)
            candidates = _as_list(root.get("candidates"))
            first_candidate = _as_str_dict(candidates[0])
            content = _as_str_dict(first_candidate.get("content"))
            parts = _as_list(content.get("parts"))
            text = "".join(
                str(_as_str_dict(p).get("text") or "") for p in parts
            ).strip()
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise TranslationError("unexpected response (it may have been blocked)") from exc

        if not text:
            raise TranslationError("empty response")
        return text

    @staticmethod
    def simplify_offline(med: Medication, sentences_per_section: int = 3) -> str:
        """Rule-based fallback: first few sentences of each section with jargon replaced."""
        out: list[str] = []
        for title, text in med.sections.items():
            out.append(f"**{title}**")
            if not text:
                out.append("- Not provided on this label.")
                continue
            for sentence in split_sentences(text)[:sentences_per_section]:
                for pattern, plain in JARGON.items():
                    sentence = re.sub(
                        rf"\b{pattern}\b",
                        lambda m, p=plain: _match_case(m.group(0), p),
                        sentence,
                        flags=re.IGNORECASE,
                    )
                cleaned_sentence = sentence.lstrip("- ")
                if cleaned_sentence:
                    out.append(f"- {cleaned_sentence[:1].upper()}{cleaned_sentence[1:]}")
        out.append("\nAlways check with a doctor or pharmacist before starting or changing a medicine.")
        return "\n".join(out)


def _match_case(original: str, replacement: str) -> str:
    """Keep a capital letter if the word being replaced started with one."""
    return replacement[:1].upper() + replacement[1:] if original[:1].isupper() else replacement