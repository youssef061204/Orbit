# Capabilities and verification

| Area | Current behavior |
| --- | --- |
| Discovery | Live Greenhouse, Lever, and Ashby public feeds, optional periodic refresh, manual intake for other systems, expiry when a feed removes a listing, canonical-URL application deduplication |
| Matching | Explainable keyword, skill, location, student, and term score. Conflicting explicit terms in titles lower eligibility. Human review covers detailed eligibility and competitiveness |
| Candidate documents | PDF, DOCX, and text imports, source-linked verification, deterministic one-page PDF generation, approved uploads and version history |
| Portal control | Dedicated Playwright session, exact-label autofill, interactive form editing, scoped file uploads, checkpoints for supported Next buttons, redacted browser preview, primary button and confirmation matching |
| Desktop | Independent Windows hotkey and limited scoped PyAutoGUI scrolling, using UI Automation to verify the foreground window. Optional local OCR and vision guidance from the masked preview |
| Review | Single-application approvals with content hashes and one-attempt submission protection. No batch submission |
| Mail | Read-only OAuth, on-demand label sync, classification, association suggestions, manual outcome reconciliation, separate send permissions, and exact-message approval. Live authentication needs a user OAuth client |
| Providers | Text-capability diagnostics for Ollama and OpenAI-compatible endpoints. Local Ollama assistance has content caching, a daily request limit, and reported token totals. ChatGPT plan integration and automatic model routing are pending |
| Dashboard | Local dashboard with preview, pipeline statuses, job explanations, profile facts, document comparison against verified profile, inbox, and activity counts |

Browser automation uses same-origin writes. Portals that depend on cross-origin APIs, frames, unfamiliar submission controls, or human verification can require manual steps. The browser and SQLite survive app restarts. Orbit stores review and submission state, while the portal determines whether a partly completed form survives. Using the desktop hotkey and preview on a signed-in production portal requires local verification before depending on them.

## Local checks

The backend suite passed 11 cases. The two submission fixtures both sent exactly one request after approval and blocked a second attempt. The fixture with positive confirmation entered Submitted. The fixture with an ambiguous response entered Submission Unknown. The production dashboard build and TypeScript validation passed. A Chromium smoke test opened a launcher session, imported a listing, and reached its application authorization screen.

## Public discovery check

A read-only check on December 16, 2026 retrieved 1,078 listings across six boards. The five keyword candidates were preliminary internship matches. Their complete eligibility and term were not validated. No live applications were submitted.

| Board | Platform | Listings | Fetch and scoring time |
| --- | --- | ---: | ---: |
| Geotab | Greenhouse | 56 | 0.65 s |
| Wealthsimple | Ashby | 20 | 0.15 s |
| PointClickCare | Lever | 76 | 0.72 s |
| Stripe | Greenhouse | 738 | 1.02 s |
| Cohere | Ashby | 127 | 0.26 s |
| 1Password | Ashby | 61 | 0.24 s |

Counts and timings describe one run and fluctuate with board contents and network performance.
