"""Read a curriculum PDF and suggest course details, curriculum modules and weekly tasks.

Used by the Courses module's "Auto-fill from curriculum PDF" feature. Nothing here
writes to the database: the Lead reviews every suggestion before it is saved.

Works with PDFs that contain selectable text (exported from Word, Google Docs, Canva,
LaTeX, ...). Scanned PDFs have no text layer and are reported as such, so the Lead
can enter the details manually instead.

Recognised layout (case-insensitive, flexible punctuation):

* Title: the largest text on the first page.
* Tagline: the text right under the title.
* Overview facts: "Duration", "Sessions", "For", "Level", "Core Stack", ... label/value pairs.
* Outcomes: bullets under a "What students will learn" / "Learning outcomes" heading.
* Units: "Week 3", "Module 2 - Title", "Unit 4: Title", "Chapter 1", "Day 5", "Lesson 2"...
  with the title on the same line or the next line.
* Unit content: "Session 5" / "Lecture 2" items (``Name: details``) and bullet lists.
* Tasks: "Weekly Task", "Assignment", "Homework", "Lab", "Exercise", "Practice" lines.
"""

import re
from collections import Counter
from dataclasses import dataclass

import pymupdf

MAX_PAGES = 60
MAX_UNITS = 52
MAX_TOPICS = 40
TITLE_LIMIT = 180
SHORT_DESCRIPTION_LIMIT = 240
DESCRIPTION_LIMIT = 6000
SUMMARY_LIMIT = 2000
TOPIC_LIMIT = 200
MIN_TEXT_CHARACTERS = 40

BULLETS = "•●▪◦‣⁃∙·■□–—‒➢➔✓✔�*-"
UNIT_WORDS = ("week", "module", "unit", "chapter", "day", "lesson", "part", "topic")
SESSION_WORDS = ("session", "lecture", "class", "lab session")
TASK_PATTERN = re.compile(
    r"^(?:weekly\s+task|weekly\s+assignment|task|assignment|homework|home\s*work|lab(?:\s+task)?|exercise|"
    r"practice(?:\s+task)?|mini[\s-]*project|challenge|activity)s?\s*(?:[:\-–—|]\s*(?P<rest>.*))?$",
    re.IGNORECASE,
)
SECTION_PATTERN = re.compile(r"^\d{1,2}\s*[.)]\s+\S")
GROUP_PATTERN = re.compile(r"^(?:month|phase|term|semester|level|stage)\s*\d+\b", re.IGNORECASE)
PAGE_NUMBER_PATTERN = re.compile(r"^(?:page\s*)?\d+(?:\s*(?:of|/)\s*\d+)?$", re.IGNORECASE)
OUTCOME_HEADING = re.compile(
    r"(what (?:students|you|learners|participants) will learn|learning outcomes|course outcomes|"
    r"learning objectives|course objectives|objectives|you will learn|key outcomes)",
    re.IGNORECASE,
)
JOINING_ENDINGS = (",", "&", "/", "-", "–", "(", ":", "+", " and", " or", " of", " to", " the", " with", " a", " an", " in", " for")

# Overview labels worth showing to students, in the order they appear in the description.
OVERVIEW_LABELS = {
    "duration": "Duration",
    "course duration": "Duration",
    "program duration": "Duration",
    "sessions": "Sessions",
    "schedule": "Schedule",
    "for": "Who it is for",
    "audience": "Who it is for",
    "target audience": "Who it is for",
    "who can join": "Who it is for",
    "eligibility": "Who it is for",
    "prerequisites": "Prerequisites",
    "pre-requisites": "Prerequisites",
    "level": "Level",
    "learning mode": "Learning mode",
    "mode": "Learning mode",
    "core stack": "Core stack",
    "tech stack": "Tech stack",
    "technologies": "Technologies",
    "tools": "Tools",
    "final goal": "Final goal",
    "goal": "Goal",
    "conducted by": "Conducted by",
    "instructor": "Instructor",
}


class CurriculumReadError(Exception):
    """The PDF could not be turned into curriculum suggestions; the message is shown to the Lead."""


@dataclass
class Line:
    text: str
    size: float
    bold: bool
    page: int
    block: int
    bullet: bool


def _clean(text):
    text = text.replace(" ", " ").replace("​", "")
    return re.sub(r"\s+", " ", text).strip()


def _strip_bullet(text):
    stripped = text.lstrip(BULLETS).strip()
    if stripped != text and stripped:
        return stripped, True
    numbered = re.match(r"^\(?([a-z]|[ivx]{1,4})\)\s+(.*)$", text, re.IGNORECASE)
    if numbered:
        return numbered.group(2), True
    return text, False


