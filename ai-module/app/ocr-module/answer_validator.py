
"""
answer_validator.py

Validate grouped OCR answers and source-text coverage for EvalAI.

Input:
    grouped_answers.json

Output:
    validation_report.json
"""

import json
import re
from pathlib import Path
from collections import Counter


INPUT_FILE = Path("grouped_answers.json")
SOURCE_FILE = Path("final_ocr_output.json")
OUTPUT_FILE = Path("validation_report.json")


def load_json(file_path):
    """Load JSON data from a file."""
    with open(file_path, "r", encoding="utf-8") as file:
        return json.load(file)


def normalize_text(text):
    """Normalize whitespace for comparison without modifying original OCR text."""
    return re.sub(r"\s+", " ", str(text or "")).strip()


def get_answer_records(data):
    """Extract answer records from common grouping JSON formats."""

    if isinstance(data, list):
        return data

    if isinstance(data, dict):
        for key in (
            "answers",
            "grouped_answers",
            "answer_groups",
        ):
            if isinstance(data.get(key), list):
                return data[key]

    raise ValueError(
        "Invalid grouped JSON format. "
        "Expected a list of answer records."
    )


def get_answer_number(record):
    """Extract answer/question number."""

    keys = [
        "answer_number",
        "question_number",
        "question_no",
        "answer_no",
        "number",
    ]

    for key in keys:
        if key in record and record[key] is not None:
            return str(record[key]).strip()

    return None


def get_answer_text(record):
    """Extract answer text."""

    keys = [
        "text",
        "answer",
        "answer_text",
        "content",
        "grouped_text",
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
                    for text_key in ("text", "content", "line"):
                        if isinstance(item.get(text_key), str):
                            parts.append(item[text_key])
                            break

            return "\n".join(parts)

    return ""


def extract_source_text(source_data):
    """Extract OCR text from page-wise OCR JSON."""

    if isinstance(source_data, list):
        records = source_data

    elif isinstance(source_data, dict):
        records = source_data.get(
            "pages",
            source_data.get("ocr_results", [])
        )

        if not isinstance(records, list):
            records = [source_data]

    else:
        return ""

    source_text = []

    for record in records:
        if isinstance(record, dict):
            text = record.get("text")

            if isinstance(text, str):
                source_text.append(text)

    return "\n".join(source_text)


def extract_grouped_text(data, answer_records):
    """Collect grouped answers and unassigned text."""

    grouped_text = []

    for record in answer_records:
        grouped_text.append(get_answer_text(record))

    if isinstance(data, dict):
        extra_keys = [
            "unassigned_passages",
            "unassigned",
            "metadata",
            "section_boundaries",
            "other_text",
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
                                item.get("content", item.get("passage", ""))
                            )

                        if isinstance(text, str):
                            grouped_text.append(text)

    return "\n".join(grouped_text)


def validate_grouped_answers(grouped_data, source_data=None):
    """Validate grouped answer records."""

    answer_records = get_answer_records(grouped_data)

    errors = []
    warnings = []

    answer_numbers = Counter()

    empty_answers = []
    missing_numbers = []

    total_answers = 0
    non_empty_answers = 0

    # ---------------------------------------
    # 1. Validate answer records
    # ---------------------------------------

    for index, record in enumerate(answer_records, start=1):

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

    # ---------------------------------------
    # 2. Detect duplicate answer numbers
    # ---------------------------------------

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

    # ---------------------------------------
    # 3. Check source text coverage
    # ---------------------------------------

    coverage_report = {
        "checked": False,
        "coverage_percent": None,
        "source_characters": 0,
        "grouped_characters": 0,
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

        missing_characters = source_counter - grouped_counter

        missing_preview = "".join(
            missing_characters.elements()
        )[:300]

        coverage_report = {
            "checked": True,
            "coverage_percent": round(
                coverage_percent, 2
            ),
            "source_characters": len(source_text),
            "grouped_characters": len(grouped_text),
            "missing_source_text_preview": (
                missing_preview or None
            ),
            "note": (
                "Character-frequency coverage estimate. "
                "It does not verify exact line ordering."
            )
        }

        if coverage_percent < 100:

            warnings.append(
                "Source text coverage is below 100%. "
                "Check unassigned passages and grouped answers."
            )

    # ---------------------------------------
    # 4. Generate validation report
    # ---------------------------------------

    report = {
        "valid": len(errors) == 0,

        "summary": {
            "total_answers": total_answers,
            "non_empty_answers": non_empty_answers,
            "empty_answers": len(empty_answers),
            "missing_answer_numbers": len(missing_numbers),
            "duplicate_answer_numbers": duplicate_numbers,
        },

        "empty_answer_list": empty_answers,

        "missing_number_records": missing_numbers,

        "errors": errors,

        "warnings": warnings,

        "coverage": coverage_report,
    }

    return report


def main():

    print("Loading grouped answers...")

    if not INPUT_FILE.exists():
        raise FileNotFoundError(
            f"{INPUT_FILE} not found. "
            "Run question_answer_grouping.py first."
        )

    grouped_data = load_json(INPUT_FILE)

    source_data = None

    if SOURCE_FILE.exists():
        print("Loading original OCR output...")
        source_data = load_json(SOURCE_FILE)

    print("Validating grouped answers...")

    report = validate_grouped_answers(
        grouped_data,
        source_data
    )

    # Save validation report
    with open(
        OUTPUT_FILE,
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            report,
            file,
            ensure_ascii=False,
            indent=4
        )

    # ---------------------------------------
    # Display summary
    # ---------------------------------------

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
            str(report["coverage"]["coverage_percent"]) + "%"
        )

    print(
        "Validation status:",
        "VALID" if report["valid"] else "INVALID"
    )

    print(
        "\nValidation report saved to:",
        OUTPUT_FILE
    )

    if report["errors"]:

        print("\nERRORS:")

        for error in report["errors"]:
            print("-", error)

    if report["warnings"]:

        print("\nWARNINGS:")

        for warning in report["warnings"]:
            print("-", warning)


if __name__ == "__main__":
    main()
