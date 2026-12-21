"""Medication Information Translator Streamlit app.

Run with: streamlit run app.py
"""

import os
from typing import Final, cast
import streamlit as st
from medtranslator import (
    AITranslator,
    DrugNotFoundError,
    EmptyFieldsError,
    FDAClient,
    HistoryError,
    InvalidDrugNameError,
    MedAppError,
    Medication,
    NetworkError,
    SearchHistory,
    lookup,
)

LANGUAGE_OPTIONS: Final[list[str]] = [
    "Simple English",
    "Spanish",
    "French",
    "Chinese",
    "Hausa",
    "Yoruba",
    "Igbo",
]

st.set_page_config(
    page_title="Medication Information Translator",
    page_icon="\U0001F48A",
    layout="wide",
)


@st.cache_resource
def get_services() -> tuple[FDAClient, AITranslator, SearchHistory]:
    return (
        FDAClient(api_key=os.getenv("OPENFDA_API_KEY")),
        AITranslator(),
        SearchHistory(),
    )


fda, translator, history = get_services()

# --- Sidebar: settings + history ---
with st.sidebar:
    _ = st.header("Settings")
    if not os.getenv("GEMINI_API_KEY"):
        key = st.text_input(
            "Gemini API key",
            type="password",
            placeholder="Paste your Gemini API key",
            help="Free key from Google AI Studio. Without one, a basic offline simplifier is used.",
        )
        translator.api_key = str(key).strip()
        _ = st.caption("Leave blank to use offline simplifier.")
    _ = st.caption(
        "AI: "
        + ("Gemini connected :white_check_mark:" if translator.available else "offline simplifier")
    )
    recall_years = st.slider("Check recalls from the last ... years", 1, 10, 3)

    _ = st.header("Search history")
    entries: list[dict[str, object]] = []
    try:
        entries = history.load()
    except HistoryError as exc:
        _ = st.warning(str(exc))

    if not entries:
        _ = st.caption("No searches yet.")
    for i, e in enumerate(entries[:15]):
        flag = " :warning:" if e.get("recall_count") else ""
        entry_name = str(e.get("name") or e.get("query") or "")
        entry_query = str(e.get("query") or "")
        entry_lang = str(e.get("language") or "Simple English")
        searched_date = str(e.get("searched_at") or "").replace("T", " ")[:19]
        label = f"{entry_name}{flag} · {entry_lang} ({searched_date})"
        if st.button(label, key=f"hist_{i}", use_container_width=True):
            st.session_state["query"] = entry_query
            st.session_state["target_language"] = (
                entry_lang if entry_lang in LANGUAGE_OPTIONS else "Simple English"
            )
            st.session_state["run_search"] = True
    if entries and st.button(":wastebasket: Clear history"):
        history.clear()
        st.rerun()

# --- Search ---
_ = st.title(":pill: Medication Information Translator")
_ = st.caption(
    "Official U.S. FDA drug information, rewritten in everyday language. "
    + "For information only - always follow your doctor's or pharmacist's advice."
)

_ = st.write("Enter medication name:")
_ = st.text_input(
    label="Enter medication name:",
    key="query",
    placeholder="Amoxicillin",
    label_visibility="collapsed",
)

_ = st.write("Translate to:")
_ = st.selectbox(
    label="Translate to:",
    options=LANGUAGE_OPTIONS,
    index=0,
    key="target_language",
    label_visibility="collapsed",
)

submitted = st.button("Translate", type="secondary")

