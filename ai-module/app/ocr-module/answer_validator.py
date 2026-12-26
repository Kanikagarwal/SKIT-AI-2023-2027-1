
"""
EvalAI: Validate grouped OCR answers and source-text coverage.

Input:
    data/outputs/Social_Science/grouped_answers.json
    data/outputs/Social_Science/final_ocr_output.json

Output:
    data/outputs/Social_Science/validation_report.json

Supports dictionary-based and list-based answer formats.
"""

import json
import re
from pathlib import Path
from collections import Counter


# ============================================================
# 1. COMMON PATH CONFIGURATION
# ============================================================

MODULE_DIR = Path(__file__).resolve().parent
DATA_DIR = MODULE_DIR / "data"

OUTPUT_DIR = DATA_DIR / "outputs" / "Social_Science"

INPUT_FILE = OUTPUT_DIR / "grouped_answers.json"
SOURCE_FILE = OUTPUT_DIR / "final_ocr_output.json"
OUTPUT_FILE = OUTPUT_DIR / "validation_report.json"


# ============================================================
# 2. JSON HELPERS
# ============================================================

def load_json(file_path):
    """Load JSON data from a file."""

    file_path = Path(file_path)

    if not file_path.exists():
        raise FileNotFoundError(
            f"File not found: {file_path}"
        )

    with open(file_path, "r", encoding="utf-8") as file:
        return json.load(file)


def save_json(data, file_path):
    """Save JSON data."""

    file_path = Path(file_path)
    file_path.parent.mkdir(parents=True, exist_ok=True)

    with open(file_path, "w", encoding="utf-8") as file:
        json.dump(
            data,
            file,
            ensure_ascii=False,
            indent=4
        )

    print(f"Saved: {file_path}")


def normalize_text(text):
    """
    Normalize whitespace for comparison.

    Original OCR text is never modified.
    """

    return re.sub(
        r"\s+",
        " ",
        str(text or "")
    ).strip()


# ============================================================
# 3. EXTRACT ANSWER RECORDS
# ============================================================

def get_answer_records(data):
    """
    Extract answer records from supported JSON formats.

    Supports:

    1. Dictionary format:
       {
           "answers": {
               "07": {"question_number": "07", "text": "..."},
               "08": {"question_number": "08", "text": "..."}
           }
       }

    2. List format:
       {
           "answers": [
               {"question_number": "07", "text": "..."}
           ]
       }

    3. Direct list of answer records.
    """

    if isinstance(data, list):
        return data

    if isinstance(data, dict):

        possible_keys = (
            "answers",
            "grouped_answers",
            "answer_groups"
        )

        for key in possible_keys:

            value = data.get(key)

            # Dictionary-based grouping output.
            if isinstance(value, dict):

                records = []

                for answer_key, answer_value in value.items():

                    if isinstance(answer_value, dict):

                        record = dict(answer_value)

                        # Use dictionary key if number is absent.
                        if not any(
                            record.get(number_key) is not None
                            for number_key in (
                                "answer_number",
                                "question_number",
                                "question_no",
                                "answer_no",
                                "number"
                            )
                        ):
                            record["question_number"] = str(
                                answer_key
                            )

                        records.append(record)

                    else:

                        records.append({
                            "question_number": str(answer_key),
                            "text": str(answer_value or "")
                        })

                return records

            # List-based grouping output.
            if isinstance(value, list):
                return value

    raise ValueError(
        "Invalid grouped JSON format. "
        "Expected answers as a dictionary or list."
    )


# ============================================================
# 4. ANSWER FIELD HELPERS
# ============================================================

def get_answer_number(record):
    """Extract answer/question number."""

    keys = [
        "answer_number",
        "question_number",
        "question_no",
        "answer_no",
        "number"
    ]

    for key in keys:

        if key in record and record[key] is not None:
            return str(record[key]).strip()

    return None


def get_answer_text(record):
    """Extract answer text from a record."""

    keys = [
        "text",
        "answer",
        "answer_text",
        "content",
        "grouped_text"
    ]

    for key in keys:

        value = record.get(key)

        if isinstance(value, str):
            return value

        if isinstance(value, list):

            parts = []

            for item in value:

                if isinstance(item, str):
                    parts.append(item)

                elif isinstance(item, dict):

                    for text_key in (
                        "text",
                        "content",
                        "line"
                    ):

                        if isinstance(item.get(text_key), str):
                            parts.append(item[text_key])
                            break

            return "\n".join(parts)

    return ""