def _clip(text, limit):
    text = text.strip()
    if len(text) <= limit:
        return text
    cut = text[: limit - 1].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return cut + "…"


def _read_lines(data):
    try:
        document = pymupdf.open(stream=data, filetype="pdf")
    except Exception as error:  # PyMuPDF raises several error types for damaged files.
        raise CurriculumReadError("This file could not be opened as a PDF.") from error
    with document:
        if document.needs_pass:
            raise CurriculumReadError("This PDF is password-protected. Upload an unlocked copy.")
        if document.page_count == 0:
            raise CurriculumReadError("This file could not be opened as a PDF.")
        if document.page_count > MAX_PAGES:
            raise CurriculumReadError(
                "This PDF has {} pages. Auto-fill reads curriculum documents of up to {} pages.".format(
                    document.page_count, MAX_PAGES
                )
            )
        lines = []
        block_id = 0
        for page in document:
            for block in page.get_text("dict", sort=True).get("blocks", []):
                block_id += 1
                for raw_line in block.get("lines", []):
                    spans = [span for span in raw_line.get("spans", []) if span.get("text", "").strip()]
                    if not spans:
                        continue
                    text = _clean("".join(span["text"] for span in raw_line["spans"]))
                    text, bullet = _strip_bullet(text)
                    if not text:
                        continue
                    lines.append(Line(
                        text=text,
                        size=round(max(span["size"] for span in spans), 1),
                        bold=all(span["flags"] & 16 or "bold" in span.get("font", "").lower() for span in spans),
                        page=page.number,
                        block=block_id,
                        bullet=bullet,
                    ))
        metadata_title = _clean((document.metadata or {}).get("title") or "")
        page_count = document.page_count
    return lines, page_count, metadata_title


def _drop_running_text(lines, page_count):
    """Remove page numbers and headers/footers that repeat on most pages."""
    pages_with = Counter()
    for text in {(line.text, line.page) for line in lines}:
        pages_with[text[0]] += 1
    repeated = {text for text, count in pages_with.items() if page_count >= 2 and count >= max(2, page_count * 0.6)}
    return [
        line for line in lines
        if line.text not in repeated and not PAGE_NUMBER_PATTERN.match(line.text) and not set(line.text) <= set("_-.= ")
    ]


def _body_size(lines):
    sizes = Counter(line.size for line in lines)
    return sizes.most_common(1)[0][0] if sizes else 10.0


def _is_heading(line, body_size):
    return bool(SECTION_PATTERN.match(line.text)) or (line.bold and line.size >= body_size * 1.25 and len(line.text) <= 90)


def _unit_match(text):
    match = re.match(
        r"^(?P<word>{})\s*[-–:#]?\s*(?P<number>\d{{1,2}})\b\s*(?:[:\-–—|.)]\s*)?(?P<title>.*)$".format(
            "|".join(UNIT_WORDS)
        ),
        text,
        re.IGNORECASE,
    )
    if not match:
        return None
    title = match.group("title").strip()
    # "Week 3 covers loops and arrays in detail ..." is a sentence, not a heading.
    if len(title) > 90 or title.endswith("."):
        return None
    return match.group("word").lower(), int(match.group("number")), title


def _session_match(text):
    match = re.match(
        r"^(?:{})\s*[-–:#]?\s*(\d{{1,3}})\b\s*(?:[:\-–—|.)]\s*)?(?P<rest>.*)$".format(
            "|".join(word.replace(" ", r"\s+") for word in SESSION_WORDS)
        ),
        text,
        re.IGNORECASE,
    )
    return match.group("rest").strip() if match else None


def _continues(previous, line):
    """True when ``line`` is the wrapped continuation of ``previous``."""
    if not previous or line.bullet:
        return False
    if line.text[:1].islower() or line.text[:1] in ",;)":
        return True
    lowered = previous.lower()
    return lowered.endswith(JOINING_ENDINGS)


