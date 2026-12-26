
"""
EvalAI: Regex-based grouping of OCR text by answer headings.

Preserves OCR text verbatim.
Performs structural grouping only.
No OCR correction, AI classification, or grading.
"""

import json
import re
from pathlib import Path


# ============================================================
# 1. COMMON PATH CONFIGURATION
# ============================================================

MODULE_DIR = Path(__file__).resolve().parent
DATA_DIR = MODULE_DIR / "data"

OUTPUT_DIR = DATA_DIR / "outputs" / "Social_Science"

INPUT_PATH = OUTPUT_DIR / "final_ocr_output.json"
GROUPED_OUTPUT_PATH = OUTPUT_DIR / "grouped_answers.json"


# ============================================================
# 2. REGEX PATTERNS
# ============================================================

# Handles:
# Answer no.-07
# Answers no.-12
# A n s w e r n o.-08
# A n s t w e r n o.-07 (OCR error)
# Answer no. -13

ANSWER_RE = re.compile(
    r"^\s*[\$#*\s]*A\s*n\s*s\s*t?\s*w\s*e\s*r\s*s?\s*"
    r"n\s*o\s*\.?\s*[-:–—]?\s*(?:[-:–—]\s*)?"
    r"(?P<number>\d{1,3})\s*[\$#*\s]*$",
    re.IGNORECASE
)

SECTION_RE = re.compile(
    r"^\s*(?:section|part)\s*[-:]?\s*[A-Z0-9IVX]+\s*[:.-]?\s*$",
    re.IGNORECASE
)

METADATA_RE = re.compile(
    r"^\s*(?:roll\s*(?:no|number)|name|class|subject|date|time|"
    r"exam(?:ination)?\s*(?:name|id)?|"
    r"student\s*(?:name|id|role\s*no)|paper\s*(?:code|id))\s*[:.-]",
    re.IGNORECASE
)

# Detects objective/MCQ answer lines, e.g.:
# (i) (b) Third class
# (ii) (d) Lots of people
# v) (a) Marie Curie

OBJECTIVE_RE = re.compile(
    r"^\s*\(?\s*(?:i{1,3}|iv|v|vi|vii|viii|ix|x|\d+)"
    r"\s*\)?\s*[).:-]?\s*"
    r"\(?\s*[a-d]\s*\)?\s+.+$",
    re.IGNORECASE
)


# ============================================================
# 3. TEXT HELPERS
# ============================================================

def clean_for_match(line):
    """Normalize whitespace only for pattern matching."""

    return re.sub(r"\s+", " ", str(line)).strip()


def answer_number(line):
    """Return a zero-padded answer number if a heading matches."""

    match = ANSWER_RE.match(clean_for_match(line))

    if match:
        return match.group("number").zfill(2)

    return None


# ============================================================
# 4. LOAD OCR JSON
# ============================================================

def load_pages(path):
    """Load OCR output containing page records."""

    path = Path(path)

    if not path.exists():
        raise FileNotFoundError(
            f"OCR input file not found: {path}"
        )

    data = json.loads(
        path.read_text(encoding="utf-8")
    )

    if isinstance(data, dict):
        for key in ("pages", "results", "ocr_output"):
            if isinstance(data.get(key), list):
                data = data[key]
                break

    if not isinstance(data, list):
        raise ValueError(
            "Expected OCR JSON as a list of page records."
        )

    return data


def page_text(page):
    """Extract page text without modifying its contents."""

    value = page.get("text", "")

    if value is None:
        return ""

    if isinstance(value, list):
        return "\n".join(str(item) for item in value)

    return str(value)


# ============================================================
# 5. GROUP ANSWERS
# ============================================================