# ============================================================
# 5. EXTRACT SOURCE OCR TEXT
# ============================================================

def extract_source_text(source_data):
    """Extract OCR text from page-wise OCR JSON."""

    if isinstance(source_data, list):

        records = source_data

    elif isinstance(source_data, dict):

        records = None

        for key in (
            "pages",
            "results",
            "ocr_results",
            "ocr_output"
        ):

            if isinstance(source_data.get(key), list):
                records = source_data[key]
                break

        if records is None:
            records = [source_data]

    else:
        return ""

    source_text = []

    for record in records:

        if isinstance(record, dict):

            text = record.get("text")

            if isinstance(text, str):
                source_text.append(text)

            elif isinstance(text, list):
                source_text.extend(
                    str(item) for item in text
                )

    return "\n".join(source_text)


# ============================================================
# 6. EXTRACT ALL GROUPED TEXT
# ============================================================

def extract_grouped_text(data, answer_records):
    """
    Collect answer text and other classified/unclassified text.

    Includes:
    - Answers
    - Unassigned passages
    - Objective blocks
    - Metadata
    - Section boundaries

    This helps check whether source OCR characters are
    represented somewhere in the grouping output.
    """

    grouped_text = []

    # Answer records.
    for record in answer_records:

        if isinstance(record, dict):
            grouped_text.append(
                get_answer_text(record)
            )

    if not isinstance(data, dict):
        return "\n".join(grouped_text)

    extra_keys = [
        "unassigned_passages",
        "unassigned",
        "metadata",
        "metadata_lines",
        "section_boundaries",
        "objective_blocks",
        "other_text"
    ]

    for key in extra_keys:

        value = data.get(key)

        if isinstance(value, str):

            grouped_text.append(value)

        elif isinstance(value, list):

            for item in value:

                if isinstance(item, str):

                    grouped_text.append(item)

                elif isinstance(item, dict):

                    text = get_answer_text(item)

                    if not text:

                        text = item.get(
                            "text",
                            item.get(
                                "content",
                                item.get("passage", "")
                            )
                        )

                    if isinstance(text, str):
                        grouped_text.append(text)

    return "\n".join(grouped_text)


# ============================================================
# 7. VALIDATE GROUPED ANSWERS
# ============================================================

