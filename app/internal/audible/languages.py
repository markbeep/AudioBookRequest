"""Languages exposed by the Audible catalog API.

Audible returns the language of a product in its ``language`` field as a
lowercase English name, for example ``german`` or ``english``.
"""

AUDIBLE_LANGUAGES: dict[str, str] = {
    "afrikaans": "Afrikaans",
    "arabic": "Arabic",
    "bulgarian": "Bulgarian",
    "catalan": "Catalan",
    "chinese": "Chinese",
    "croatian": "Croatian",
    "czech": "Czech",
    "danish": "Danish",
    "dutch": "Dutch",
    "english": "English",
    "estonian": "Estonian",
    "finnish": "Finnish",
    "french": "French",
    "german": "German",
    "greek": "Greek",
    "hebrew": "Hebrew",
    "hindi": "Hindi",
    "hungarian": "Hungarian",
    "icelandic": "Icelandic",
    "indonesian": "Indonesian",
    "italian": "Italian",
    "japanese": "Japanese",
    "korean": "Korean",
    "latvian": "Latvian",
    "lithuanian": "Lithuanian",
    "malay": "Malay",
    "norwegian": "Norwegian",
    "polish": "Polish",
    "portuguese": "Portuguese",
    "romanian": "Romanian",
    "russian": "Russian",
    "serbian": "Serbian",
    "slovak": "Slovak",
    "slovenian": "Slovenian",
    "spanish": "Spanish",
    "swedish": "Swedish",
    "thai": "Thai",
    "turkish": "Turkish",
    "ukrainian": "Ukrainian",
    "vietnamese": "Vietnamese",
}


def clean_language(language: str | None) -> str | None:
    """Normalises a language input. Empty values mean any language."""
    if language is None:
        return None
    cleaned = language.strip().lower()
    return cleaned or None


def is_supported_language(language: str) -> bool:
    return language in AUDIBLE_LANGUAGES
