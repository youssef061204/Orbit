# Orbit

**[Online demo](https://orbit-demo-gray.vercel.app)**: made-up data that nothing is sent from. Orbit itself runs on your own computer.

Orbit is a Windows-local workspace for reviewing internship listings, preparing applications from verified profile facts, and tracking recruitment mail. It starts with Canadian undergraduate technical roles and a configurable Summer 2027 preference.

## Start on Windows

Install Node.js 24, pnpm, and uv. Run this from the Orbit folder in PowerShell.

```powershell
.\Start-Orbit.ps1
```

The first launch installs locked dependencies and Chromium, builds the dashboard, and opens a local session. Later runs can use `.\Start-Orbit.ps1 -SkipSetup`. The dashboard binds to `127.0.0.1:8427`. Pass `-Port` if the port is in use. Data lives under `%LOCALAPPDATA%\Orbit` by default. Set `ORBIT_HOME` to use a separate directory, for example when testing.

## First session

1. In **Knowledge base**, upload a text-based résumé, transcript, or project notes. Review the excerpts and verify the statements you want Orbit to use. Use labels such as Name, Education, Experience, Project, and Skill for documents. Save exact application labels and answers to enable deterministic autofill.
2. In **Settings**, set the jobs, locations, and term you want. Add public board identifiers there or choose **Add starter boards**. You can also seed the same boards using `uv run --no-sync python -m orbit.seed`.
3. In **Opportunities**, refresh the boards or enter a specific posting. The score explains the terms it matched. Confirm graduation, work authorization, experience, and other requirements in the original posting before starting an application.
4. Track a role and generate a résumé or cover letter. Review the PDF and approve it for use. **Prepare top matches offline** can create up to ten drafts without opening portals.
5. Authorize the employer and its portal before opening the dedicated Chromium window. The portal can save answers or uploads before submission. Sign in manually when needed. Use **Refresh fields**, **Fill verified matches**, and **Set answer** to complete the form. Handle unsupported controls manually.
6. Review the captured pages, approve the exact application, and select **Submit approved application**. The automated submit control currently expects a unique button named “Submit application” and a confirmation containing the exact text “Application submitted”. If the click result is uncertain, check the portal and recruitment mail. Orbit blocks attempts to submit that record again.
7. Use **Emergency stop** or **Ctrl+Alt+F12** to stop computer control. An action already sent to the browser or site can still complete. Resume from the dashboard and recheck any existing portal draft before continuing.

## Gmail and providers

Create a Google Cloud desktop OAuth client with the Gmail API enabled and, if necessary, add your account as a test user. Create a dedicated Gmail label such as `Recruitment`, configure it in Settings, and label the relevant messages in Gmail before syncing. Connect in **Inbox** using the OAuth client JSON. The app retrieves metadata and snippets under that label with Gmail's read-only OAuth scope. A suggested association is shown when one candidate matches. Use **Link and apply outcome** to confirm the target. Suggested replies are editable drafts. Connect Gmail send access separately to send a reply. Orbit shows the exact recipient, subject, and text for confirmation before sending.

The provider diagnostics accept an Ollama endpoint or an OpenAI-compatible base URL and can probe text inference with a short test prompt. Compatible API credentials can be installed in Windows Credential Manager using Python keyring under service `Orbit` and account `api:<host[:port]>`. The built-in discovery, document, and exact-label autofill flows run deterministically. The application panel can use local Ollama to suggest label matches or describe a masked screenshot. It can also extract screen text when Tesseract is installed on PATH. Session logins, Gmail tokens, and API keys stay outside the Git workspace. The app encrypts sensitive SQLite records via Windows DPAPI. Generated PDFs and the browser profile remain on disk under the data directory, so keep it in your own Windows account and protect backups accordingly.

## Validation

```powershell
uv run --no-sync pytest -q
uv run --no-sync python -m orbit.verify_public
Push-Location web
pnpm build
Pop-Location
uv run --no-sync python -m tests.smoke_dashboard
```

See [capabilities and verification](docs/verification.md) for the measured checks and supported portal behavior.
