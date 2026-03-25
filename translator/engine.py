import os
import shutil
import tempfile
import time
import threading
from datetime import datetime

from docx import Document

from .detector import is_portuguese
from .formatter import mark_runs, reconstruct_runs
from .api_client import translate_batch
from . import checkpoint
from .docx_processor import collect_all_paragraphs, get_blocks, detect_target_language

BLOCK_SIZE = int(os.getenv("BLOCK_SIZE", "400"))

# Drives que podem causar conflitos de sync (Google Drive, OneDrive, etc.)
SYNC_DRIVES = ('g:', 'h:', 'i:', 'j:', 'k:', 'y:', 'z:')


class TranslationEngine:
    def __init__(self, file_path: str, progress_callback, log_callback, stop_event: threading.Event):
        self.file_path = file_path
        self.progress_callback = progress_callback
        self.log_callback = log_callback
        self.stop_event = stop_event

    def run(self):
        try:
            self._run()
        except Exception as e:
            self.log_callback(f"ERRO FATAL: {e}", level="error")
            self.progress_callback(status="error", error=str(e))

    def _run(self):
        # 1. Detectar idioma de destino
        target_lang = detect_target_language(self.file_path)
        if not target_lang:
            raise ValueError(
                "Idioma de destino não reconhecido. O nome do arquivo deve terminar com _EN, _ES, _DE ou _FR."
            )

        lang_names = {"en": "Inglês", "es": "Espanhol", "de": "Alemão", "fr": "Francês"}
        self.log_callback(f"Idioma de destino: {lang_names[target_lang]}")

        # 2. Se o arquivo estiver em drive de sync (Google Drive, OneDrive),
        #    copia para pasta temp local para evitar conflitos de sincronização
        original_path = self.file_path
        work_path = self.file_path
        temp_dir = None

        drive = os.path.splitdrive(self.file_path)[0].lower()
        if drive in SYNC_DRIVES:
            temp_dir = tempfile.mkdtemp(prefix="tradutor_")
            filename = os.path.basename(self.file_path)
            work_path = os.path.join(temp_dir, filename)
            self.log_callback(
                f"Arquivo em drive de sync detectado. Copiando para pasta local temporária..."
            )
            shutil.copy2(original_path, work_path)
            # Checkpoint também vai para temp
            orig_cp = os.path.splitext(original_path)[0] + ".progress.json"
            temp_cp = os.path.splitext(work_path)[0] + ".progress.json"
            if os.path.exists(orig_cp):
                shutil.copy2(orig_cp, temp_cp)
            self.log_callback(f"Trabalhando em: {work_path}")

        try:
            self._translate(work_path, original_path, target_lang, lang_names)
        finally:
            if temp_dir:
                # Move arquivo traduzido de volta ao destino original
                if os.path.exists(work_path):
                    self.log_callback("Copiando arquivo traduzido de volta ao destino original...")
                    shutil.copy2(work_path, original_path)
                # Copia checkpoint de volta também
                temp_cp = os.path.splitext(work_path)[0] + ".progress.json"
                orig_cp = os.path.splitext(original_path)[0] + ".progress.json"
                if os.path.exists(temp_cp):
                    shutil.copy2(temp_cp, orig_cp)
                shutil.rmtree(temp_dir, ignore_errors=True)

    def _translate(self, work_path: str, original_path: str, target_lang: str, lang_names: dict):
        # Abrir documento
        try:
            doc = Document(work_path)
        except PermissionError:
            raise PermissionError(
                "Arquivo está aberto no Word. Feche-o antes de continuar."
            )

        # 3. Coletar todos os parágrafos
        self.log_callback("Coletando parágrafos do documento...")
        paragraphs = collect_all_paragraphs(doc)
        total = len(paragraphs)
        self.log_callback(f"Total de parágrafos encontrados: {total}")

        # 4. Verificar checkpoint
        cp = checkpoint.load(work_path)
        start_index = 0
        translated_count = 0
        skipped_count = 0

        if cp:
            start_index = cp.get("last_processed_index", 0) + 1
            translated_count = cp.get("translated_count", 0)
            skipped_count = cp.get("skipped_count", 0)
            self.log_callback(
                f"Checkpoint encontrado. Retomando do parágrafo {start_index}/{total}."
            )

        self.progress_callback(
            status="running",
            current=start_index,
            total=total,
            translated=translated_count,
            skipped=skipped_count,
        )

        # 5. Processar blocos
        blocks = get_blocks(paragraphs, start_index, BLOCK_SIZE)
        total_blocks = len(blocks)
        start_time = time.time()
        processed_since_start = 0

        for block_num, block_indices in enumerate(blocks, start=1):
            if self.stop_event.is_set():
                self.log_callback("Processo interrompido pelo usuário.")
                self.progress_callback(status="stopped")
                return

            # Coletar parágrafos portugueses do bloco
            pt_paragraphs = []
            for i in block_indices:
                para = paragraphs[i]
                if not para.runs or not para.text.strip():
                    continue
                if is_portuguese(para.text, target_lang=target_lang):
                    tagged, run_map = mark_runs(para.runs)
                    if tagged:
                        pt_paragraphs.append((i, tagged, para, run_map))
                else:
                    skipped_count += 1

            # Traduzir batch
            if pt_paragraphs:
                batch_input = [(i, tagged) for i, tagged, _, _ in pt_paragraphs]
                try:
                    translations = translate_batch(batch_input, target_lang)
                except Exception as e:
                    self.log_callback(f"Erro na API (bloco {block_num}): {e}", level="error")
                    translations = {}

                failed_paragraphs = []
                for i, tagged, para, run_map in pt_paragraphs:
                    if i in translations:
                        ok = reconstruct_runs(para.runs, translations[i], run_map)
                        if not ok:
                            self.log_callback(
                                f"  Tags corrompidas no §{i} — fallback aplicado.", level="warn"
                            )
                        translated_count += 1
                    else:
                        failed_paragraphs.append((i, tagged, para, run_map))

                # Retenta parágrafos que falharam, um por um
                for i, tagged, para, run_map in failed_paragraphs:
                    try:
                        retry_result = translate_batch([(i, tagged)], target_lang)
                        if i in retry_result:
                            ok = reconstruct_runs(para.runs, retry_result[i], run_map)
                            if not ok:
                                self.log_callback(
                                    f"  Tags corrompidas no §{i} (retry) — fallback aplicado.", level="warn"
                                )
                            translated_count += 1
                        else:
                            self.log_callback(f"  §{i} não traduzido após retry — mantido em português.", level="error")
                            skipped_count += 1
                    except Exception as e:
                        self.log_callback(f"  §{i} falhou no retry: {e} — mantido em português.", level="error")
                        skipped_count += 1

            # Salvar documento após cada bloco
            last_index = block_indices[-1]
            saved = False
            for save_attempt in range(3):
                try:
                    doc.save(work_path)
                    saved = True
                    break
                except PermissionError:
                    if save_attempt < 2:
                        self.log_callback(
                            f"Arquivo aberto no Word — aguardando 10s para tentar novamente (tentativa {save_attempt + 1}/3)...",
                            level="warn",
                        )
                        time.sleep(10)
                    else:
                        raise PermissionError(
                            "Não foi possível salvar o arquivo após 3 tentativas. Feche o arquivo no Word e tente novamente."
                        )

            # Salvar checkpoint
            checkpoint.save(
                work_path,
                {
                    "file_path": original_path,
                    "target_language": target_lang,
                    "total_paragraphs": total,
                    "last_processed_index": last_index,
                    "translated_count": translated_count,
                    "skipped_count": skipped_count,
                    "last_updated": datetime.now().isoformat(),
                },
            )

            # Calcular ETA
            processed_since_start += len(block_indices)
            elapsed = time.time() - start_time
            rate = processed_since_start / elapsed if elapsed > 0 else 1
            remaining = total - last_index - 1
            eta_seconds = int(remaining / rate) if rate > 0 else 0

            self.log_callback(
                f"Bloco {block_num}/{total_blocks} salvo "
                f"(§{last_index + 1}/{total} | "
                f"Traduzidos: {translated_count} | Ignorados: {skipped_count})"
            )
            self.progress_callback(
                status="running",
                current=last_index + 1,
                total=total,
                translated=translated_count,
                skipped=skipped_count,
                eta_seconds=eta_seconds,
            )

        # 6. Concluir
        checkpoint.delete(work_path)
        self.log_callback("Tradução concluída com sucesso!")
        self.progress_callback(
            status="done",
            current=total,
            total=total,
            translated=translated_count,
            skipped=skipped_count,
            eta_seconds=0,
        )
