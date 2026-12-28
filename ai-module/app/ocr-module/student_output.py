
from pathlib import Path
import json
import argparse
import re


# ============================================================
# JSON HELPERS
# ============================================================

def load_json(file_path):
    file_path = Path(file_path)

    if not file_path.exists():
        raise FileNotFoundError(f"File not found: {file_path}")

    with file_path.open("r", encoding="utf-8") as file:
        return json.load(file)


def save_json(data, output_path):
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with output_path.open("w", encoding="utf-8") as file:
        json.dump(
            data,
            file,
            ensure_ascii=False,
            indent=4
        )

    print(f"Saved: {output_path}")


# ============================================================
# QUESTION NUMBER NORMALIZATION
# ============================================================

def normalize_question_number(number):
    """
    Normalize question identifiers.

    Examples:
        01  -> 1
        1   -> 1
        002 -> 2
    """

    value = str(number).strip()

    if not value.isdigit():
        raise ValueError(
            f"Invalid question number: {number}"
        )

    return str(int(value))


# ============================================================
# ANSWER HEADING DETECTION
# ============================================================

ANSWER_HEADING_RE = re.compile(
    r"^\s*[\$#*\s]*"
    r"A\s*n\s*s\s*w\s*e\s*r\s*s?\s*"
    r"n\s*o\s*\.?\s*[-:–—]?\s*(?:[-:–—]\s*)?"
    r"\d{1,3}\s*[\$#*\s]*$",
    re.IGNORECASE
)


def remove_answer_heading(answer_text):
    """
    Remove the first line only when it is an answer heading.

    All remaining OCR text is preserved.
    """

    lines = answer_text.splitlines()

    if lines and ANSWER_HEADING_RE.fullmatch(lines[0]):
        return "\n".join(lines[1:])

    return answer_text


# ============================================================
# ANSWER RECORD EXTRACTION
# ============================================================

def get_record_text(record):
    """
    Extract OCR text from a grouped answer record.

    Supports:
        {"text": "..."}
        {"lines": ["...", "..."]}
    """

    if isinstance(record, str):
        return record

    if not isinstance(record, dict):
        raise ValueError(
            "Invalid answer record. Expected a dictionary or string."
        )

    text = record.get("text")

    if isinstance(text, str):
        return text

    lines = record.get("lines", [])

    if isinstance(lines, list):
        extracted_lines = []

        for line in lines:

            if isinstance(line, str):
                extracted_lines.append(line)

            elif isinstance(line, dict):
                line_text = line.get("text", "")

                if isinstance(line_text, str):
                    extracted_lines.append(line_text)

        return "\n".join(extracted_lines)

    return ""


def extract_detected_answers(grouped_data):
    """
    Extract dynamically detected answers.

    Supports dictionary format:
        "answers": {
            "07": {"question_number": "07", "text": "..."},
            "08": {"question_number": "08", "text": "..."}
        }

    Also supports list format:
        "answers": [
            {"answer_number": "07", "text": "..."}
        ]
    """

    if not isinstance(grouped_data, dict):
        raise ValueError(
            "Grouped OCR data must be a JSON object."
        )

    if "answers" not in grouped_data:
        raise ValueError(
            "Missing 'answers' field in grouped OCR data."
        )

    answers = grouped_data["answers"]

    if isinstance(answers, dict):
        answer_records = answers.items()

    elif isinstance(answers, list):
        answer_records = []

        for record in answers:

            if not isinstance(record, dict):
                raise ValueError(
                    "Invalid answer record in grouped answers list."
                )

            number = (
                record.get("question_number")
                or record.get("answer_number")
                or record.get("number")
            )

            if number is None:
                raise ValueError(
                    "Answer record is missing its question number."
                )

            answer_records.append((number, record))

    else:
        raise ValueError(
            "'answers' must be a dictionary or list."
        )

    detected_answers = {}

    for number, record in answer_records:

        if number is None:
            continue

        question_number = normalize_question_number(number)

        # Check consistency when a record also contains its number.
        if isinstance(record, dict):

            inner_number = (
                record.get("question_number")
                or record.get("answer_number")
                or record.get("number")
            )

            if inner_number is not None:
                normalized_inner = normalize_question_number(
                    inner_number
                )

                if normalized_inner != question_number:
                    raise ValueError(
                        f"Answer number mismatch: key={question_number}, "
                        f"record={normalized_inner}"
                    )

        if question_number in detected_answers:
            raise ValueError(
                f"Duplicate detected answer number: {question_number}. "
                "Resolve duplicate records before generating backend JSON."
            )

        answer_text = get_record_text(record)

        # Remove only a standalone answer heading.
        answer_text = remove_answer_heading(answer_text)

        detected_answers[question_number] = answer_text

    return detected_answers


# ============================================================
# BUILD STUDENT OUTPUT
# ============================================================

