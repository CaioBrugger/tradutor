import re


def mark_runs(runs) -> tuple[str, dict]:
    """
    Marca os runs de um parágrafo com tags numeradas.
    Retorna o texto marcado e um mapa {r_idx: run_index}.

    Exemplo:
      runs: ["O Senhor ", "disse", " ao povo"]
      saída: "[R1]O Senhor [/R1][R2]disse[/R2][R3] ao povo[/R3]", {1:0, 2:1, 3:2}
    """
    tagged_parts = []
    run_map = {}
    r_idx = 1
    for i, run in enumerate(runs):
        if run.text:
            tagged_parts.append(f"[R{r_idx}]{run.text}[/R{r_idx}]")
            run_map[r_idx] = i
            r_idx += 1
    return "".join(tagged_parts), run_map


def reconstruct_runs(runs, translated_tagged: str, run_map: dict) -> bool:
    """
    Aplica o texto traduzido (com tags) de volta aos runs originais,
    preservando toda a formatação de cada run.
    Retorna True se bem-sucedido, False se as tags estiverem corrompidas.
    """
    success = True
    for r_idx, run_i in run_map.items():
        pattern = rf"\[R{r_idx}\](.*?)\[/R{r_idx}\]"
        match = re.search(pattern, translated_tagged, re.DOTALL)
        if match:
            runs[run_i].text = match.group(1)
        else:
            success = False

    if not success:
        fallback_reconstruct(runs, translated_tagged, run_map)

    return success


def fallback_reconstruct(runs, translated_text: str, run_map: dict):
    """
    Fallback quando as tags são corrompidas pela IA.
    Remove todas as tags e coloca o texto limpo no primeiro run,
    zerando os demais.
    """
    clean_text = re.sub(r"\[/?R\d+\]", "", translated_text).strip()
    if not run_map:
        return
    first_run_i = list(run_map.values())[0]
    runs[first_run_i].text = clean_text
    for r_idx, run_i in run_map.items():
        if run_i != first_run_i:
            runs[run_i].text = ""
