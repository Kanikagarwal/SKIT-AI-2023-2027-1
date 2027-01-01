
"""
EvalAI - Groq-Based Question Answer Grouping
Model: openai/gpt-oss-120b

Responsibilities:
1. Load PaddleOCR-VL output.
2. Preserve original OCR lines.
3. Classify lines using Groq.
4. Identify answer headings and question numbers.
5. Reconstruct answers using Python.
6. Preserve unassigned and uncertain lines.
7. Detect duplicate answer numbers.
8. Validate that every OCR line is accounted for exactly once.

No grading, OCR correction, or answer rewriting.
"""

import os
import re
import json
import argparse

from pathlib import Path
from collections import defaultdict

from dotenv import load_dotenv
from groq import Groq


# ============================================================
# CONFIGURATION
# ============================================================

# Load .env from the same directory as this Python file.
MODULE_DIR = Path(__file__).resolve().parent
load_dotenv(MODULE_DIR / ".env")

MODEL_NAME = "openai/gpt-oss-120b"

BATCH_SIZE = 30
MAX_RETRIES = 3

VALID_CATEGORIES = {
    "answer_start",
    "continuation",
    "section_boundary",
    "objective_block",
    "metadata",
    "unclassified"
}


# ============================================================
# GROQ CLIENT
# ============================================================

def get_groq_client():

    api_key = os.environ.get("GROQ_API_KEY")

    if not api_key:
        raise ValueError(
            "GROQ_API_KEY not found.\n"
            "Create a .env file in the ocr-module directory "
            "and add GROQ_API_KEY=your_actual_key"
        )

    return Groq(api_key=api_key)


# ============================================================
# JSON HELPERS
# ============================================================

def load_json(file_path):

    file_path = Path(file_path)

    if not file_path.exists():
        raise FileNotFoundError(
            f"File not found: {file_path}"
        )

    with open(file_path, "r", encoding="utf-8") as file:
        return json.load(file)


def save_json(data, file_path):

    file_path = Path(file_path)

    file_path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    with open(file_path, "w", encoding="utf-8") as file:
        json.dump(
            data,
            file,
            ensure_ascii=False,
            indent=4
        )

    print(f"\nSaved: {file_path}")


# ============================================================
# OCR INPUT HELPERS
# ============================================================

def page_text(page):

    text = page.get("text", "")

    return text if isinstance(text, str) else ""


def load_pages(input_path):

    data = load_json(input_path)

    if not isinstance(data, list):
        raise ValueError(
            "OCR input must contain a list of page records."
        )

    for index, page in enumerate(data):

        if not isinstance(page, dict):
            raise ValueError(
                f"Invalid page record at index {index}."
            )

    return data


# ============================================================
# BUILD ORIGINAL OCR LINE RECORDS
# ============================================================

def build_line_records(pages):

    records = []

    global_id = 1

    for page_index, page in enumerate(pages):

        page_number = page.get(
            "page_number",
            page_index + 1
        )

        text = page_text(page)

        for line_number, raw_line in enumerate(
            text.splitlines(),
            start=1
        ):

            # Ignore blank lines only.
            # Preserve every nonblank OCR line exactly.
            if not raw_line.strip():
                continue

            records.append({
                "id": global_id,
                "page_number": page_number,
                "line_number": line_number,
                "text": raw_line
            })

            global_id += 1

    return records


# ============================================================
# GROQ CLASSIFICATION PROMPT
# ============================================================

def build_prompt(batch, all_records):

    # Use the complete OCR sequence for context.
    # This also provides context across batch boundaries.
    record_by_id = {
        record["id"]: record
        for record in all_records
    }

    inputs = []

    for record in batch:

        current_id = record["id"]

        previous_record = record_by_id.get(
            current_id - 1
        )

        next_record = record_by_id.get(
            current_id + 1
        )

        inputs.append({
            "id": current_id,
            "page": record["page_number"],
            "line_number": record["line_number"],

            "previous_line": (
                previous_record["text"]
                if previous_record else None
            ),

            "current_line": record["text"],

            "next_line": (
                next_record["text"]
                if next_record else None
            )
        })

    return f"""
You are an OCR question-answer grouping classifier
for handwritten student examination answer sheets.

Your task is to classify every supplied OCR line.

CLASSIFY EACH LINE INTO EXACTLY ONE CATEGORY.

CATEGORIES:

1. answer_start

A heading identifying the beginning of a student's
answer and its question number.

Examples:
Answer no.-07
Answer No. 8
Answers no.-12
Answer no. -13
A n s w e r n o.-07

2. continuation

Answer body text, explanations, paragraphs,
equations, diagrams described through OCR text,
and continuation of an existing answer.

3. section_boundary

Examples:
Section-A
Section-B
Part-I
Part-II

4. objective_block

MCQ questions, options, objective responses,
and clearly identifiable objective content.

5. metadata

Student name, roll number, subject, class,
examination details and other metadata.

6. unclassified

Anything that cannot confidently be classified.

IMPORTANT INSTRUCTIONS:

- Use previous_line and next_line as context.
- Handwritten headings may contain OCR spacing errors.
- Recognize spaced-out letters when they form an answer heading.
- A standalone number is NOT automatically an answer heading.
- Do not confuse MCQ numbers with theory answer numbers.
- Do not invent question numbers.
- Question numbers must contain digits only.
- Use null if the question number cannot be identified.
- Do not rewrite or correct OCR text.
- Do not summarize student answers.
- Every input ID must appear exactly once.
- Never create extra IDs.
- Do not omit any input line.

CONFIDENCE:

high = clear classification.
medium = likely classification with some ambiguity.
low = uncertain classification.

OUTPUT ONLY VALID JSON:

{{
    "classifications": [
        {{
            "id": 1,
            "category": "answer_start",
            "question_number": "07",
            "confidence": "high"
        }}
    ]
}}

OCR INPUT:

{json.dumps(inputs, ensure_ascii=False)}
"""


