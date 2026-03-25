import os
import threading
from datetime import datetime

from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS

from translator.engine import TranslationEngine

app = Flask(__name__, static_folder="static")
CORS(app)

# Estado global compartilhado
_state = {
    "status": "idle",
    "file": "",
    "progress": 0,
    "current": 0,
    "total": 0,
    "translated": 0,
    "skipped": 0,
    "eta_seconds": 0,
    "log": [],
    "error": "",
    # Batch
    "batch_index": 0,
    "batch_total": 0,
    "batch_files": [],
}
_state_lock = threading.Lock()
_stop_event = threading.Event()
_engine_thread = None


def _update_progress(
    status=None,
    current=None,
    total=None,
    translated=None,
    skipped=None,
    eta_seconds=None,
    error="",
):
    with _state_lock:
        if status is not None:
            _state["status"] = status
        if current is not None:
            _state["current"] = current
        if total is not None:
            _state["total"] = total
            _state["progress"] = int((current if current is not None else _state["current"]) / total * 100) if total > 0 else 0
        if translated is not None:
            _state["translated"] = translated
        if skipped is not None:
            _state["skipped"] = skipped
        if eta_seconds is not None:
            _state["eta_seconds"] = eta_seconds
        if error:
            _state["error"] = error


def _add_log(message: str, level: str = "info"):
    timestamp = datetime.now().strftime("%H:%M:%S")
    entry = {"time": timestamp, "msg": message, "level": level}
    with _state_lock:
        _state["log"].append(entry)
        if len(_state["log"]) > 200:
            _state["log"] = _state["log"][-200:]


def _run_batch(file_paths: list[str]):
    """Processa múltiplos arquivos em sequência."""
    total_files = len(file_paths)

    def _batch_progress_callback(**kwargs):
        """Intercepta status='done' de arquivos individuais para não parar o polling."""
        if kwargs.get("status") == "done" or kwargs.get("status") == "error":
            # Dentro do batch, "done" de um arquivo vira "running" para o lote continuar
            kwargs["status"] = "running"
        _update_progress(**kwargs)

    for idx, file_path in enumerate(file_paths):
        if _stop_event.is_set():
            _add_log("Lote interrompido pelo usuário.", level="warn")
            _update_progress(status="stopped")
            return

        # Atualiza estado do batch
        with _state_lock:
            _state["batch_index"] = idx + 1
            _state["file"] = os.path.basename(file_path)
            _state["progress"] = 0
            _state["current"] = 0
            _state["total"] = 0
            _state["translated"] = 0
            _state["skipped"] = 0
            _state["eta_seconds"] = 0
            _state["error"] = ""

        _add_log(f"━━━ Arquivo {idx + 1}/{total_files}: {os.path.basename(file_path)} ━━━")

        engine = TranslationEngine(
            file_path=file_path,
            progress_callback=_batch_progress_callback,
            log_callback=_add_log,
            stop_event=_stop_event,
        )

        try:
            engine._run()
        except Exception as e:
            _add_log(f"ERRO no arquivo {os.path.basename(file_path)}: {e}", level="error")
            # Continua para o próximo arquivo
            continue

        _add_log(f"✓ {os.path.basename(file_path)} concluído!")

    if not _stop_event.is_set():
        _add_log(f"Lote concluído! {total_files} arquivos processados.")
        _update_progress(status="done")


# ─── Rotas ─────────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.route("/pick-file", methods=["POST"])
def pick_file():
    """Abre diálogo nativo do Windows para selecionar arquivo .docx."""
    try:
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        root.wm_attributes("-topmost", 1)
        file_path = filedialog.askopenfilename(
            title="Selecionar documento para traduzir",
            filetypes=[("Documentos Word", "*.docx")],
        )
        root.destroy()
        return jsonify({"path": file_path or ""})
    except Exception as e:
        return jsonify({"path": "", "error": str(e)}), 500


@app.route("/pick-folder", methods=["POST"])
def pick_folder():
    """Abre diálogo nativo do Windows para selecionar pasta com .docx."""
    try:
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        root.wm_attributes("-topmost", 1)
        folder = filedialog.askdirectory(title="Selecionar pasta com documentos")
        root.destroy()

        if not folder:
            return jsonify({"folder": "", "files": []})

        files = sorted([
            os.path.join(folder, f)
            for f in os.listdir(folder)
            if f.lower().endswith(".docx") and not f.startswith("~$")
        ])

        return jsonify({
            "folder": folder,
            "files": files,
            "names": [os.path.basename(f) for f in files],
        })
    except Exception as e:
        return jsonify({"folder": "", "files": [], "error": str(e)}), 500


@app.route("/start", methods=["POST"])
def start():
    global _engine_thread, _stop_event

    with _state_lock:
        if _state["status"] == "running":
            return jsonify({"error": "Tradução já em andamento."}), 400

    data = request.get_json()
    file_path = (data or {}).get("file_path", "").strip()

    if not file_path:
        return jsonify({"error": "Caminho do arquivo não informado."}), 400
    if not os.path.isfile(file_path):
        return jsonify({"error": "Arquivo não encontrado."}), 400
    if not file_path.lower().endswith(".docx"):
        return jsonify({"error": "O arquivo deve ser .docx"}), 400

    # Reset state
    with _state_lock:
        _state.update({
            "status": "running",
            "file": os.path.basename(file_path),
            "progress": 0,
            "current": 0,
            "total": 0,
            "translated": 0,
            "skipped": 0,
            "eta_seconds": 0,
            "log": [],
            "error": "",
            "batch_index": 1,
            "batch_total": 1,
            "batch_files": [os.path.basename(file_path)],
        })

    _stop_event = threading.Event()
    engine = TranslationEngine(
        file_path=file_path,
        progress_callback=_update_progress,
        log_callback=_add_log,
        stop_event=_stop_event,
    )
    _engine_thread = threading.Thread(target=engine.run, daemon=True)
    _engine_thread.start()

    return jsonify({"ok": True})


@app.route("/start-batch", methods=["POST"])
def start_batch():
    global _engine_thread, _stop_event

    with _state_lock:
        if _state["status"] == "running":
            return jsonify({"error": "Tradução já em andamento."}), 400

    data = request.get_json()
    file_paths = (data or {}).get("file_paths", [])

    if not file_paths:
        return jsonify({"error": "Nenhum arquivo informado."}), 400

    # Valida todos os arquivos
    valid = []
    for fp in file_paths:
        fp = fp.strip()
        if os.path.isfile(fp) and fp.lower().endswith(".docx"):
            valid.append(fp)

    if not valid:
        return jsonify({"error": "Nenhum arquivo .docx válido encontrado."}), 400

    # Reset state
    with _state_lock:
        _state.update({
            "status": "running",
            "file": os.path.basename(valid[0]),
            "progress": 0,
            "current": 0,
            "total": 0,
            "translated": 0,
            "skipped": 0,
            "eta_seconds": 0,
            "log": [],
            "error": "",
            "batch_index": 0,
            "batch_total": len(valid),
            "batch_files": [os.path.basename(f) for f in valid],
        })

    _stop_event = threading.Event()
    _engine_thread = threading.Thread(target=_run_batch, args=(valid,), daemon=True)
    _engine_thread.start()

    return jsonify({"ok": True, "count": len(valid)})


@app.route("/stop", methods=["POST"])
def stop():
    _stop_event.set()
    return jsonify({"ok": True})


@app.route("/status", methods=["GET"])
def status():
    with _state_lock:
        return jsonify(dict(_state))
