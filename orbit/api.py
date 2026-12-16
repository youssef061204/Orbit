import asyncio
from contextlib import asynccontextmanager
import hmac
import json
import os
from pathlib import Path
import secrets
from typing import Literal

import httpx
import keyring
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from playwright.sync_api import Error as PlaywrightError
from pydantic import BaseModel, Field

from .assist import field_candidates, screen_help
from .browser import Browser
from .discovery import canonical_url, evaluate, fetch, origin
from .documents import generate, import_source
from .integrations import connect_gmail, disconnect_gmail, provider_doctor, send_gmail, sync_gmail
from .seed import seed_boards
from .store import Store, decode, digest, now


class Source(BaseModel):
    provider: Literal["greenhouse", "lever", "ashby"]
    slug: str
    company: str = Field(min_length=1, max_length=150)


class Listing(BaseModel):
    title: str = Field(min_length=1, max_length=250)
    company: str = Field(min_length=1, max_length=150)
    url: str = Field(max_length=2000)
    location: str = Field(default="", max_length=200)
    description: str = Field(default="", max_length=100000)


class Fact(BaseModel):
    label: str = Field(min_length=1, max_length=150)
    value: str = Field(min_length=1, max_length=5000)
    verified: bool = False


class Settings(BaseModel):
    locations: list[str] = ["Canada", "Toronto", "Vancouver", "Montreal", "Waterloo", "Ottawa", "Calgary"]
    roles: list[str] = ["software", "engineer", "data", "machine learning", "artificial intelligence",
                        "cybersecurity", "cloud", "quant", "fintech", "research", "developer"]
    season: str = "Summer 2027"
    min_score: int = Field(default=65, ge=0, le=100)
    refresh_hours: int = Field(default=6, ge=1, le=168)
    auto_refresh: bool = False
    gmail_label: str = "Recruitment"
    local_ai_daily_limit: int = Field(default=30, ge=0, le=200)


class FieldValues(BaseModel):
    values: dict[str, str]


class Reply(BaseModel):
    recipient: str = Field(min_length=3, max_length=300)
    subject: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=1, max_length=12000)


class Assist(BaseModel):
    model: str = Field(default="", max_length=150)


class Provider(BaseModel):
    kind: Literal["ollama", "compatible"]
    base_url: str
    model: str | None = None


