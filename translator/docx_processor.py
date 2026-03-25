from docx import Document
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph


def collect_all_paragraphs(doc: Document) -> list:
    """
    Coleta todos os parágrafos do documento em ordem:
    body principal → tabelas → cabeçalhos → rodapés → caixas de texto.
    Retorna lista de objetos Paragraph.
    """
    paragraphs = []

    # 1. Parágrafos do body principal
    for para in doc.paragraphs:
        paragraphs.append(para)

    # 2. Parágrafos dentro de tabelas (evita duplicatas de células mescladas)
    seen_cells = set()
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                cell_id = id(cell._tc)
                if cell_id in seen_cells:
                    continue
                seen_cells.add(cell_id)
                for para in cell.paragraphs:
                    paragraphs.append(para)

    # 3. Cabeçalhos e rodapés de cada seção
    for section in doc.sections:
        for para in section.header.paragraphs:
            paragraphs.append(para)
        for para in section.footer.paragraphs:
            paragraphs.append(para)

    # 4. Caixas de texto (text boxes via XML)
    for txbx in doc.element.body.iter(qn("w:txbxContent")):
        for p_elem in txbx.iter(qn("w:p")):
            # Evita duplicatas (alguns p_elem já foram coletados)
            para = Paragraph(p_elem, doc.element.body)
            # Verifica se não é uma repetição de parágrafo do body
            if p_elem not in [p._p for p in doc.paragraphs]:
                paragraphs.append(para)

    return paragraphs


def get_blocks(paragraphs: list, start_index: int, block_size_words: int) -> list[list[int]]:
    """
    Agrupa índices de parágrafos em blocos de ~block_size_words palavras.
    Começa a partir de start_index.
    """
    blocks = []
    current_block = []
    current_words = 0

    for i in range(start_index, len(paragraphs)):
        para = paragraphs[i]
        word_count = len(para.text.split())
        current_block.append(i)
        current_words += max(word_count, 1)

        if current_words >= block_size_words:
            blocks.append(current_block)
            current_block = []
            current_words = 0

    if current_block:
        blocks.append(current_block)

    return blocks


def detect_target_language(file_path: str) -> str | None:
    """
    Detecta o idioma de destino pelo sufixo do nome do arquivo.
    Ex: 'LOGOS_1 - Josué_EN.docx' → 'en'
    """
    import os
    name = os.path.splitext(os.path.basename(file_path))[0]
    suffix_map = {
        "_EN": "en",
        "_ES": "es",
        "_DE": "de",
        "_FR": "fr",
    }
    for suffix, lang in suffix_map.items():
        if name.upper().endswith(suffix):
            return lang
    return None