# ============================================================
# VALIDATE GROQ RESPONSE
# ============================================================

def normalize_question_number(value):

    if value is None:
        return None

    value = str(value).strip()

    if not re.fullmatch(r"\d{1,3}", value):
        return None

    return value.zfill(2)


def validate_classification(item):

    if not isinstance(item, dict):
        raise ValueError(
            "Classification must be an object."
        )

    line_id = item.get("id")

    if type(line_id) is not int:
        raise ValueError(
            f"Invalid classification ID: {line_id}"
        )

    category = item.get("category")

    if category not in VALID_CATEGORIES:
        raise ValueError(
            f"Invalid classification category: {category}"
        )

    confidence = str(
        item.get("confidence", "low")
    ).lower()

    if confidence not in {"high", "medium", "low"}:
        confidence = "low"

    question_number = None

    if category == "answer_start":

        question_number = normalize_question_number(
            item.get("question_number")
        )

        if question_number is None:
            raise ValueError(
                "Answer heading has an invalid question number."
            )

    return {
        "id": line_id,
        "category": category,
        "question_number": question_number,
        "confidence": confidence
    }


# ============================================================
# CLASSIFY ONE BATCH
# ============================================================

def classify_batch(client, batch, all_records):

    if not batch:
        return []

    expected_ids = {
        record["id"]
        for record in batch
    }

    prompt = build_prompt(
        batch,
        all_records
    )

    last_error = None

    for attempt in range(1, MAX_RETRIES + 1):

        try:

            messages = [
                {
                    "role": "system",
                    "content": (
                        "You are a precise OCR line "
                        "classification system. "
                        "Return valid JSON only."
                    )
                },
                {
                    "role": "user",
                    "content": prompt
                }
            ]

            if last_error is not None:

                messages.append({
                    "role": "user",
                    "content": (
                        "Your previous response was invalid. "
                        "Correct the problem and return all "
                        "required classifications. Error: "
                        f"{str(last_error)}"
                    )
                })

            response = client.chat.completions.create(
                model=MODEL_NAME,
                messages=messages,
                response_format={
                    "type": "json_object"
                },
                temperature=0
            )

            content = (
                response.choices[0].message.content
            )

            if not content:
                raise ValueError(
                    "Groq returned an empty response."
                )

            result = json.loads(content)

            classifications = result.get(
                "classifications"
            )

            if not isinstance(classifications, list):
                raise ValueError(
                    "Missing classifications list."
                )

            validated = [
                validate_classification(item)
                for item in classifications
            ]

            returned_ids = [
                item["id"]
                for item in validated
            ]

            if (
                len(returned_ids) != len(expected_ids)
                or set(returned_ids) != expected_ids
                or len(set(returned_ids)) != len(returned_ids)
            ):

                raise ValueError(
                    "Missing, extra or duplicate classification IDs."
                )

            return validated

        except Exception as error:

            last_error = error

            print(
                f"Batch attempt {attempt}/{MAX_RETRIES} failed: "
                f"{error}"
            )

    raise RuntimeError(
        f"Groq classification failed: {last_error}"
    )


# ============================================================
# CLASSIFY ALL LINES
# ============================================================

def classify_all_lines(records, client):

    classifications_by_id = {}

    total = len(records)

    for start in range(0, total, BATCH_SIZE):

        batch = records[
            start:start + BATCH_SIZE
        ]

        print(
            f"Classifying OCR lines "
            f"{start + 1}-{start + len(batch)} "
            f"of {total}"
        )

        classifications = classify_batch(
            client,
            batch,
            records
        )

        for classification in classifications:

            classifications_by_id[
                classification["id"]
            ] = classification

    if len(classifications_by_id) != total:

        raise ValueError(
            "Not all OCR lines were classified."
        )

    return classifications_by_id


