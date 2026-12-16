# 💊 Medication Information Translator

Type a medication name. The app gets the official U.S. FDA label (uses, warnings, side effects and directions) and uses Gemini AI to rewrite it in simple everyday language. It also checks recent FDA recall notices and warns you if the medication appears on one. Every search is saved to a local file so you can view your history later.

**Stack:** Python, Streamlit, Requests, JSON, Gemini API
**APIs:** openFDA Drug Labeling API, openFDA Recall/Enforcement API, Gemini API

## Setup

```bash
python -m venv venv
venv\Scripts\activate        
pip freeze > requirements.txt
```

Get a free Gemini API key from Google AI Studio (https://aistudio.google.com/apikey). Then either paste it into the app's sidebar, or set it before running:

```bash
set GEMINI_API_KEY=your_key_here       
export GEMINI_API_KEY=your_key_here     
```

Optional settings:
- `GEMINI_MODEL`: the default is `gemini-2.5-flash`. Change it if Google renames or retires that model.
- `OPENFDA_API_KEY`: a free openFDA key that raises the daily request limit.

## Run

```bash
streamlit run app.py
```

Run the tests (no internet or API key needed):

```bash
python -m unittest discover tests -v
```

## Project structure

```
app.py                      Streamlit user interface
medtranslator/
  models.py                 Medication and Recall classes
  fda_client.py             FDAClient: openFDA label and recall requests
  ai_translator.py          AITranslator: Gemini plain-language rewrite, with offline fallback
  history.py                SearchHistory: JSON history file and saved reports
  text_utils.py             Regular expressions: validate, clean, extract keywords
  exceptions.py             Custom exception classes
tests/test_core.py          15 unit tests using fake API responses
data/search_history.json    created automatically
reports/                    saved reports (Markdown)
```

## Team roles

| Member | Focus | Files |
|---|---|---|
| **Member 1** | Data and safety: openFDA requests, regex cleanup, custom errors, data classes | `fda_client.py`, `text_utils.py`, `exceptions.py`, `models.py` |
| **Member 2** | AI and quality: Gemini rewrite, offline fallback, `lookup()`, 15 unit tests | `ai_translator.py`, `__init__.py`, `test_core.py` |
| **Member 3** | Interface and storage: Streamlit screen, search history, reports | `app.py`, `history.py`, `requirements.txt` |

## How it works

1. The user types a medication name in `app.py`.
2. `lookup()` (in `medtranslator/__init__.py`) validates the name, fetches the label and recalls from openFDA, and rewrites the label in plain language.
3. The result is shown with any recall warning first, then saved to the search history.

## Keep your API key private

Never put your Gemini key in the code, a screenshot or GitHub. Use the sidebar box or an environment variable. `.gitignore` already excludes `.env`, `data/` and `reports/`. The app does not load `.env` by itself, so set the variable in your terminal as shown above.

## How the required Python concepts are applied

| Concept | Where it is used |
|---|---|
| **File handling** | `SearchHistory` reads and writes `data/search_history.json`. It writes to a temporary file first and then swaps it in, so a crash can't leave a half-written file. A damaged file is backed up and the history starts again. `save_report()` writes Markdown reports to `reports/`. |
| **Exception handling** | Custom exceptions in `exceptions.py`: `InvalidDrugNameError`, `DrugNotFoundError` (openFDA 404), `NetworkError` (timeouts and no connection), `APIError` (rate limits, bad JSON), `EmptyFieldsError`, `TranslationError` and `HistoryError`. Each one shows its own message in the UI. If the recall check fails, the label is still shown. If Gemini fails, the app uses the offline simplifier instead. |
| **Regular expressions** | `text_utils.py` validates medication names, which also blocks query injection. It removes label headings, cross-references such as `[see Warnings (5.1)]` and section numbers, and turns bullet symbols into a clean list. It extracts warning keywords such as alcohol, bleeding and pregnancy. `ai_translator.py` uses regex to swap medical words for everyday ones in the offline mode. |
| **OOP** | The classes `Medication`, `Recall`, `FDAClient`, `AITranslator` and `SearchHistory` each have one job. Dataclasses are used for the data, with properties (`display_name`, `has_recalls`, `severity`) and methods (`to_report`, `missing_sections`). Services are injectable, so the tests can pass in fake HTTP sessions. |

## Notes and limitations

- openFDA covers U.S. products. Some names differ in other countries (for example, paracetamol is listed as acetaminophen), so search the U.S. generic name if nothing is found.
- The recall check matches the product description, so a recall can be for a particular strength, manufacturer or lot. Always compare the lot number on your pack.
- The AI is told to use only what is on the label, but it can still make mistakes. The original FDA text is always shown below the summary so you can check it.
- For information only. This app is not medical advice.