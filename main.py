"""Start PRISM:  python main.py   (then open http://127.0.0.1:8000)"""

import sys
import threading
import webbrowser

import uvicorn

import config
from server.app import app


def main() -> None:
    url = f"http://{config.HOST}:{config.PORT}"
    print(f"\n  PRISM is running at {url}")
    ready = ", ".join(config.PROVIDERS_READY) or "NONE - add a key to prism/.env (see .env.example)"
    print(f"    model: {config.LLM_MODEL}   providers with a key: {ready}\n")
    if "--no-browser" not in sys.argv:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host=config.HOST, port=config.PORT, log_level="warning")


if __name__ == "__main__":
    main()