def _title_and_tagline(lines, metadata_title, file_name):
    first_page = [line for line in lines if line.page == 0] or lines[:30]
    candidates = [
        line for line in first_page
        if 2 <= len(line.text.split()) <= 16 and len(line.text) <= TITLE_LIMIT and not SECTION_PATTERN.match(line.text)
    ]
    title_line = max(candidates, key=lambda line: line.size, default=None)
    title = title_line.text if title_line else ""
    tagline = []
    if title_line:
        index = lines.index(title_line)
        # A title can wrap onto a second line of the same size.
        if index + 1 < len(lines) and lines[index + 1].size == title_line.size and lines[index + 1].page == title_line.page:
            title = "{} {}".format(title, lines[index + 1].text)
            index += 1
        for line in lines[index + 1: index + 6]:
            if _is_heading(line, title_line.size * 0.6) or line.size >= title_line.size or _unit_match(line.text):
                break
            if line.bold and tagline:
                break
            tagline.append(line.text)
            if line.text.endswith((".", "!", "?")):
                break
    if not title:
        title = metadata_title or re.sub(r"[_\-]+", " ", re.sub(r"\.pdf$", "", file_name or "", flags=re.IGNORECASE)).strip()
    return _clip(title, TITLE_LIMIT), _clip(" ".join(tagline), SHORT_DESCRIPTION_LIMIT)


def _overview(lines, stop_index):
    facts = []
    seen = set()
    for index, line in enumerate(lines[:stop_index]):
        label = OVERVIEW_LABELS.get(line.text.lower().rstrip(":").strip())
        inline_value = None
        if label is None and ":" in line.text:
            head, _, tail = line.text.partition(":")
            label = OVERVIEW_LABELS.get(head.lower().strip())
            inline_value = tail.strip() if label else None
        if not label or label in seen:
            continue
        value = inline_value
        if not value and index + 1 < stop_index:
            following = lines[index + 1]
            if not following.bold or following.size < line.size:
                value = following.text
        if value and len(value) <= 300:
            facts.append((label, value))
            seen.add(label)
    return facts


def _outcomes(lines, body_size):
    for index, line in enumerate(lines):
        if not OUTCOME_HEADING.search(line.text) or len(line.text) > 80:
            continue
        items = []
        for following in lines[index + 1:]:
            if _is_heading(following, body_size) or _unit_match(following.text):
                break
            if following.bullet or not items:
                items.append(following.text)
            elif _continues(items[-1], following):
                items[-1] = "{} {}".format(items[-1], following.text)
            else:
                break
        items = [item for item in items if len(item) > 3]
        if len(items) >= 2:
            return items[:20]
    return []


def _duration_weeks(facts):
    for label, value in facts:
        if label != "Duration":
            continue
        weeks = re.search(r"(\d{1,2})\s*weeks?", value, re.IGNORECASE)
        if weeks:
            return int(weeks.group(1))
        months = re.search(r"(\d{1,2})\s*months?", value, re.IGNORECASE)
        if months:
            return int(months.group(1)) * 4
    return None


def _split_topic(text):
    name, separator, detail = text.partition(":")
    if separator and 2 <= len(name) <= 80 and detail.strip():
        return name.strip(), detail.strip()
    return text.strip(), ""