def create_app(home=None, frontend=None, token=None, headless=False):
    store = Store(Path(home or os.environ.get("ORBIT_HOME") or Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Orbit"))
    browser = Browser(store, headless=headless)
    dashboard_token = token or secrets.token_urlsafe(32)
    discovery_lock = asyncio.Lock()
    browser_lock = asyncio.Lock()

    def require(kind, key):
        item = store.get(kind, key)
        if item is None:
            raise HTTPException(404, f"Unknown {kind} record.")
        return item

    def config():
        return {**Settings().model_dump(), **(store.get("settings", "main") or {})}

    def score(job):
        return {**job, "match": evaluate(job, store.all("facts"), config())}

    async def browser_call(method, *args):
        return await asyncio.get_running_loop().run_in_executor(browser.pool, method, *args)

    def refresh():
        results = []
        for source in store.all("boards"):
            try:
                items = fetch(source)
                with store.transaction() as db:
                    active_ids = {job["id"] for job in items}
                    for row in db.execute("SELECT body FROM objects WHERE kind='jobs'").fetchall():
                        old = json.loads(row[0])
                        if old.get("source") == source["id"] and old["id"] not in active_ids:
                            old.update(active=False, checked=now())
                            store.save(db, "jobs", old)
                    for job in items:
                        store.save(db, "jobs", job)
                    store.event(db, "discovery_refresh", source["id"])
                results.append({"company": source["company"], "count": len(items)})
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                store.put("health", {"id": source["id"], "company": source["company"], "error": "Board refresh failed."})
                results.append({"company": source["company"], "error": "Board refresh failed."})
        return results

    async def scheduled():
        elapsed = 0
        while True:
            await asyncio.sleep(60)
            elapsed += 1
            settings = config()
            if settings["auto_refresh"] and elapsed >= settings["refresh_hours"] * 60:
                async with discovery_lock:
                    await run_in_threadpool(refresh)
                elapsed = 0

    @asynccontextmanager
    async def lifespan(_):
        for item in store.all("applications"):
            if item["state"] == "SUBMITTING":
                store.put("applications", {**item, "state": "SUBMISSION_UNKNOWN"})
        task = asyncio.create_task(scheduled())
        from .windows import start_hotkey
        hotkey = start_hotkey(browser.stop)
        browser.desktop_enabled = hotkey is not None
        try:
            yield
        finally:
            task.cancel()
            browser.stop()
            await browser_call(browser.close)
            browser.pool.shutdown(wait=False)
            if hotkey:
                hotkey.close()

    app = FastAPI(title="Orbit Local", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.store = store

    @app.middleware("http")
    async def protect(request: Request, call_next):
        host = request.headers.get("host", "").split(":")[0]
        if host not in {"127.0.0.1", "localhost", "testserver"}:
            return JSONResponse({"detail": "Orbit accepts loopback requests only."}, 403)
        if request.url.path.startswith("/api/"):
            site = request.headers.get("origin")
            if site and site != f"http://{request.headers.get('host')}":
                return JSONResponse({"detail": "Invalid origin."}, 403)
            candidate = request.cookies.get("orbit_session", "")
            if not hmac.compare_digest(candidate.encode(), dashboard_token.encode()):
                return JSONResponse({"detail": "Open Orbit using the Windows launcher."}, 401)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.post("/session")
    async def session(request: Request):
        if request.headers.get("origin") != f"http://{request.headers.get('host')}":
            raise HTTPException(403, "Invalid origin.")
        supplied = (await request.body()).decode("utf-8", "replace")
        if not hmac.compare_digest(supplied.encode(), dashboard_token.encode()):
            raise HTTPException(401, "Invalid session token.")
        response = Response(status_code=204)
        response.set_cookie("orbit_session", dashboard_token, httponly=True, samesite="strict")
        return response

    @app.exception_handler(ValueError)
    async def invalid(_, error):
        return JSONResponse({"detail": str(error)}, 422)

    @app.exception_handler(PlaywrightError)
    async def automation_error(_, error):
        return JSONResponse({"detail": "Browser action failed. Inspect the active portal before resuming."}, 409)

    @app.exception_handler(httpx.HTTPError)
    async def network_error(_, error):
        return JSONResponse({"detail": "The configured external service failed. Check its setup and connection."}, 502)

    @app.get("/api/v1/dashboard")
    def dashboard(after: int = 0):
        facts = store.all("facts")
        preferences = config()
        return dict(jobs=[{**j, "match": evaluate(j, facts, preferences)} for j in store.all("jobs")],
                    applications=store.all("applications"), boards=store.all("boards"), facts=facts,
                    documents=store.all("documents"), mail=store.all("mail"), health=store.all("health"),
                    events=store.events(after), settings=preferences, stopped=browser.stopped.is_set(), usage=store.all("usage"))

    @app.put("/api/v1/settings")
    def settings(body: Settings):
        return store.put("settings", {"id": "main", **body.model_dump()})

    @app.post("/api/v1/boards")
    def board(body: Source):
        return store.put("boards", {"id": digest([body.provider, body.slug]), **body.model_dump()})

    @app.post("/api/v1/boards/starter")
    def starter_boards():
        return {"configured": seed_boards(store)}

    @app.post("/api/v1/discover")
    async def discover():
        async with discovery_lock:
            return await run_in_threadpool(refresh)

    @app.post("/api/v1/prepare-shortlist")
    def prepare_shortlist():
        facts = store.all("facts")
        preferences = config()
        existing = {a["job_id"] for a in store.all("applications")}
        prepared = []
        jobs = [job for job in store.all("jobs") if job["active"] and job["id"] not in existing]
        ranked = sorted(((evaluate(j, facts, preferences), j) for j in jobs),
                        key=lambda pair: pair[0]["score"], reverse=True)
        for report, job in [pair for pair in ranked if pair[0]["qualified"]][:10]:
            try:
                document = generate(store, job, "resume")
            except ValueError:
                break
            record = open_record(job["id"])
            prepared.append({"application": record["id"], "document": document["id"], "title": job["title"]})
        return prepared

    @app.post("/api/v1/jobs")
    def manual(body: Listing):
        origin(body.url)
        return score(store.put("jobs", {"id": digest(canonical_url(body.url)), **body.model_dump(), "active": True, "checked": now()}))

    @app.post("/api/v1/facts")
    def add_fact(body: Fact):
        return store.put("facts", {**body.model_dump(), "source_id": "user", "location": now(), "excerpt": body.value})

    @app.put("/api/v1/facts/{key}")
    def verify_fact(key: str, body: Fact):
        old = require("facts", key)
        if old["value"] == body.value and old["label"] == body.label:
            return store.put("facts", {**old, "verified": body.verified})
        with store.transaction() as db:
            store.save(db, "facts", {**old, "verified": False})
        return add_fact(body)

    @app.post("/api/v1/sources")
    async def upload(file: UploadFile = File()):
        data = await file.read(12 * 1024 * 1024 + 1)
        if len(data) > 12 * 1024 * 1024:
            raise HTTPException(413, "Documents are limited to 12 MiB.")
        try:
            return await run_in_threadpool(import_source, store, file.filename or "", data)
        except (UnicodeError, OSError) as error:
            raise ValueError("Unable to read this document.") from error

    @app.post("/api/v1/jobs/{key}/documents/{kind}")
    def document(key: str, kind: Literal["resume", "cover"]):
        return generate(store, require("jobs", key), kind)

    @app.post("/api/v1/documents/{key}/approve")
    def approve_document(key: str):
        return store.put("documents", {**require("documents", key), "approved": True})

    @app.get("/api/v1/documents/{key}/pdf")
    def pdf(key: str):
        require("documents", key)
        return FileResponse(store.home / "documents" / f"{key}.pdf", media_type="application/pdf")

    @app.post("/api/v1/jobs/{key}/authorize")
    def authorize(key: str):
        job = require("jobs", key)
        return store.put("permissions", {"id": digest([job["company"], origin(job["url"])]),
                                          "company": job["company"], "origin": origin(job["url"]), "at": now()})

    @app.delete("/api/v1/jobs/{key}/authorize")
    def revoke(key: str):
        job = require("jobs", key)
        browser.stop()
        with store.transaction() as db:
            db.execute("DELETE FROM objects WHERE kind='permissions' AND id=?",
                       (digest([job["company"], origin(job["url"])]),))
        return {"revoked": True}

    @app.post("/api/v1/jobs/{key}/application")
    def open_record(key: str):
        job = require("jobs", key)
        if not job["active"]:
            raise ValueError("The listing is no longer active.")
        identity = canonical_url(job["url"])
        key = digest([job["company"].casefold(), identity])
        with store.transaction() as db:
            prior = store.read(db, "applications", key)
            if prior:
                return prior
            item = dict(id=key, job_id=job["id"], state="QUALIFIED" if score_without_store(job, db) else "PREPARING",
                        created=now(), pages=[])
            store.save(db, "applications", item)
            store.event(db, "application_created", key)
        return item

    def score_without_store(job, db):
        facts = [decode(row[0]) for row in db.execute("SELECT body FROM objects WHERE kind='facts'")]
        return evaluate(job, facts, store.read(db, "settings", "main") or {})["qualified"]

    @app.post("/api/v1/control/stop")
    def stop():
        browser.stop()
        with store.transaction() as db:
            store.event(db, "control_stopped")
        return {"stopped": True}

    @app.post("/api/v1/control/resume")
    async def resume():
        async with browser_lock:
            await browser_call(browser.close)
            browser.stopped.clear()
        return {"stopped": False}

    @app.post("/api/v1/applications/{key}/desktop-scroll/{direction}")
    async def desktop_scroll(key: str, direction: Literal["up", "down"]):
        async with browser_lock:
            item = require("applications", key)
            await browser_call(browser.scroll, item, require("jobs", item["job_id"]), direction)
        return {"scrolled": direction}

    @app.post("/api/v1/applications/{key}/assist/{mode}")
    async def assist(key: str, mode: Literal["fields", "screen"], body: Assist):
        item = require("applications", key)
        job = require("jobs", item["job_id"])
        limit = config()["local_ai_daily_limit"]
        if mode == "fields":
            observation = await browser_call(browser.observe, item, job)
            return {"suggestions": await run_in_threadpool(field_candidates, store, body.model,
                                                            observation["fields"], limit)}
        image = await browser_call(browser.preview, item, job)
        return {"text": await run_in_threadpool(screen_help, store, body.model, image, limit)}

    @app.get("/api/v1/applications/{key}/preview")
    async def preview(key: str):
        item = require("applications", key)
        image = await browser_call(browser.preview, item, require("jobs", item["job_id"]))
        return Response(image, media_type="image/jpeg")

    @app.post("/api/v1/applications/{key}/action/{action}")
    async def application(key: str, action: Literal["open", "observe", "autofill", "fill", "next", "review", "approve", "submit"],
                          body: FieldValues | None = None):
        async with browser_lock:
            item = require("applications", key)
            job = require("jobs", item["job_id"])
            if action == "observe":
                return await browser_call(browser.observe, item, job)
            if item["state"] in {"SUBMITTING", "SUBMITTED", "CONFIRMED", "SUBMISSION_UNKNOWN", "REJECTED", "ASSESSMENT", "INTERVIEW"}:
                raise ValueError("A submission has already started for this posting.")
            if not job["active"]:
                raise ValueError("The listing is no longer active.")
            if action == "submit":
                if item["state"] != "APPROVED":
                    raise ValueError("Review and approve first.")
                return await browser_call(browser.submit, item, job)
            if action in {"review", "approve"}:
                snapshot = await browser_call(browser.snapshot, item, job)
                if action == "approve":
                    if item["state"] != "REVIEW_REQUIRED" or digest(snapshot) != digest(item.get("snapshot")):
                        raise ValueError("The application changed. Review it again.")
                    item.update(state="APPROVED", approval=digest(snapshot))
                else:
                    item.update(state="REVIEW_REQUIRED", snapshot=snapshot, approval=None)
                return store.put("applications", item)
            item.update(state="APPLYING", approval=None, snapshot=None)
            if action == "open":
                item["pages"] = []
            elif action == "next":
                item["pages"].append(await browser_call(browser.snapshot, {**item, "pages": []}, job))
            store.put("applications", item)
            arguments = [item, job]
            if action == "fill":
                arguments += [body.values if body else {}, True]
            result = await browser_call(getattr(browser, action), *arguments)
            return {"application": item, "form": result}

    @app.post("/api/v1/gmail/connect")
    def gmail_connect(client: dict):
        connect_gmail(client)
        return {"connected": True}

    @app.post("/api/v1/gmail/connect-send")
    def gmail_connect_send(client: dict):
        connect_gmail(client, send=True)
        return {"connected": True}

    @app.post("/api/v1/gmail/send")
    def gmail_send(body: Reply):
        return send_gmail(store, body.recipient, body.subject, body.body)

    @app.delete("/api/v1/gmail/send")
    def gmail_disconnect_send():
        disconnect_gmail(send=True)
        return {"connected": False}

    @app.post("/api/v1/gmail/sync")
    def gmail_sync():
        return {"imported": sync_gmail(store, config()["gmail_label"])}

    @app.post("/api/v1/mail/{key}/link/{app_id}")
    def link_mail(key: str, app_id: str):
        item = require("mail", key)
        with store.transaction() as db:
            record = store.read(db, "applications", app_id)
            if not record:
                raise HTTPException(404, "Unknown application.")
            item["application_id"] = app_id
            store.save(db, "mail", item)
            category = item["category"]
            if category in {"CONFIRMED", "REJECTED", "INTERVIEW", "ASSESSMENT"} and record["state"] in {
                "SUBMITTED", "SUBMISSION_UNKNOWN", "CONFIRMED", "ASSESSMENT", "INTERVIEW"
            } and not (category == "CONFIRMED" and record["state"] in {"ASSESSMENT", "INTERVIEW"}):
                record["state"] = category
                store.save(db, "applications", record)
            store.event(db, "mail_linked", app_id)
        return item

    @app.delete("/api/v1/gmail")
    def gmail_disconnect():
        disconnect_gmail()
        return {"connected": False}

    @app.post("/api/v1/providers/check")
    def check_provider(body: Provider):
        return provider_doctor(body.base_url, body.kind, body.model)

    if frontend and Path(frontend).is_dir():
        app.mount("/", StaticFiles(directory=frontend, html=True))
    return app