# ============================================================
# LINE RECORD HELPERS
# ============================================================

def make_line_record(record, classification):

    return {
        "id": record["id"],
        "page_number": record["page_number"],
        "line_number": record["line_number"],
        "text": record["text"],
        "category": classification["category"],
        "confidence": classification["confidence"]
    }


def make_passage(lines):

    return {
        "pages": sorted({
            line["page_number"]
            for line in lines
        }),
        "lines": lines,
        "text": "\n".join(
            line["text"]
            for line in lines
        )
    }


# ============================================================
# RECONSTRUCT ANSWERS
# ============================================================

def reconstruct_answers(records, classifications):

    answers = {}

    duplicate_answers = []

    objective_blocks = []
    unassigned_passages = []

    metadata_lines = []
    section_boundaries = []

    review_lines = []

    current_answer = None
    current_objective = []
    current_unassigned = []

    # --------------------------------------------------------
    # FLUSH ANSWER
    # --------------------------------------------------------

    def flush_answer():

        nonlocal current_answer

        if current_answer is None:
            return

        number = current_answer["question_number"]

        current_answer["text"] = "\n".join(
            line["text"]
            for line in current_answer["lines"]
        )

        if number in answers:

            # Preserve duplicate answers separately.
            duplicate_answers.append(
                current_answer
            )

        else:

            answers[number] = current_answer

        current_answer = None

    # --------------------------------------------------------
    # FLUSH OBJECTIVE
    # --------------------------------------------------------

    def flush_objective():

        nonlocal current_objective

        if current_objective:

            objective_blocks.append(
                make_passage(current_objective)
            )

            current_objective = []

    # --------------------------------------------------------
    # FLUSH UNASSIGNED
    # --------------------------------------------------------

    def flush_unassigned():

        nonlocal current_unassigned

        if current_unassigned:

            unassigned_passages.append(
                make_passage(current_unassigned)
            )

            current_unassigned = []

    # --------------------------------------------------------
    # PROCESS LINES IN ORIGINAL ORDER
    # --------------------------------------------------------

    for record in records:

        classification = classifications[
            record["id"]
        ]

        category = classification["category"]

        line = make_line_record(
            record,
            classification
        )

        # Keep low and medium confidence classifications
        # available for manual inspection.
        if classification["confidence"] != "high":
            review_lines.append(line)

        # ----------------------------------------------------
        # ANSWER START
        # ----------------------------------------------------

        if category == "answer_start":

            flush_answer()
            flush_objective()
            flush_unassigned()

            current_answer = {
                "question_number": (
                    classification["question_number"]
                ),
                "pages": [
                    record["page_number"]
                ],
                "lines": [line],
                "text": ""
            }

            continue

        # ----------------------------------------------------
        # CONTINUATION
        # ----------------------------------------------------

        if category == "continuation":

            flush_objective()
            flush_unassigned()

            if current_answer is not None:

                current_answer["lines"].append(line)

                if (
                    record["page_number"]
                    not in current_answer["pages"]
                ):

                    current_answer["pages"].append(
                        record["page_number"]
                    )

            else:

                current_unassigned.append(line)

            continue

        # ----------------------------------------------------
        # SECTION BOUNDARY
        # ----------------------------------------------------

        if category == "section_boundary":

            flush_answer()
            flush_objective()
            flush_unassigned()

            section_boundaries.append(line)

            continue

        # ----------------------------------------------------
        # OBJECTIVE BLOCK
        # ----------------------------------------------------

        if category == "objective_block":

            flush_answer()
            flush_unassigned()

            current_objective.append(line)

            continue

        # ----------------------------------------------------
        # METADATA
        # ----------------------------------------------------

        if category == "metadata":

            flush_answer()
            flush_objective()
            flush_unassigned()

            metadata_lines.append(line)

            continue

        # ----------------------------------------------------
        # UNCLASSIFIED
        # ----------------------------------------------------

        if category == "unclassified":

            flush_objective()
            flush_unassigned()

            # Preserve the current answer. An uncertain line
            # should not automatically terminate an answer.
            current_unassigned.append(line)

            continue

    # --------------------------------------------------------
    # FLUSH REMAINING DATA
    # --------------------------------------------------------

    flush_answer()
    flush_objective()
    flush_unassigned()

    return {
        "answers": answers,
        "duplicate_answers": duplicate_answers,
        "objective_blocks": objective_blocks,
        "unassigned_passages": unassigned_passages,
        "metadata_lines": metadata_lines,
        "section_boundaries": section_boundaries,
        "review_lines": review_lines
    }


