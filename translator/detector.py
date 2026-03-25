from lingua.lingua import Language, LanguageDetectorBuilder

# Carrega apenas os idiomas relevantes — muito menor que carregar todos
_LANGUAGES = [
    Language.PORTUGUESE,
    Language.SPANISH,
    Language.ENGLISH,
    Language.GERMAN,
    Language.FRENCH,
    Language.HEBREW,
    Language.LATIN,
]

# Detector singleton — construído uma vez ao importar o módulo
_detector = LanguageDetectorBuilder.from_languages(*_LANGUAGES).build()


def is_portuguese(text: str, target_lang: str = None) -> bool:
    """
    Retorna True se o texto for português, usando lingua (alta precisão
    para distinguir idiomas similares como PT e ES).
    """
    cleaned = text.strip()
    if len(cleaned) < 10:
        return False
    if not any(c.isalpha() for c in cleaned):
        return False

    # Confiança do lingua para português
    pt_confidence = _detector.compute_language_confidence(cleaned, Language.PORTUGUESE)

    if pt_confidence < 0.5:
        return False

    # Se há um idioma de destino, verifica se ele tem confiança maior que PT
    if target_lang:
        lang_map = {
            "es": Language.SPANISH,
            "en": Language.ENGLISH,
            "de": Language.GERMAN,
            "fr": Language.FRENCH,
        }
        target_language = lang_map.get(target_lang)
        if target_language:
            target_confidence = _detector.compute_language_confidence(cleaned, target_language)
            if target_confidence > pt_confidence:
                return False

    return pt_confidence >= 0.5
