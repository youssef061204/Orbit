from datetime import datetime
from html.parser import HTMLParser
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx

from .store import digest, now


class PlainText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)

    def handle_starttag(self, tag, attrs):
        if tag in {"p", "li", "br", "div", "h2", "h3"}:
            self.parts.append("\n")


def plain(html):
    parser = PlainText()
    parser.feed(html or "")
    return "".join(parser.parts).strip()


def origin(url):
    parts = urlsplit(url)
    if parts.scheme not in {"https", "http"} or not parts.hostname or parts.username or parts.password:
        raise ValueError("Enter a valid HTTPS URL.")
    if parts.scheme == "http" and parts.hostname not in {"127.0.0.1", "localhost"}:
        raise ValueError("HTTP is restricted to loopback.")
    return f"{parts.scheme}://{parts.netloc.lower()}"


def canonical_url(url):
    origin(url)
    parts = urlsplit(url)
    query = sorted((key, value) for key, value in parse_qsl(parts.query, keep_blank_values=True)
                   if not key.casefold().startswith("utm_") and key.casefold() not in {"source", "ref"})
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path.rstrip("/") or "/", urlencode(query), ""))


FEEDS = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true",
    "lever": "https://api.lever.co/v0/postings/{slug}?mode=json",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true",
}


def fetch(source, client=None):
    provider, slug = source["provider"], source["slug"]
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", slug):
        raise ValueError("Invalid board identifier.")
    owned = client is None
    client = client or httpx.Client(timeout=20, follow_redirects=False)
    try:
        response = client.get(FEEDS[provider].format(slug=slug))
        response.raise_for_status()
        data = response.json()
    finally:
        if owned:
            client.close()

    jobs = []
    for row in data if provider == "lever" else data.get("jobs", []):
        if provider == "greenhouse":
            parts = row["title"], row["absolute_url"], (row.get("location") or {}).get("name"), row.get("content"), row.get("first_published")
        elif provider == "lever":
            parts = row["text"], row["applyUrl"], (row.get("categories") or {}).get("location"), row.get("descriptionPlain"), None
        else:
            parts = row["title"], row["applyUrl"], row.get("location"), row.get("descriptionPlain"), row.get("publishedAt")
        title, url, location, description, posted = parts
        key = row.get("id") or url
        origin(url)
        jobs.append(dict(id=digest([provider, slug, key]), title=title, url=url, location=location or "",
                         description=plain(description) if provider == "greenhouse" else description or "",
                         posted=posted, source=source["id"], source_key=str(key), company=source["company"],
                         checked=now(), active=True))
    return jobs


def evaluate(job, facts, preferences):
    description = (job["title"] + " " + job["description"]).casefold()
    title = job["title"].casefold()
    locations = preferences.get("locations", ["Canada", "Toronto", "Vancouver", "Montreal", "Waterloo", "Ottawa", "Calgary"])
    roles = preferences.get("roles", ["software", "engineer", "data", "machine learning", "artificial intelligence",
                                       "cybersecurity", "cloud", "quant", "fintech", "research", "developer"])
    season = preferences.get("season", "Summer 2027")
    verified = [f for f in facts if f["verified"]]
    skills = [f["value"] for f in verified if f["label"].casefold() == "skill"]
    matches = [skill for skill in skills if re.search(r"(?<!\w)" + re.escape(skill.casefold()) + r"(?!\w)", description)]
    location = job["location"].casefold()
    role_match = any(term.casefold() in title for term in roles)
    location_match = any(term.casefold() in location for term in locations)
    student = bool(re.search(r"\b(intern(ship)?|co.?op|undergraduate|student|stagiaire)\b", title))
    season_match = season.casefold() in description if season else True
    terms = {term.casefold() for term in re.findall(r"\b(?:spring|summer|fall|winter) 20\d{2}\b", title, re.I)}
    term_conflict = bool(season and terms and season.casefold() not in terms)
    points = {
        "skills": min(25, 5 * len(matches)),
        "role": 25 if role_match else 0,
        "geography": 20 if location_match else 0,
        "student": 20 if student else 0,
        "season": 10 if season_match else 0,
    }
    score = sum(points.values())
    qualified = student and role_match and (location_match or not locations) and not term_conflict and score >= preferences.get("min_score", 65)
    eligibility = ("The posting title explicitly lists a different term." if term_conflict else
                   "Review graduation, work authorization, and other employer requirements against the posting.")
    return dict(score=score, points=points, skills=matches, qualified=qualified,
                eligibility=eligibility,
                competitiveness="Insufficient evidence to estimate interview likelihood.")