def group_answers(pages):

    answers = {}
    unassigned = []
    metadata = []
    boundaries = []
    objective_blocks = []

    current_number = None
    current_lines = []

    total_lines = 0

    def flush():
        """Save the current answer while preserving original lines."""

        nonlocal current_number, current_lines

        if current_number is None:
            return

        key = current_number

        if key not in answers:
            answers[key] = {
                "question_number": key,
                "text": "",
                "lines": [],
                "pages": [],
                "attempted": False
            }

        answers[key]["lines"].extend(current_lines)

        answers[key]["text"] = "\n".join(
            item["text"]
            for item in answers[key]["lines"]
        )

        answers[key]["pages"] = sorted({
            item["page_number"]
            for item in answers[key]["lines"]
        })

        answers[key]["attempted"] = any(
            item["text"].strip()
            for item in answers[key]["lines"]
        )

        current_number = None
        current_lines = []

    # Process pages in input order.
    for idx, page in enumerate(pages, 1):

        page_num = page.get("page_number", idx)

        page_name = page.get(
            "page_name",
            f"page_{page_num}"
        )

        for line_idx, raw in enumerate(
            page_text(page).splitlines(), 1
        ):

            total_lines += 1

            # Preserve original OCR text in every record.
            rec = {
                "page_number": page_num,
                "page_name": page_name,
                "line_number": line_idx,
                "text": raw
            }

            norm = clean_for_match(raw)

            # A new answer heading starts a new answer.
            num = answer_number(raw)

            if num:
                flush()

                current_number = num

                current_lines = [{
                    **rec,
                    "line_type": "answer_start"
                }]

                continue

            # Section boundary.
            if SECTION_RE.match(norm):
                flush()

                boundaries.append({
                    **rec,
                    "line_type": "section_boundary"
                })

                continue

            # Metadata.
            if METADATA_RE.match(norm):
                metadata.append({
                    **rec,
                    "line_type": "metadata"
                })

                continue

            # Objective block.
            # Do not interrupt an already active theory answer.
            if current_number is None and OBJECTIVE_RE.match(norm):

                objective_blocks.append({
                    **rec,
                    "line_type": "objective"
                })

                continue

            # Continuation of the active answer.
            if current_number is not None:

                current_lines.append({
                    **rec,
                    "line_type": "continuation"
                })

                continue

            # Everything else remains unclassified.
            if raw.strip():

                unassigned.append({
                    **rec,
                    "line_type": "unclassified"
                })

    # Save the final answer.
    flush()

    # ========================================================
    # 6. GROUP UNASSIGNED LINES INTO PASSAGES
    # ========================================================

    passages = []
    active = []
    active_page = None

    for item in unassigned:

        if active and item["page_number"] != active_page:

            passages.append({
                "pages": sorted({
                    x["page_number"] for x in active
                }),
                "text": "\n".join(
                    x["text"] for x in active
                ),
                "lines": active
            })

            active = []

        active.append(item)
        active_page = item["page_number"]

    if active:

        passages.append({
            "pages": sorted({
                x["page_number"] for x in active
            }),
            "text": "\n".join(
                x["text"] for x in active
            ),
            "lines": active
        })

    # ========================================================
    # 7. SUMMARY
    # ========================================================

    summary = {
        "pages_processed": len(pages),
        "answers_found": len(answers),
        "objective_lines": len(objective_blocks),
        "unassigned_nonblank_lines": len(unassigned),
        "metadata_lines": len(metadata),
        "section_boundaries": len(boundaries),
        "ocr_lines_processed": total_lines,
        "note": (
            "OCR text is preserved verbatim; "
            "regex grouping only, no grading or correction."
        )
    }

    return {
        "answers": answers,
        "objective_blocks": objective_blocks,
        "unassigned_passages": passages,
        "metadata_lines": metadata,
        "section_boundaries": boundaries,
        "summary": summary
    }


# ============================================================
# 8. MAIN
# ============================================================

def main():

    print("=" * 55)
    print("EVALAI QUESTION-ANSWER GROUPING")
    print("=" * 55)

    print("Input:", INPUT_PATH)
    print("Output:", GROUPED_OUTPUT_PATH)

    if not INPUT_PATH.exists():
        raise FileNotFoundError(
            f"Missing OCR input file: {INPUT_PATH}\n"
            "Run ocr_pipeline.py first."
        )

    # Load page-wise OCR output.
    pages = load_pages(INPUT_PATH)

    print(f"\nPages loaded: {len(pages)}")

    # Group answers using regex.
    result = group_answers(pages)

    # Save grouped output in the common output directory.
    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    GROUPED_OUTPUT_PATH.write_text(
        json.dumps(
            result,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    # Print summary.
    print("\n========== GROUPING SUMMARY ==========")

    print(
        json.dumps(
            result["summary"],
            ensure_ascii=False,
            indent=4
        )
    )

    print("\n========== ANSWERS FOUND ==========")

    for number, answer in sorted(
        result["answers"].items(),
        key=lambda item: int(item[0])
    ):

        print(
            f"Answer {number}: "
            f"{len(answer['lines'])} lines | "
            f"Pages: {answer['pages']} | "
            f"Attempted: {answer['attempted']}"
        )

    print("\n========== OBJECTIVE BLOCK ==========")

    print(
        "Objective lines:",
        len(result["objective_blocks"])
    )

    print("\n========== UNASSIGNED PASSAGES ==========")

    for passage in result["unassigned_passages"]:

        print("\nPages:", passage["pages"])

        for item in passage["lines"]:
            print(
                f"Page {item['page_number']}, "
                f"Line {item['line_number']}: "
                f"{item['text']}"
            )

    print("\nSaved:", GROUPED_OUTPUT_PATH)


if __name__ == "__main__":
    main()