run_search = bool(cast(object, st.session_state.pop("run_search", False)))
if submitted or run_search:
    try:
        with st.spinner("Fetching FDA label, checking recalls and simplifying..."):
            raw_query = str(st.session_state.get("query") or "")
            selected_lang = str(st.session_state.get("target_language") or "Simple English")
            med_result = lookup(raw_query, fda, translator, int(recall_years))

            # Re-translate with Gemini when a non-English target language is chosen.
            if selected_lang != "Simple English":
                if translator.available:
                    lang_prompt = (
                        f"Translate and rewrite the following medication summary into clear, "
                        + f"everyday {selected_lang}. Keep all medical facts and safety warnings "
                        + "accurate and do not invent doses or advice.\n\n"
                        + med_result.simplified
                    )
                    try:
                        med_result.simplified = translator._call_gemini(  # pyright: ignore[reportPrivateUsage]
                            lang_prompt
                        )
                    except Exception:
                        med_result.translation_note = (
                            f"Could not translate into {selected_lang}; showing Simple English instead."
                        )
                else:
                    med_result.translation_note = (
                        f"Offline simplifier supports Simple English only. "
                        + f"Add a Gemini API key in the sidebar to translate into {selected_lang}."
                    )

            st.session_state["med"] = med_result
            st.session_state["result_language"] = selected_lang
            try:
                _ = history.add(med_result)
            except HistoryError as exc:
                _ = st.warning(f"Results shown, but history was not saved: {exc}")
            st.rerun()  # refresh so the sidebar history shows this search
    except InvalidDrugNameError as exc:
        _ = st.error(str(exc))
    except DrugNotFoundError as exc:
        _ = st.warning(str(exc))
    except EmptyFieldsError as exc:
        _ = st.warning(str(exc))
    except NetworkError as exc:
        _ = st.error(f":globe_with_meridians: {exc}")
    except MedAppError as exc:
        _ = st.error(f"Something went wrong: {exc}")

# --- Results ---
raw_med: object = st.session_state.get("med")
if raw_med is not None:
    med = cast(Medication, raw_med)
    result_lang = str(st.session_state.get("result_language") or "Simple English")

    # Recall warning comes first: it is the most safety-critical thing on the page.
    if med.recall_error:
        _ = st.warning(f"Recall check could not be completed: {med.recall_error}")
    elif med.has_recalls:
        first_recall = med.recalls[0]
        _ = st.error(
            f":warning: Recall found (last {med.recall_years} years): "
            + f":warning: RECALL ALERT: {first_recall.reason} - {first_recall.report_date}"
        )
        if len(med.recalls) > 1:
            recall_rows: list[dict[str, str]] = [
                {
                    "Date": r.report_date,
                    "Class": r.classification,
                    "Severity": r.severity,
                    "Status": r.status,
                    "Firm": r.recalling_firm,
                    "Reason": r.reason,
                    "Product": r.product_description,
                }
                for r in med.recalls
            ]
            _ = st.dataframe(  # pyright: ignore[reportUnknownMemberType]
                recall_rows, use_container_width=True, hide_index=True
            )
    else:
        _ = st.success(
            f":white_check_mark: No FDA recall notices found in the last {med.recall_years} year(s)."
        )

    _ = st.subheader(f"Result for {med.display_name} in {result_lang}")
    meta_parts = [x for x in [med.manufacturer, med.route] if x]
    if meta_parts:
        _ = st.caption(" | ".join(meta_parts))

    _ = st.caption(f"Rewritten by {med.simplified_by}")
    if med.translation_note:
        _ = st.info(med.translation_note)
    _ = st.markdown(med.simplified)

    if med.warning_keywords:
        keyword_tags = " ".join(f"`{w}`" for w in med.warning_keywords)
        _ = st.markdown("**Warning keywords on the label:** " + keyword_tags)

    _ = st.markdown("### Original FDA label text")
    for title, text in med.sections.items():
        with st.expander(title + ("" if text else " - not provided")):
            _ = st.write(text or "This label does not include this section.")

    col1, col2 = st.columns(2)
    with col1:
        _ = st.download_button(
            ":arrow_down: Download report",
            med.to_report(),
            file_name=f"{med.query.replace(' ', '_')}_report.md",
            mime="text/markdown",
        )
    with col2:
        if st.button(":floppy_disk: Save report to reports/ folder"):
            try:
                saved_path = history.save_report(med)
                _ = st.success(f"Saved to {saved_path}")
            except HistoryError as exc:
                _ = st.error(str(exc))