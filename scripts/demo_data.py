"""Write the public demo's data. Match scores and PDFs come from the real code; people and employers are made up."""
import json
import tempfile
from pathlib import Path

from orbit.discovery import evaluate
from orbit.documents import generate
from orbit.store import Store

WEB = Path(__file__).resolve().parents[1] / "web"
SETTINGS = dict(locations=["Canada", "Toronto", "Vancouver", "Montreal", "Waterloo", "Ottawa", "Calgary"],
                roles=["software", "engineer", "data", "machine learning", "developer"], season="Summer 2027", min_score=65,
                refresh_hours=6, auto_refresh=False, gmail_label="Recruitment", local_ai_daily_limit=20)
FACTS = [
    ("Name", "Sam Rivers", True), ("Email", "sam@example.com", True), ("Phone", "+1 416 555 0100", True),
    ("GitHub", "github.com/example", True), ("School", "Example University", True),
    ("Education", "BSc Computer Science, Example University, expected April 2028", True),
    ("Experience", "Teaching assistant for an introductory programming course of 60 students", True),
    ("Project", "Bus-delay tracker in Python that reads a public feed every minute and stores it in SQL", True),
    ("Project", "Campus map in TypeScript and React", True),
    *[("Skill", s, True) for s in ("Python", "SQL", "TypeScript", "React")],
    ("Skill", "Kubernetes", False), ("Graduation date", "April 2028", False),
]
JOBS = [
    ("Software Engineering Intern", "Quillon Robotics", "Toronto, ON", "Summer 2027. Build Python services and React tools for warehouse robots. SQL is a plus."),
    ("Data Engineering Intern", "Harbourlight Energy", "Vancouver, BC", "Summer 2027. Move grid sensor data with Python and SQL and check that it is right."),
    ("Machine Learning Intern", "Tessera Maps", "Waterloo, ON", "Summer 2027. Train small vision models in Python that read street signs."),
    ("Software Developer Co-op", "Oriel Payments", "Montreal, QC", "Fall 2027. TypeScript and React work on a payments dashboard."),
    ("Software Engineering Intern, Fall 2027", "Ferncliff Health", "Ottawa, ON", "Backend services in Python for clinic scheduling."),
    ("Data Analyst Intern", "Copperline Rail", "Denver, CO", "Summer 2027. SQL reporting on train punctuality."),
    ("Senior Software Engineer", "Tessera Maps", "Toronto, ON", "Lead the rendering team. TypeScript."),
    ("Marketing Intern", "Juniper & Vale", "Toronto, ON", "Summer 2027. Plan campaigns for spring products."),
]


def main():
    facts = [dict(id=f"fact-{i}", label=label, value=value, verified=ok, source_id="demo",
                  location="Page 1" if ok else "Page 2", excerpt=value) for i, (label, value, ok) in enumerate(FACTS)]
    jobs, documents = [], {}
    out = WEB / "public" / "demo"
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as home:
        store = Store(Path(home))
        for fact in reversed(facts):
            store.put("facts", fact)
        for i, (title, company, location, description) in enumerate(JOBS):
            job = dict(id=f"job-{i}", title=title, company=company, location=location, active=True,
                       description=description, url=f"https://example.com/?job={i}")
            jobs.append({**job, "match": evaluate(job, facts, SETTINGS)})
            for kind in ("resume", "cover"):
                document = generate(store, job, kind)
                (out / f"{job['id']}-{kind}.pdf").write_bytes((store.home / "documents" / f"{document['id']}.pdf").read_bytes())
                documents[f"{job['id']}-{kind}"] = document["lines"]
    jobs.sort(key=lambda job: -job["match"]["score"])
    (WEB / "app" / "demo-data.json").write_text(
        json.dumps(dict(settings=SETTINGS, facts=facts, jobs=jobs, documents=documents), ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8")
    for job in jobs:
        print(job["match"]["score"], job["match"]["qualified"], job["title"], "·", job["company"])


if __name__ == "__main__":
    main()
