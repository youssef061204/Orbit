from html import escape
from io import BytesIO
from pathlib import Path
import re

from docx import Document
from pypdf import PdfReader
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph, SimpleDocTemplate

from .store import digest, now


def extract(name, data):
    suffix = Path(name).suffix.casefold()
    if suffix == ".pdf":
        return [(f"Page {i}", page.extract_text() or "") for i, page in enumerate(PdfReader(BytesIO(data)).pages, 1)]
    if suffix == ".docx":
        return [(f"Paragraph {i}", p.text) for i, p in enumerate(Document(BytesIO(data)).paragraphs, 1)]
    if suffix in {".txt", ".md", ".csv"}:
        return [("Document", data.decode("utf-8-sig"))]
    raise ValueError("Supported documents are PDF, DOCX, TXT, Markdown, and CSV.")


def import_source(store, filename, data):
    sections = extract(filename, data)
    if not any(value.strip() for _, value in sections):
        raise ValueError("No extractable text. Use a text-based PDF or paste the relevant facts.")
    source = store.put("sources", {"filename": Path(filename).name, "sections": sections})
    heading = "Imported statement"
    for location, section in sections:
        for line in section.splitlines():
            line = line.strip()
            if not line:
                continue
            if line.lower() in {"skills", "education", "experience", "projects", "technical skills"}:
                heading = line.title()
                continue
            label, sep, value = line.partition(":")
            if sep and label.casefold() in {"skills", "technical skills"}:
                candidates = [("Skill", item.strip()) for item in value.split(",")]
            elif sep and len(label) <= 40:
                candidates = [(label.strip(), value.strip())]
            else:
                candidates = [(heading, line)]
            for label, value in candidates:
                if value:
                    store.put("facts", dict(label=label, value=value, verified=False,
                                            source_id=source["id"], location=location, excerpt=line))
    return source


def generate(store, job, kind):
    facts = [fact for fact in store.all("facts") if fact["verified"]]
    if not facts:
        raise ValueError("Verify at least one profile fact first.")
    description = (job["title"] + " " + job["description"]).casefold()
    keywords = set(re.findall(r"[\w+#.]+", description))
    def relevance(fact):
        return len(set(re.findall(r"[\w+#.]+", fact["value"].casefold())) & keywords)

    names = [item for item in facts if item["label"].casefold() in {"name", "full name"}]
    contacts = [item for item in facts if item["label"].casefold() in {"email", "phone", "portfolio", "github", "linkedin"}]
    public_labels = {"experience", "education", "projects", "project", "work experience", "professional experience",
                     "skills", "skill", "technical skills", "achievement", "achievements", "certifications",
                     "certification", "publications", "research", "gpa", "degree", "graduation date"}
    remaining = sorted((item for item in facts if item["label"].casefold() in public_labels),
                       key=relevance, reverse=True)
    if not remaining and not names:
        raise ValueError("Add or verify résumé facts such as Education, Experience, Project, or Skill.")
    selected = names[:1] + contacts[:4] + remaining[:14]
    heading = names[0]["value"] if names else ("Résumé" if kind == "resume" else "Cover Letter")
    lines = [heading]
    lines += [item["value"] for item in contacts[:4]]
    if kind == "cover":
        lines += ["Dear Hiring Team,", f"I am applying for the {job['title']} position at {job['company']}.",
                  "The following highlights from my background are relevant to the role."]
    lines.extend(f"{item['label']} — {item['value']}" for item in selected if item in remaining)
    if kind == "cover":
        lines.extend(["Thank you for considering my application.", "Sincerely,", heading])
    buffer = BytesIO()
    for font_size in (11, 10, 9):
        buffer.seek(0)
        buffer.truncate()
        body = ParagraphStyle("body", fontName="Helvetica", fontSize=font_size, leading=font_size + 4, spaceAfter=5)
        title = ParagraphStyle("title", parent=body, fontName="Helvetica-Bold", fontSize=19, leading=24, spaceAfter=12)
        SimpleDocTemplate(buffer, topMargin=38, bottomMargin=38, leftMargin=44, rightMargin=44).build(
            [Paragraph(escape(line), title if i == 0 else body) for i, line in enumerate(lines)])
        data = buffer.getvalue()
        reader = PdfReader(BytesIO(data))
        if len(reader.pages) == 1 and reader.pages[0].extract_text().strip():
            break
    else:
        raise ValueError("Document does not fit one page. Shorten the verified statements.")
    key = digest([job["id"], kind, lines])
    folder = store.home / "documents"
    folder.mkdir(exist_ok=True)
    path = folder / f"{key}.pdf"
    path.write_bytes(data)
    return store.put("documents", dict(id=key, job_id=job["id"], type=kind, lines=lines,
                                       fact_ids=[item["id"] for item in selected], approved=False, created=now()))
