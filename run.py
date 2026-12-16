"""Запуск FreeRadar: python run.py (сторінка відкриється в браузері сама)."""
import threading
import webbrowser

import uvicorn

from app.config import HOST, PORT

if __name__ == "__main__":
    url = f"http://{HOST}:{PORT}"
    print(f"\n  FreeRadar працює: {url}\n  Зупинити: Ctrl+C\n")
    threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    uvicorn.run("app.main:app", host=HOST, port=PORT, log_level="warning")