def _units(lines, body_size):
    """Find the repeated unit headings (weeks, modules, ...) and what each one contains."""
    found = [(index, _unit_match(line.text)) for index, line in enumerate(lines)]
    found = [(index, match) for index, match in found if match]
    if not found:
        return None, [], []
    counts = Counter(match[0] for _, match in found)
    word = max(counts, key=lambda key: (counts[key], -UNIT_WORDS.index(key)))
    if counts[word] < 2:
        return None, [], []
    headings = [(index, match) for index, match in found if match[0] == word]

    units, tasks = [], []
    seen_numbers = set()
    for position, (start, (_, number, title)) in enumerate(headings):
        if number in seen_numbers:
            continue
        seen_numbers.add(number)
        end = headings[position + 1][0] if position + 1 < len(headings) else len(lines)
        body = lines[start + 1:end]
        if not title and body and not _session_match(body[0].text) and not TASK_PATTERN.match(body[0].text) and len(body[0].text) <= 90:
            title = body[0].text
            body = body[1:]

        topics, details, summary_lines, unit_tasks = [], [], [], []
        current = None  # ("topic" | "task" | "summary", text)

        def close():
            nonlocal current
            if not current:
                return
            kind, text = current
            if kind == "topic":
                name, detail = _split_topic(text)
                topics.append(name)
                details.append("{} — {}".format(name, detail) if detail else name)
            elif kind == "task" and text:
                unit_tasks.append(text)
            elif kind == "summary":
                summary_lines.append(text)
            current = None

        for line in body:
            if SECTION_PATTERN.match(line.text) or (_is_heading(line, body_size) and not line.bullet):
                close()
                break  # The unit plan has ended (e.g. "8. Final Project").
            if GROUP_PATTERN.match(line.text):
                close()
                current = ("skip", "")
                continue
            session = _session_match(line.text)
            if session is not None:
                close()
                current = ("topic", session)
                continue
            task = TASK_PATTERN.match(line.text)
            if task and len(line.text) <= 120:
                close()
                current = ("task", (task.group("rest") or "").strip())
                continue
            if line.bullet:
                close()
                current = ("topic", line.text)
                continue
            if current and current[0] == "skip":
                continue
            if current and (not current[1] or _continues(current[1], line)):
                current = (current[0], "{} {}".format(current[1], line.text).strip())
                continue
            if current and current[0] in ("topic", "task"):
                close()
                # Plain text after a topic or task belongs to a heading we do not model
                # (e.g. "Month 2" group titles); ignore it until the next item.
                current = ("skip", "")
                continue
            if not topics and not unit_tasks:
                if current and current[0] == "summary":
                    current = ("summary", "{} {}".format(current[1], line.text))
                else:
                    close()
                    current = ("summary", line.text)
        close()

        label = word.capitalize()
        unit_title = _clip(title or "{} {}".format(label, number), TITLE_LIMIT)
        summary = "\n".join(details) if details else " ".join(summary_lines)
        units.append({
            "number": number,
            "label": label,
            "title": unit_title,
            "summary": _clip(summary, SUMMARY_LIMIT),
            "topics": [_clip(topic, TOPIC_LIMIT) for topic in topics[:MAX_TOPICS]],
        })
        for task_text in unit_tasks:
            name, _ = _split_topic(task_text)
            task_title = name if name != task_text.strip() and len(name) <= 60 else "{} {} task: {}".format(label, number, unit_title)
            tasks.append({
                "number": number,
                "week_number": number if word == "week" and number <= 52 else None,
                "title": _clip(task_title, TITLE_LIMIT),
                "instructions": _clip(task_text, SUMMARY_LIMIT),
            })
        if len(units) >= MAX_UNITS:
            break
    return word, units, tasks


def _description(tagline, facts, outcomes, unit_word, units):
    parts = []
    if tagline:
        parts.append(tagline)
    if facts:
        parts.append("\n".join("{}: {}".format(label, value) for label, value in facts))
    if outcomes:
        parts.append("What you will learn:\n" + "\n".join("• {}".format(item) for item in outcomes))
    elif units:
        parts.append("Curriculum: {} {}s — {}.".format(
            len(units), unit_word, ", ".join(unit["title"] for unit in units[:6]) + ("…" if len(units) > 6 else "")
        ))
    return _clip("\n\n".join(parts), DESCRIPTION_LIMIT)


def extract_curriculum(data, file_name=""):
    """Return suggested course fields, modules and tasks for the PDF bytes in ``data``."""
    lines, page_count, metadata_title = _read_lines(data)
    if sum(len(line.text) for line in lines) < MIN_TEXT_CHARACTERS:
        raise CurriculumReadError(
            "This PDF has no selectable text, so it looks scanned. Auto-fill works with PDFs exported from "
            "Word, Google Docs or Canva. Upload a text-based copy, or enter the details manually."
        )
    lines = _drop_running_text(lines, page_count)
    body_size = _body_size(lines)

    title, tagline = _title_and_tagline(lines, metadata_title, file_name)
    unit_word, units, tasks = _units(lines, body_size)
    first_unit = next((index for index, line in enumerate(lines) if unit_word and _unit_match(line.text)), len(lines))
    facts = _overview(lines, first_unit)
    outcomes = _outcomes(lines[:first_unit], body_size)
    duration = _duration_weeks(facts)
    if duration is None and unit_word == "week" and units:
        duration = max(unit["number"] for unit in units)

    warnings = []
    if not units:
        warnings.append(
            "No week-by-week or module plan was found, so only the course details were filled. "
            "Add modules yourself in the Curriculum tab."
        )
    elif not tasks:
        warnings.append("No weekly tasks or assignments were found in the plan.")
    if not tagline:
        warnings.append("No one-line summary was found under the title; write the short description yourself.")

    return {
        "file_name": file_name,
        "pages": page_count,
        "course": {
            "title": title,
            "short_description": tagline,
            "description": _description(tagline, facts, outcomes, unit_word, units),
            "duration_weeks": duration,
        },
        "facts": [{"label": label, "value": value} for label, value in facts],
        "outcomes": outcomes,
        "unit_label": unit_word.capitalize() if unit_word else "",
        "modules": units,
        "tasks": tasks,
        "warnings": warnings,
    }
