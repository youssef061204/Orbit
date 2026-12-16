"""Launch the built app with temporary data and verify the dashboard in Chromium."""
from pathlib import Path
import socket
import tempfile
from threading import Thread
from time import sleep

from playwright.sync_api import sync_playwright
import uvicorn

from orbit.api import create_app


def main():
    frontend = Path(__file__).resolve().parents[1] / "web" / "out"
    if not (frontend / "index.html").exists():
        raise SystemExit("Build web first.")
    with tempfile.TemporaryDirectory() as temp:
        token = "orbit-isolated-smoke-test"
        with socket.socket() as connection:
            connection.bind(("127.0.0.1", 0))
            port = connection.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(
            create_app(Path(temp), frontend, token=token, headless=True), host="127.0.0.1", port=port))
        thread = Thread(target=server.run, daemon=True)
        thread.start()
        try:
            for _ in range(50):
                if server.started:
                    break
                sleep(0.1)
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                page = browser.new_page()
                page.goto(f"http://127.0.0.1:{port}/#session={token}")
                page.get_by_text("Local service online", exact=True).wait_for()
                page.get_by_role("button", name="Opportunities", exact=True).click()
                page.get_by_label("Role title").fill("Software engineering intern")
                page.get_by_label("Employer", exact=True).fill("Orbit smoke fixture")
                page.get_by_label("Application URL").fill("https://example.test/apply")
                page.get_by_role("button", name="Import listing").click()
                page.get_by_role("heading", name="Software engineering intern").wait_for()
                page.get_by_role("button", name="Track application").click()
                page.get_by_role("heading", name="Applications", exact=True).wait_for()
                page.get_by_role("button", name="Authorize employer and portal").wait_for()
                browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=10)
    print("Dashboard smoke test passed.")


if __name__ == "__main__":
    main()
