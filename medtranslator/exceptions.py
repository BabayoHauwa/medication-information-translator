"""Custom exceptions so the UI can show a clear, specific message for each failure."""


class MedAppError(Exception):
    """Base class for every error raised by this app."""


class InvalidDrugNameError(MedAppError):
    """The text typed by the user is not a plausible medication name."""


class DrugNotFoundError(MedAppError):
    """openFDA has no label for this medication."""


class NetworkError(MedAppError):
    """No internet connection, DNS failure or timeout."""


class APIError(MedAppError):
    """The API answered, but with an error status or unreadable data."""


class EmptyFieldsError(MedAppError):
    """A label was found but none of the fields we need contain text."""


class TranslationError(MedAppError):
    """The AI service could not produce a plain-language version."""


class HistoryError(MedAppError):
    """The search history or report file could not be read or written."""