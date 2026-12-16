from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from threading import Event
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

from .discovery import origin
from .store import digest, now


SENSITIVE = ("citizen", "visa", "sponsor", "authoriz", "demographic", "disab", "gender",
             "veteran", "race", "ethnic", "legal", "certify", "agree", "signature", "consent",
             "eligible", "criminal", "salary", "commit", "relocat", "authorization", "privacy",
             "terms", "declaration", "nationality", "religion", "pronoun", "sexual", "indigenous",
             "birth", "social insurance", "passport", "medical", "health", "background check", "non-compete")


FIELDS = r"""() => Array.from(document.querySelectorAll('input, select, textarea'))
.filter(el => el.getClientRects().length && !el.disabled && !['hidden','submit','button','reset'].includes(el.type))
.map(el => {
  if (!el.dataset.orbitField) el.dataset.orbitField = crypto.randomUUID();
  const group = el.closest('fieldset')?.querySelector('legend')?.innerText || '';
  const labels = Array.from(el.labels || [], l => l.innerText).join(' ');
  const aria = (el.getAttribute('aria-labelledby') || '').split(/\s+/)
      .map(id => document.getElementById(id)?.textContent || '').join(' ').trim();
  return {
    id: el.dataset.orbitField, name: el.name, type: el.type,
    label: [group, labels || aria || el.getAttribute('aria-label') || el.placeholder || el.name].filter(Boolean).join(' · '),
    required: el.required || el.getAttribute('aria-required') === 'true',
    options: el.options ? Array.from(el.options, o => ({value:o.value, label:o.textContent})) : [],
    value: el.type === 'password' ? '' : el.type === 'file' ? Array.from(el.files, f => [f.name, f.size])
           : ['checkbox','radio'].includes(el.type) ? el.checked : el.value
  };
})"""


