import base64
from email.message import EmailMessage
import json
from urllib.parse import urlsplit

import httpx
import keyring
from google_auth_oauthlib.flow import InstalledAppFlow
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request

from .store import digest, now


GMAIL_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
GMAIL_SEND_SCOPE = "https://www.googleapis.com/auth/gmail.send"


def connect_gmail(client_config, send=False):
    scope = GMAIL_SEND_SCOPE if send else GMAIL_SCOPE
    flow = InstalledAppFlow.from_client_config(client_config, [scope], autogenerate_code_verifier=True)
    credentials = flow.run_local_server(host="127.0.0.1", port=0, timeout_seconds=180)
    keyring.set_password("Orbit", "gmail-send" if send else "gmail", credentials.to_json())


def disconnect_gmail(send=False):
    account = "gmail-send" if send else "gmail"
    raw = keyring.get_password("Orbit", account)
    if raw:
        info = json.loads(raw)
        token = info.get("refresh_token") or info.get("token")
        if token:
            response = httpx.post("https://oauth2.googleapis.com/revoke", data={"token": token}, timeout=12)
            response.raise_for_status()
        keyring.delete_password("Orbit", account)


def classify(subject, snippet):
    text = f"{subject} {snippet}".casefold()
    for category, terms in [
        ("REJECTED", ("not moving forward", "other candidates", "unable to offer", "regret to inform")),
        ("ASSESSMENT", ("assessment", "coding challenge")),
        ("INTERVIEW", ("interview",)),
        ("CONFIRMED", ("application received", "thank you for applying", "received your application")),
        ("INFORMATION_REQUEST", ("additional information", "provide the following")),
        ("FOLLOW_UP", ("following up", "follow-up")),
    ]:
        if any(term in text for term in terms):
            return category
    return "RECRUITER_MESSAGE"


def sync_gmail(store, label):
    raw = keyring.get_password("Orbit", "gmail")
    if not raw:
        raise ValueError("Connect Gmail before syncing.")
    credentials = Credentials.from_authorized_user_info(json.loads(raw), [GMAIL_SCOPE])
    if not credentials.valid:
        credentials.refresh(Request())
        keyring.set_password("Orbit", "gmail", credentials.to_json())
    applications = store.all("applications")
    jobs = {item["id"]: item for item in store.all("jobs")}
    count = 0
    with httpx.Client(base_url="https://gmail.googleapis.com/gmail/v1/users/me", timeout=15,
                      headers={"Authorization": f"Bearer {credentials.token}"}) as client:
        labels = client.get("https://gmail.googleapis.com/gmail/v1/users/me/labels")
        labels.raise_for_status()
        label_id = next((item["id"] for item in labels.json()["labels"]
                         if item["name"] == label and item["type"] == "user"), None)
        if label_id is None:
            raise ValueError("Create and apply the named recruitment label in Gmail first.")
        token = None
        for _ in range(5):
            params = {"labelIds": label_id, "maxResults": 50}
            if token:
                params["pageToken"] = token
            response = client.get("https://gmail.googleapis.com/gmail/v1/users/me/messages", params=params)
            response.raise_for_status()
            result = response.json()
            for entry in result.get("messages", []):
                key = digest(["gmail", entry["id"]])
                if store.get("mail", key):
                    continue
                detail = client.get(f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{entry['id']}",
                                    params={"format": "metadata", "metadataHeaders": ["Subject", "From", "Date"]})
                detail.raise_for_status()
                item = detail.json()
                headers = {h["name"].casefold(): h["value"] for h in item.get("payload", {}).get("headers", [])}
                subject, snippet = headers.get("subject", ""), item.get("snippet", "")
                combined = f"{subject} {snippet} {headers.get('from', '')}".casefold()
                matches = [app for app in applications if app["job_id"] in jobs and app["state"] in {
                    "SUBMITTED", "SUBMISSION_UNKNOWN", "CONFIRMED"} and
                    all(jobs[app["job_id"]][field].casefold() in combined for field in ("title", "company"))]
                kind = classify(subject, snippet)
                match = matches[0]["id"] if len(matches) == 1 else None
                store.put("mail", dict(id=key, subject=subject, sender=headers.get("from", ""), snippet=snippet,
                                       category=kind, application_id=match, seen=now()))
                count += 1
            token = result.get("nextPageToken")
            if not token:
                break
    return count


def send_gmail(store, recipient, subject, body):
    raw = keyring.get_password("Orbit", "gmail-send")
    if not raw:
        raise ValueError("Connect Gmail send permission separately before sending.")
    if not recipient or "\n" in recipient or "\r" in recipient or "," in recipient or "@" not in recipient:
        raise ValueError("Enter one valid recipient.")
    if "\r" in subject or "\n" in subject:
        raise ValueError("The subject must fit on one line.")
    credentials = Credentials.from_authorized_user_info(json.loads(raw), [GMAIL_SEND_SCOPE])
    if not credentials.valid:
        credentials.refresh(Request())
        keyring.set_password("Orbit", "gmail-send", credentials.to_json())
    message = EmailMessage()
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(body)
    encoded = base64.urlsafe_b64encode(message.as_bytes()).decode()
    key = digest(["outbound", recipient.casefold(), subject, body])
    with store.transaction() as db:
        if store.read(db, "outbound", key):
            raise ValueError("Sending already started for this exact reply. Check Gmail Sent.")
        store.save(db, "outbound", {"id": key, "status": "sending", "at": now()})
        store.event(db, "mail_sending", key)
    response = httpx.post("https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
                          headers={"Authorization": f"Bearer {credentials.token}"},
                          json={"raw": encoded}, timeout=15)
    response.raise_for_status()
    return store.put("outbound", {"id": key, "status": "sent", "at": now(), "gmail_id": response.json()["id"]})


def provider_doctor(base_url, kind, model=None):
    url = urlsplit(base_url)
    if url.scheme != "https" and not (url.scheme == "http" and url.hostname in {"127.0.0.1", "localhost"}):
        raise ValueError("Use HTTPS or the local Ollama server.")
    if url.username or url.password or url.query or url.fragment:
        raise ValueError("Enter a base URL without credentials, queries, or fragments.")
    key = keyring.get_password("Orbit", f"api:{url.netloc}") if kind == "compatible" else None
    headers = {"Authorization": "Bearer " + key} if key else {}
    with httpx.Client(timeout=30, headers=headers, follow_redirects=False) as client:
        path = "/api/tags" if kind == "ollama" else "/models"
        listed = client.get(base_url.rstrip("/") + path)
        listed.raise_for_status()
        models = [m["name"] for m in listed.json().get("models", [])] if kind == "ollama" else [
            m["id"] for m in listed.json().get("data", [])]
        result = {"models": models}
        if model:
            if model not in models:
                raise ValueError("Select a model available at this endpoint.")
            path = "/api/chat" if kind == "ollama" else "/chat/completions"
            reply = client.post(base_url.rstrip("/") + path, json={
                "model": model, "messages": [{"role": "user", "content": "Reply with the single word OK."}],
                "stream": False,
            })
            reply.raise_for_status()
            data = reply.json()
            result["inference"] = bool(data.get("message", {}).get("content") if kind == "ollama" else
                                       data.get("choices", [{}])[0].get("message", {}).get("content"))
            result["usage"] = data.get("usage") if kind != "ollama" else {
                "prompt_tokens": data.get("prompt_eval_count"), "completion_tokens": data.get("eval_count")}
        return result