def validate_grouped_answers(
    grouped_data,
    source_data=None
):
    """Validate grouped answer records and source coverage."""

    answer_records = get_answer_records(grouped_data)

    errors = []
    warnings = []

    answer_numbers = Counter()

    empty_answers = []
    missing_numbers = []

    total_answers = 0
    non_empty_answers = 0

    # --------------------------------------------------------
    # 7.1 Validate answer records
    # --------------------------------------------------------

    for index, record in enumerate(
        answer_records,
        start=1
    ):

        if not isinstance(record, dict):

            errors.append(
                f"Record #{index} is not a JSON object."
            )

            continue

        total_answers += 1

        answer_number = get_answer_number(record)
        answer_text = get_answer_text(record)

        if not answer_number:

            missing_numbers.append(index)

            warnings.append(
                f"Record #{index} has no answer number."
            )

        else:

            answer_numbers[answer_number] += 1

        if normalize_text(answer_text):

            non_empty_answers += 1

        else:

            empty_answers.append(
                answer_number or f"Record #{index}"
            )

            warnings.append(
                f"Answer {answer_number or index} has empty text."
            )

    # --------------------------------------------------------
    # 7.2 Detect duplicate answer numbers
    # --------------------------------------------------------

    duplicate_numbers = [
        number
        for number, count in answer_numbers.items()
        if count > 1
    ]

    if duplicate_numbers:

        errors.append(
            "Duplicate answer numbers found: "
            + ", ".join(duplicate_numbers)
        )

    # --------------------------------------------------------
    # 7.3 Source text coverage
    # --------------------------------------------------------

    coverage_report = {
        "checked": False,
        "coverage_percent": None,
        "source_characters": 0,
        "grouped_characters": 0,
        "missing_source_text_preview": None,
        "note": "Source OCR JSON was not provided."
    }

    if source_data is not None:

        source_text = normalize_text(
            extract_source_text(source_data)
        )

        grouped_text = normalize_text(
            extract_grouped_text(
                grouped_data,
                answer_records
            )
        )

        source_counter = Counter(source_text)
        grouped_counter = Counter(grouped_text)

        if len(source_text) > 0:

            matched_characters = sum(
                min(
                    source_counter[character],
                    grouped_counter[character]
                )
                for character in source_counter
            )

            coverage_percent = (
                matched_characters / len(source_text)
            ) * 100

        else:

            coverage_percent = 100.0

        missing_characters = (
            source_counter - grouped_counter
        )

        missing_preview = "".join(
            missing_characters.elements()
        )[:300]

        coverage_report = {
            "checked": True,
            "coverage_percent": round(
                coverage_percent,
                2
            ),
            "source_characters": len(source_text),
            "grouped_characters": len(grouped_text),
            "missing_source_text_preview": (
                missing_preview or None
            ),
            "note": (
                "Character-frequency coverage estimate. "
                "It does not verify exact line ordering, "
                "line ownership, or OCR correctness."
            )
        }

        if coverage_percent < 100:

            warnings.append(
                "Source text coverage is below 100%. "
                "Check unassigned passages, metadata, "
                "objective blocks, and grouped answers."
            )

    # --------------------------------------------------------
    # 7.4 Generate validation report
    # --------------------------------------------------------

    report = {

        "valid": len(errors) == 0,

        "summary": {
            "total_answers": total_answers,
            "non_empty_answers": non_empty_answers,
            "empty_answers": len(empty_answers),
            "missing_answer_numbers": len(missing_numbers),
            "duplicate_answer_numbers": duplicate_numbers
        },

        "empty_answer_list": empty_answers,

        "missing_number_records": missing_numbers,

        "errors": errors,

        "warnings": warnings,

        "coverage": coverage_report
    }

    return report


# ============================================================
# 8. MAIN
# ============================================================

def main():

    print("=" * 55)
    print("EVALAI ANSWER VALIDATION")
    print("=" * 55)

    print("\nGrouped input:", INPUT_FILE)
    print("Source OCR input:", SOURCE_FILE)
    print("Validation output:", OUTPUT_FILE)

    # Check grouped answers.
    if not INPUT_FILE.exists():

        raise FileNotFoundError(
            f"{INPUT_FILE} not found. "
            "Run question_answer_grouping.py first."
        )

    print("\nLoading grouped answers...")

    grouped_data = load_json(INPUT_FILE)

    # Load original OCR output if available.
    source_data = None

    if SOURCE_FILE.exists():

        print("Loading original OCR output...")

        source_data = load_json(SOURCE_FILE)

    else:

        print(
            "WARNING: Source OCR file not found. "
            "Coverage validation will be skipped."
        )

    # Validate.
    print("\nValidating grouped answers...")

    report = validate_grouped_answers(
        grouped_data,
        source_data
    )

    # Save validation report.
    save_json(
        report,
        OUTPUT_FILE
    )

    # --------------------------------------------------------
    # Display summary
    # --------------------------------------------------------

    print("\n========== VALIDATION SUMMARY ==========")

    print(
        "Total answers:",
        report["summary"]["total_answers"]
    )

    print(
        "Non-empty answers:",
        report["summary"]["non_empty_answers"]
    )

    print(
        "Empty answers:",
        report["summary"]["empty_answers"]
    )

    print(
        "Missing answer numbers:",
        report["summary"]["missing_answer_numbers"]
    )

    print(
        "Duplicate answer numbers:",
        report["summary"]["duplicate_answer_numbers"]
    )

    if report["coverage"]["checked"]:

        print(
            "Estimated text coverage:",
            str(
                report["coverage"]["coverage_percent"]
            ) + "%"
        )

    print(
        "\nValidation status:",
        "VALID" if report["valid"] else "INVALID"
    )

    if report["errors"]:

        print("\nERRORS:")

        for error in report["errors"]:
            print("-", error)

    if report["warnings"]:

        print("\nWARNINGS:")

        for warning in report["warnings"]:
            print("-", warning)

    print(
        "\nValidation report saved to:",
        OUTPUT_FILE
    )


if __name__ == "__main__":
    main()
