import os
import threading
import webbrowser

from dotenv import load_dotenv

load_dotenv()

from web.server import app

PORT = int(os.getenv("PORT", "5000"))


def open_browser():
    webbrowser.open(f"http://localhost:{PORT}")


if __name__ == "__main__":
    print(f"Iniciando servidor em http://localhost:{PORT}")
    print("Pressione Ctrl+C para encerrar.\n")
    threading.Timer(1.2, open_browser).start()
    app.run(host="0.0.0.0", port=PORT, debug=False, use_reloader=False)