def build_student_output(
    grouped_data,
    exam_id,
    student_role_no,
    student_name,
    expected_question_numbers
):
    """
    Convert grouped OCR answers into backend JSON.

    Expected question numbers must come from exam configuration.
    """

    metadata = {
        "exam_id": exam_id,
        "student_role_no": student_role_no,
        "student_name": student_name
    }

    for key, value in metadata.items():

        if not isinstance(value, str) or not value.strip():
            raise ValueError(
                f"{key} must be a non-empty string."
            )

    if not isinstance(expected_question_numbers, (list, tuple)):
        raise ValueError(
            "expected_question_numbers must be a list or tuple."
        )

    # Normalize expected question numbers.
    normalized_questions = []

    for number in expected_question_numbers:

        normalized = normalize_question_number(number)

        if normalized in normalized_questions:
            raise ValueError(
                f"Duplicate expected question number: {normalized}"
            )

        normalized_questions.append(normalized)

    # Extract OCR answers.
    detected_answers = extract_detected_answers(grouped_data)

    # Build output for every expected question.
    answers_output = {}

    for question_number in normalized_questions:

        answer_text = detected_answers.get(
            question_number,
            ""
        )

        attempted = bool(answer_text.strip())

        answers_output[question_number] = {
            "attempted": attempted,
            "answer": answer_text if attempted else None
        }

    # Preserve detected answers absent from exam configuration.
    unexpected_answers = {
        number: text
        for number, text in detected_answers.items()
        if number not in normalized_questions
    }

    student_output = {
        "exam_id": exam_id.strip(),
        "student_role_no": student_role_no.strip(),
        "student_name": student_name.strip(),
        "answers": answers_output
    }

    return student_output, unexpected_answers


# ============================================================
# MAIN PROCESSING FUNCTION
# ============================================================

def generate_student_json(
    grouped_answers_path,
    output_path,
    exam_id,
    student_role_no,
    student_name,
    expected_question_numbers
):
    """Generate final backend JSON for one student."""

    grouped_answers_path = Path(grouped_answers_path)
    output_path = Path(output_path)

    grouped_data = load_json(grouped_answers_path)

    student_output, unexpected_answers = build_student_output(
        grouped_data=grouped_data,
        exam_id=exam_id,
        student_role_no=student_role_no,
        student_name=student_name,
        expected_question_numbers=expected_question_numbers
    )

    # Save final backend JSON.
    save_json(student_output, output_path)

    # Preserve unassigned and unexpected OCR content separately.
    unassigned_passages = grouped_data.get(
        "unassigned_passages", []
    )

    review_required = bool(
        unexpected_answers or unassigned_passages
    )

    review_report = {
        "student_role_no": student_role_no,
        "unexpected_answers": unexpected_answers,
        "unassigned_passages": unassigned_passages,
        "review_required": review_required,
        "summary": {
            "unexpected_answers": len(unexpected_answers),
            "unassigned_passages": (
                len(unassigned_passages)
                if isinstance(unassigned_passages, list)
                else None
            )
        }
    }

    review_path = (
        output_path.parent / "student_output_review.json"
    )

    save_json(review_report, review_path)

    # Summary.
    total = len(student_output["answers"])

    attempted = sum(
        1
        for answer in student_output["answers"].values()
        if answer["attempted"]
    )

    unattempted = total - attempted

    print("\n========== STUDENT OUTPUT SUMMARY ==========")
    print("Exam ID:", exam_id)
    print("Student Role No:", student_role_no)
    print("Student Name:", student_name)
    print("Total expected questions:", total)
    print("Attempted:", attempted)
    print("Unattempted:", unattempted)
    print("Unexpected answers:", len(unexpected_answers))
    print("Review required:", review_required)

    print("\nBackend JSON:", output_path)
    print("Review JSON:", review_path)

    return student_output


# ============================================================
# COMMAND LINE EXECUTION
# ============================================================

if __name__ == "__main__":

    parser = argparse.ArgumentParser(
        description="Generate final student OCR JSON."
    )

    parser.add_argument(
        "--input",
        type=Path,
        required=True,
        help="Path to grouped_answers.json"
    )

    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="Path for final student JSON"
    )

    parser.add_argument(
        "--exam-id",
        required=True
    )

    parser.add_argument(
        "--role-no",
        required=True
    )

    parser.add_argument(
        "--student-name",
        required=True
    )

    parser.add_argument(
        "--questions",
        nargs="+",
        required=True,
        help="Expected question numbers from exam configuration"
    )

    args = parser.parse_args()

    generate_student_json(
        grouped_answers_path=args.input,
        output_path=args.output,
        exam_id=args.exam_id,
        student_role_no=args.role_no,
        student_name=args.student_name,
        expected_question_numbers=args.questions
    )
