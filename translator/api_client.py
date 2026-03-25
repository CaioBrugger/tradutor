import os
import re
import time
import requests

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

LANGUAGE_NAMES = {
    "en": "English",
    "es": "Spanish",
    "de": "German",
    "fr": "French",
}

SYSTEM_PROMPT = """You are a professional translator specializing in Portuguese to {language} translation. You will receive text with formatting tags.

YOUR TASK: Rewrite the ENTIRE text in fluent, natural {language}. Every single Portuguese word, phrase, and sentence MUST be fully translated to {language}. The output must read as if it were originally written in {language}.

STRICT RULES:
1. Translate ALL Portuguese text to {language} — every word, every sentence. Do NOT leave any Portuguese words in the output.
2. Words already in English, Hebrew, Latin, Greek, or other non-Portuguese/non-{language} languages: keep them EXACTLY as written.
3. Maintain all tags [P1][/P1], [R1][/R1] etc. exactly as they appear — same structure, same numbers, same order.
4. Do not add explanations, notes, or any extra text.
5. Return ONLY the translated content with the exact same tag structure.
6. Preserve all punctuation, spacing, and line breaks within the tags.
7. Even if Portuguese and {language} share similar words, you MUST translate to the correct {language} form. Do not assume cognates are the same."""


def translate_batch(paragraphs: list[tuple[int, str]], target_lang: str) -> dict[int, str]:
    """
    Recebe lista de (para_idx, tagged_text) e retorna dict {para_idx: translated_tagged_text}.
    Faz 1 chamada de API por bloco.
    """
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        raise ValueError("OPENROUTER_API_KEY não configurada. Verifique o arquivo .env.")
    model = os.getenv("MODEL", "google/gemini-2.0-flash-exp:free")
    language_name = LANGUAGE_NAMES.get(target_lang, target_lang)

    # Monta prompt com parágrafos marcados
    prompt_parts = []
    idx_map = {}  # p_idx (1-based) → para_idx original
    for p_idx, (para_idx, tagged_text) in enumerate(paragraphs, start=1):
        prompt_parts.append(f"[P{p_idx}]\n{tagged_text}\n[/P{p_idx}]")
        idx_map[p_idx] = para_idx

    user_prompt = "\n\n".join(prompt_parts)

    system = SYSTEM_PROMPT.format(language=language_name)

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "HTTP-Referer": "http://localhost:5000",
    }
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.1,
    }

    max_retries = 3
    for attempt in range(max_retries):
        try:
            resp = requests.post(OPENROUTER_URL, json=payload, headers=headers, timeout=120)
            if resp.status_code == 429:
                if attempt == max_retries - 1:
                    raise Exception(f"Rate limit (429) após {max_retries} tentativas.")
                wait = 10 * (attempt + 1)
                time.sleep(wait)
                continue
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"]
            return _parse_batch_response(content, idx_map)
        except requests.exceptions.Timeout:
            if attempt == max_retries - 1:
                raise
            time.sleep(5)
        except Exception:
            if attempt == max_retries - 1:
                raise
            time.sleep(3 * (attempt + 1))

    return {}


def _parse_batch_response(content: str, idx_map: dict) -> dict[int, str]:
    """
    Extrai cada [Px]...[/Px] da resposta e mapeia ao para_idx original.
    """
    results = {}
    for p_idx, para_idx in idx_map.items():
        pattern = rf"\[P{p_idx}\](.*?)\[/P{p_idx}\]"
        match = re.search(pattern, content, re.DOTALL)
        if match:
            results[para_idx] = match.group(1).strip()
        else:
            # Fallback: se só há 1 parágrafo e a tag sumiu, usa o conteúdo inteiro
            if len(idx_map) == 1:
                results[para_idx] = content.strip()
    return results