# ============================================================
# LINE COVERAGE VALIDATION
# ============================================================

def validate_line_coverage(records, grouped):

    expected_ids = {
        record["id"]
        for record in records
    }

    assigned_ids = []

    # Main answers
    for answer in grouped["answers"].values():

        assigned_ids.extend(
            line["id"]
            for line in answer["lines"]
        )

    # Duplicate answers
    for answer in grouped["duplicate_answers"]:

        assigned_ids.extend(
            line["id"]
            for line in answer["lines"]
        )

    # Objective and unassigned passages
    for collection_name in [
        "objective_blocks",
        "unassigned_passages"
    ]:

        for passage in grouped[collection_name]:

            assigned_ids.extend(
                line["id"]
                for line in passage["lines"]
            )

    # Metadata and section boundaries
    assigned_ids.extend(
        line["id"]
        for line in grouped["metadata_lines"]
    )

    assigned_ids.extend(
        line["id"]
        for line in grouped["section_boundaries"]
    )

    # Check duplicate assignment.
    if len(assigned_ids) != len(set(assigned_ids)):

        raise ValueError(
            "An OCR line has been assigned more than once."
        )

    # Check missing or extra lines.
    if set(assigned_ids) != expected_ids:

        missing = expected_ids - set(assigned_ids)
        extra = set(assigned_ids) - expected_ids

        raise ValueError(
            f"OCR line coverage failure.\n"
            f"Missing IDs: {sorted(missing)}\n"
            f"Extra IDs: {sorted(extra)}"
        )

    return {
        "total_original_lines": len(expected_ids),
        "total_assigned_lines": len(assigned_ids),
        "coverage": "100%"
    }


# ============================================================
# MAIN GROUPING FUNCTION
# ============================================================

def group_answers(pages, client=None):

    if client is None:
        client = get_groq_client()

    records = build_line_records(pages)

    print("\n========== GROQ ANSWER GROUPING ==========")
    print("Pages:", len(pages))
    print("OCR lines:", len(records))
    print("Model:", MODEL_NAME)

    if not records:

        raise ValueError(
            "No nonblank OCR lines found in the input."
        )

    classifications = classify_all_lines(
        records,
        client
    )

    grouped = reconstruct_answers(
        records,
        classifications
    )

    coverage = validate_line_coverage(
        records,
        grouped
    )

    category_counts = defaultdict(int)

    for classification in classifications.values():

        category_counts[
            classification["category"]
        ] += 1

    summary = {
        "pages_processed": len(pages),
        "ocr_lines_processed": len(records),

        "answers_found": len(
            grouped["answers"]
        ),

        "duplicate_answers": len(
            grouped["duplicate_answers"]
        ),

        "objective_blocks": len(
            grouped["objective_blocks"]
        ),

        "unassigned_passages": len(
            grouped["unassigned_passages"]
        ),

        "metadata_lines": len(
            grouped["metadata_lines"]
        ),

        "section_boundaries": len(
            grouped["section_boundaries"]
        ),

        "review_lines": len(
            grouped["review_lines"]
        ),

        "classification_counts": dict(
            category_counts
        ),

        "line_coverage": coverage,

        "model": MODEL_NAME,

        "note": (
            "Groq classifies OCR lines. "
            "Python reconstructs answers using original OCR text. "
            "No OCR correction or answer rewriting is performed."
        )
    }

    return {
        **grouped,

        "classifications": {
            str(line_id): classification
            for line_id, classification
            in classifications.items()
        },

        "summary": summary
    }


# ============================================================
# SAVE GROUPED OUTPUT
# ============================================================

def save_grouped_answers(result, output_path):

    save_json(
        result,
        output_path
    )


# ============================================================
# PIPELINE ENTRY POINT
# ============================================================

def run_grouping(
    input_path,
    output_path=None,
    client=None
):

    pages = load_pages(input_path)

    result = group_answers(
        pages,
        client=client
    )

    if output_path is None:

        output_path = (
            Path(input_path).parent
            / "grouped_answers.json"
        )

    save_grouped_answers(
        result,
        output_path
    )

    print("\n========== GROUPING SUMMARY ==========")

    print(
        json.dumps(
            result["summary"],
            indent=4,
            ensure_ascii=False
        )
    )

    return result


# ============================================================
# COMMAND LINE
# ============================================================

def main():

    parser = argparse.ArgumentParser(
        description="Groq-based EvalAI answer grouping"
    )

    parser.add_argument(
        "--input",
        required=True,
        help="Path to final_ocr_output.json"
    )

    parser.add_argument(
        "--output",
        default=None,
        help="Path for grouped_answers.json"
    )

    args = parser.parse_args()

    run_grouping(
        input_path=args.input,
        output_path=args.output
    )


if __name__ == "__main__":
    main()
