import argparse
from pathlib import Path
import secrets
from threading import Timer
import webbrowser

import uvicorn

from .api import create_app


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8427)
    parser.add_argument("--no-open", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    token = secrets.token_urlsafe(32)
    app = create_app(frontend=root / "web" / "out", token=token)
    if not args.no_open:
        Timer(1.5, webbrowser.open, args=[f"http://127.0.0.1:{args.port}/#session={token}"]).start()
    uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False)


if __name__ == "__main__":
    main()
