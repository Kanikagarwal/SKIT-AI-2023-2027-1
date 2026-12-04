"""EvalAI question_answer_grouping.py: regex grouping of OCR text by answer headings."""
import json
import re
from pathlib import Path

ANSWER_RE = re.compile(
    r"^\s*[\$#*\s]*A\s*n\s*s\s*w\s*e\s*r\s*s?\s*"
    r"n\s*o\s*\.?\s*[-:–—]?\s*(?:[-:–—]\s*)?"
    r"(?P<number>\d{1,3})\s*[\$#*\s]*$", re.IGNORECASE)
SECTION_RE = re.compile(r"^\s*(?:section|part)\s*[-:]?\s*[A-Z0-9IVX]+\s*[:.-]?\s*$", re.I)
METADATA_RE = re.compile(r"^\s*(?:roll\s*(?:no|number)|name|class|subject|date|time|exam(?:ination)?\s*(?:name|id)?|student\s*(?:name|id|role\s*no)|paper\s*(?:code|id))\s*[:.-]", re.I)

def clean_for_match(line):
    return re.sub(r"\s+", " ", line).strip()

def answer_number(line):
    m = ANSWER_RE.match(clean_for_match(line))
    return m.group("number").zfill(2) if m else None

def load_pages(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, dict):
        for key in ("pages", "results", "ocr_output"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
    if not isinstance(data, list):
        raise ValueError("Expected OCR JSON as a list of page records.")
    return data

def page_text(page):
    value = page.get("text", "")
    if value is None: return ""
    if isinstance(value, list): return "\n".join(str(x) for x in value)
    return str(value)

def group_answers(pages):
    answers, unassigned, metadata, boundaries = {}, [], [], []
    current_number, current_lines = None, []

    def flush():
        nonlocal current_number, current_lines
        if current_number is None: return
        key = current_number
        if key not in answers:
            answers[key] = {"question_number": key, "text": "", "lines": [], "pages": [], "attempted": False}
        answers[key]["lines"].extend(current_lines)
        answers[key]["text"] = "\n".join(x["text"] for x in answers[key]["lines"])
        answers[key]["pages"] = sorted({x["page_number"] for x in answers[key]["lines"]})
        answers[key]["attempted"] = any(x["text"].strip() for x in answers[key]["lines"])
        current_number, current_lines = None, []

    total_lines = 0
    for idx, page in enumerate(pages, 1):
        page_num = page.get("page_number", idx)
        page_name = page.get("page_name", f"page_{page_num}")
        for line_idx, raw in enumerate(page_text(page).splitlines(), 1):
            total_lines += 1
            rec = {"page_number": page_num, "page_name": page_name, "line_number": line_idx, "text": raw}
            num = answer_number(raw)
            if num:
                flush()
                current_number = num
                current_lines = [{**rec, "line_type": "answer_start"}]
                continue
            norm = clean_for_match(raw)
            if SECTION_RE.match(norm):
                flush(); boundaries.append({**rec, "line_type": "section_boundary"})
            elif METADATA_RE.match(norm):
                metadata.append({**rec, "line_type": "metadata"})
            elif current_number is not None:
                current_lines.append({**rec, "line_type": "continuation"})
            elif raw.strip():
                unassigned.append({**rec, "line_type": "unclassified"})
    flush()

    passages, active, active_page = [], [], None
    for item in unassigned:
        if active and item["page_number"] != active_page:
            passages.append({"pages": sorted({x["page_number"] for x in active}), "text": "\n".join(x["text"] for x in active), "lines": active})
            active = []
        active.append(item); active_page = item["page_number"]
    if active:
        passages.append({"pages": sorted({x["page_number"] for x in active}), "text": "\n".join(x["text"] for x in active), "lines": active})

    return {"answers": answers, "unassigned_passages": passages, "metadata_lines": metadata,
            "section_boundaries": boundaries,
            "summary": {"pages_processed": len(pages), "answers_found": len(answers),
                        "unassigned_nonblank_lines": len(unassigned), "metadata_lines": len(metadata),
                        "section_boundaries": len(boundaries), "ocr_lines_processed": total_lines,
                        "note": "OCR text is preserved verbatim; grouping only, no grading."}}

def main():
    input_path, output_path = Path("final_ocr_output.json"), Path("grouped_answers.json")
    if not input_path.exists():
        raise FileNotFoundError(f"Missing {input_path.resolve()}; place it beside this script or edit input_path.")
    result = group_answers(load_pages(input_path))
    output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Pages processed:", result["summary"]["pages_processed"])
    print("Answers found:", result["summary"]["answers_found"])
    print("Unassigned nonblank lines:", result["summary"]["unassigned_nonblank_lines"])
    print("Saved:", output_path.resolve())

if __name__ == "__main__":
    main()