class Browser:
    def __init__(self, store, headless=False):
        self.headless = headless
        self.store = store
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.stopped = Event()
        self.context = None
        self.playwright = None
        self.page = None
        self.active = None
        self.desktop_enabled = False
        self.allowed = None
        self.files = {}
        self.attested = set()

    def check(self):
        if self.stopped.is_set():
            raise ValueError("Computer control is stopped.")

    def stop(self):
        self.stopped.set()
        self.pool.submit(self.close)

    def close(self):
        if self.context:
            try:
                self.context.close()
            finally:
                self.context = None
                self.page = None
                self.active = None
        if self.playwright:
            self.playwright.stop()
            self.playwright = None

    def authorized(self, job):
        return self.store.get("permissions", digest([job["company"], origin(job["url"])]))

    def open(self, app, job):
        self.check()
        if not self.authorized(job):
            raise ValueError("Authorize this employer and portal before opening its application.")
        if not self.context:
            self.playwright = sync_playwright().start()
            self.context = self.playwright.chromium.launch_persistent_context(
                str(self.store.home / "browser-profile"), headless=self.headless, accept_downloads=False,
                service_workers="block")
            self.context.set_default_timeout(4000)
            self.context.route("**/*", self.route)
        self.allowed = origin(job["url"])
        if self.page:
            self.page.close()
        self.page = self.context.new_page()
        self.active = app["id"]
        self.files = {}
        self.attested = set()
        self.page.goto(job["url"], wait_until="domcontentloaded", timeout=20000)
        return self.observe(app, job)

    def route(self, route):
        try:
            permitted = origin(route.request.url) == self.allowed
        except ValueError:
            permitted = False
        # Cross-origin resources may load without user data. Block frames, redirects and writes.
        if not permitted and (route.request.method != "GET" or route.request.resource_type in
                              {"document", "xhr", "fetch", "websocket", "eventsource"}):
            route.abort()
        elif self.stopped.is_set():
            route.abort()
        else:
            route.continue_()

    def current(self, app, job):
        self.check()
        if not self.page or self.page.is_closed() or self.active != app["id"]:
            raise ValueError("Open this application in its dedicated browser first.")
        if not self.authorized(job) or origin(self.page.url) != self.allowed:
            raise ValueError("The active portal is outside the employer authorization.")
        return self.page

    def observe(self, app, job):
        page = self.current(app, job)
        fields = page.evaluate(FIELDS)
        if any(f["type"] == "password" for f in fields):
            raise ValueError("Complete authentication manually in the browser.")
        for field in fields:
            if field["type"] == "file" and field["id"] in self.files:
                path, checksum, selected = self.files[field["id"]]
                if field["value"] == selected:
                    field["attachment_sha256"] = checksum
        return {"url": page.url, "fields": fields}

    def fill(self, app, job, values, manual=False):
        page = self.current(app, job)
        fields = {field["id"]: field for field in self.observe(app, job)["fields"]}
        for key, value in values.items():
            self.check()
            field = fields.get(key)
            if not field:
                raise ValueError("The field changed. Refresh the form and review its current labels.")
            sensitive = not field["label"] or any(term in field["label"].casefold() for term in SENSITIVE)
            if sensitive and not manual:
                continue
            control = page.locator(f'[data-orbit-field="{key}"]')
            kind = field["type"]
            if kind == "file":
                document = self.store.get("documents", value)
                if not document or document["job_id"] != job["id"] or not document["approved"]:
                    raise ValueError("Select an approved document generated for this posting.")
                valid = {fact["id"] for fact in self.store.all("facts") if fact["verified"]}
                if not set(document["fact_ids"]).issubset(valid):
                    raise ValueError("A source fact has changed. Regenerate the document.")
                path = self.store.home / "documents" / f"{document['id']}.pdf"
                contents = path.read_bytes()
                filename = "Resume.pdf" if document["type"] == "resume" else "Cover Letter.pdf"
                control.set_input_files({"name": filename, "mimeType": "application/pdf", "buffer": contents})
                self.files[key] = (path, sha256(contents).hexdigest(), [[filename, len(contents)]])
            elif kind == "select-one":
                option = next((entry["value"] for entry in field["options"]
                               if value.casefold() in {entry["value"].casefold(), entry["label"].strip().casefold()}), None)
                if option is None:
                    raise ValueError("Choose one of the displayed options.")
                control.select_option(str(option))
            elif kind in {"checkbox", "radio"}:
                if value not in {"true", "false"} or (kind == "radio" and value == "false"):
                    raise ValueError("Use true or false for a checkbox, or true for a radio option.")
                control.set_checked(value == "true")
            elif kind in {"text", "email", "tel", "number", "url", "textarea", "date", "search"}:
                control.fill(value)
            else:
                raise ValueError("This field requires manual interaction.")
            if manual:
                self.attested.add(key)
        return self.observe(app, job)

    def autofill(self, app, job):
        facts = self.store.all("facts")
        normalize = lambda value: " ".join(value.casefold().replace("*", "").split())
        answers = {}
        for fact in facts:
            if fact["verified"] and len(fact["value"]) <= 5000:
                label = normalize(fact["label"])
                answers.setdefault(label, set()).add(fact["value"])
        fields = self.observe(app, job)["fields"]
        values = {f["id"]: next(iter(answers[normalize(f["label"])])) for f in fields
                  if f["type"] in {"text", "email", "tel", "number", "url", "textarea", "date", "search"}
                  and not f["value"] and len(answers.get(normalize(f["label"]), set())) == 1}
        return self.fill(app, job, values)

    def next(self, app, job):
        page = self.current(app, job)
        candidates = page.get_by_role("button", name="Next", exact=True)
        if candidates.count() != 1 or candidates.get_attribute("type") != "button":
            raise ValueError("Continue manually if the portal has no unique Next button with a non-submit type.")
        self.check()
        candidates.click()
        return self.observe(app, job)

    def snapshot(self, app, job):
        form = self.observe(app, job)
        unresolved = [f["label"] for f in form["fields"] if
                      (f["required"] and not f["value"] and
                       not (f["type"] == "radio" and any(
                           option["type"] == "radio" and option["name"] == f["name"] and option["value"]
                           for option in form["fields"])))
                      or (f["type"] == "file" and f["value"] and not f.get("attachment_sha256"))]
        if unresolved:
            raise ValueError("Resolve these required or unverified fields: " + ", ".join(unresolved))
        return {"company": job["company"], "job_id": job["id"], "pages": app.get("pages", []), **form}

    def scroll(self, app, job, direction):
        if not self.desktop_enabled:
            raise ValueError("Desktop input is unavailable. The emergency hotkey must be registered.")
        page = self.current(app, job)
        fields = page.evaluate(FIELDS)
        if any(field["type"] == "password" for field in fields):
            raise ValueError("Finish authentication manually before using desktop input.")
        from .windows import scroll_portal
        scroll_portal(self.store.home / "browser-profile", page.title(), direction, self.check)

    def preview(self, app, job):
        page = self.current(app, job)
        fields = page.evaluate(FIELDS)
        if any(f["type"] == "password" or any(s in f["label"].casefold() for s in SENSITIVE) for f in fields):
            raise ValueError("Preview is hidden for authentication and sensitive forms.")
        if page.locator("iframe").count():
            raise ValueError("Preview is hidden on pages containing embedded content.")
        return page.screenshot(type="jpeg", quality=45, mask=[
            page.locator("input,textarea,select,[contenteditable]")], timeout=3000)

    def submit(self, app, job):
        page = self.current(app, job)
        snapshot = self.snapshot(app, job)
        for field_id, (path, checksum, _) in self.files.items():
            if sha256(path.read_bytes()).hexdigest() != checksum:
                raise ValueError("An uploaded file changed after review.")
            document = self.store.get("documents", path.stem)
            valid = {fact["id"] for fact in self.store.all("facts") if fact["verified"]}
            if not document or not document["approved"] or not set(document["fact_ids"]).issubset(valid):
                raise ValueError("An uploaded document's approval or source facts changed.")
        if digest(snapshot) != app.get("approval"):
            raise ValueError("The portal changed after approval. Review the updated application.")
        buttons = page.get_by_role("button", name="Submit application", exact=True)
        if buttons.count() != 1 or not buttons.is_enabled():
            raise ValueError("No unique Submit application control is available.")
        with self.store.transaction() as db:
            prior = self.store.read(db, "applications", app["id"])
            if prior["state"] != "APPROVED" or prior.get("approval") != app["approval"]:
                raise ValueError("This submission has already started or its approval changed.")
            prior.update(state="SUBMITTING", submit_started=now())
            self.store.save(db, "applications", prior)
            self.store.event(db, "SUBMITTING", app["id"])
        result = "SUBMISSION_UNKNOWN"
        try:
            self.check()
            buttons.click(timeout=2000)
            page.get_by_text("Application submitted", exact=True).wait_for(state="visible", timeout=5000)
            result = "SUBMITTED"
        finally:
            with self.store.transaction() as db:
                prior = self.store.read(db, "applications", app["id"])
                prior.update(state=result)
                self.store.save(db, "applications", prior)
                self.store.event(db, result, app["id"])
        return prior
