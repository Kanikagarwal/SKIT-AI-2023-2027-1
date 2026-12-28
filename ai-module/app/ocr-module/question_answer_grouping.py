
"""
EvalAI: Regex-based grouping of OCR text by answer headings.

Preserves OCR text verbatim.
Performs structural grouping only.
No OCR correction, AI classification, or grading.
Supports any student's answer-sheet OCR output.
"""

import argparse
import json
import re
from pathlib import Path


# ============================================================
# 1. REGEX PATTERNS
# ============================================================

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

OBJECTIVE_RE = re.compile(
    r"^\s*\(?\s*(?:i{1,3}|iv|v|vi|vii|viii|ix|x|\d+)"
    r"\s*\)?\s*[).:-]?\s*"
    r"\(?\s*[a-d]\s*\)?\s+.+$",
    re.IGNORECASE
)


# ============================================================
# 2. TEXT HELPERS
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
# 3. LOAD OCR JSON
# ============================================================

def load_pages(path):
    """Load OCR output containing page records."""

    path = Path(path)

    if not path.is_file():
        raise FileNotFoundError(
            f"OCR input file not found: {path}"
        )

    try:
        data = json.loads(
            path.read_text(encoding="utf-8")
        )
    except json.JSONDecodeError as error:
        raise ValueError(
            f"Invalid OCR JSON file: {path}"
        ) from error

    if isinstance(data, dict):

        for key in ("pages", "results", "ocr_output"):

            if isinstance(data.get(key), list):
                data = data[key]
                break

    if not isinstance(data, list):
        raise ValueError(
            "Expected OCR JSON as a list of page records."
        )

    for index, page in enumerate(data, start=1):

        if not isinstance(page, dict):
            raise ValueError(
                f"Invalid page record at index {index - 1}."
            )

        if "text" not in page:
            raise ValueError(
                f"Page record {index} is missing the text field."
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
# 4. GROUP ANSWERS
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

    # --------------------------------------------------------
    # PROCESS PAGES IN INPUT ORDER
    # --------------------------------------------------------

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

            # Preserve original OCR text.
            rec = {
                "page_number": page_num,
                "page_name": page_name,
                "line_number": line_idx,
                "text": raw
            }

            norm = clean_for_match(raw)

            # ------------------------------------------------
            # ANSWER HEADING
            # ------------------------------------------------

            num = answer_number(raw)

            if num:

                flush()

                current_number = num

                current_lines = [{
                    **rec,
                    "line_type": "answer_start"
                }]

                continue

            # ------------------------------------------------
            # SECTION BOUNDARY
            # ------------------------------------------------

            if SECTION_RE.match(norm):

                flush()

                boundaries.append({
                    **rec,
                    "line_type": "section_boundary"
                })

                continue

            # ------------------------------------------------
            # METADATA
            # ------------------------------------------------

            if METADATA_RE.match(norm):

                metadata.append({
                    **rec,
                    "line_type": "metadata"
                })

                continue

            # ------------------------------------------------
            # OBJECTIVE BLOCK
            # ------------------------------------------------

            # Do not interrupt an already active theory answer.
            if current_number is None and OBJECTIVE_RE.match(norm):

                objective_blocks.append({
                    **rec,
                    "line_type": "objective"
                })

                continue

            # ------------------------------------------------
            # ANSWER CONTINUATION
            # ------------------------------------------------

            if current_number is not None:

                current_lines.append({
                    **rec,
                    "line_type": "continuation"
                })

                continue

            # ------------------------------------------------
            # UNASSIGNED TEXT
            # ------------------------------------------------

            if raw.strip():

                unassigned.append({
                    **rec,
                    "line_type": "unclassified"
                })

    # Save the final active answer.
    flush()

    # ========================================================
    # 5. GROUP UNASSIGNED LINES INTO PASSAGES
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
    # 6. SUMMARY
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
# 7. SAVE GROUPED OUTPUT
# ============================================================

def save_grouped_answers(result, output_path):

    output_path = Path(output_path)

    output_path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    temporary_path = output_path.with_suffix(
        output_path.suffix + ".tmp"
    )

    temporary_path.write_text(
        json.dumps(
            result,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    temporary_path.replace(output_path)

    return output_path


# ============================================================
# 8. MAIN PIPELINE FUNCTION
# ============================================================

def run_grouping(
    input_path,
    output_path=None
):
    """
    Group OCR output for one student's answer sheet.

    Parameters
    ----------
    input_path : str or Path
        Path to final_ocr_output.json.

    output_path : str or Path, optional
        Destination for grouped_answers.json.
        Defaults to the input file's parent directory.

    Returns
    -------
    dict
        Grouped answer data and summary.
    """

    input_path = Path(input_path)

    if output_path is None:

        output_path = (
            input_path.parent / "grouped_answers.json"
        )

    output_path = Path(output_path)

    print("=" * 55)
    print("EVALAI QUESTION-ANSWER GROUPING")
    print("=" * 55)

    print("Input:", input_path)
    print("Output:", output_path)

    # Load page-wise OCR output.
    pages = load_pages(input_path)

    print(f"\nPages loaded: {len(pages)}")

    # Group answers using regex.
    result = group_answers(pages)

    # Save grouped JSON.
    save_grouped_answers(
        result,
        output_path
    )

    # --------------------------------------------------------
    # PRINT SUMMARY
    # --------------------------------------------------------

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

    print("\nSaved:", output_path)

    return result


# ============================================================
# 9. STANDALONE COLAB / COMMAND-LINE EXECUTION
# ============================================================

def main():

    parser = argparse.ArgumentParser(
        description=(
            "Group OCR text into answers using regex."
        )
    )

    parser.add_argument(
        "--input",
        required=True,
        help="Path to final_ocr_output.json"
    )

    parser.add_argument(
        "--output",
        default=None,
        help="Path to save grouped_answers.json"
    )

    args = parser.parse_args()

    run_grouping(
        input_path=args.input,
        output_path=args.output
    )


if __name__ == "__main__":
    main()
