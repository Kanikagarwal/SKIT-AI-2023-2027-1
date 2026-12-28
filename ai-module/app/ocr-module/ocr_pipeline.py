
"""
Generic EvalAI OCR pipeline.

Workflow:
1. Run full-page OCR on every preprocessed page.
2. Identify pages where full-page OCR returned no text.
3. Run DBNet fallback only on those empty pages.
4. Run OCR on DBNet crops.
5. Build final page-wise OCR output without duplicating full-page text.

Compatible with Colab, Kaggle and local environments.
"""

from pathlib import Path
import argparse
import json
import re
import time

import paddle
from paddleocr import PaddleOCRVL

from dbnet_all import run_dbnet_fallback


# ============================================================
# PATH CONFIGURATION
# ============================================================

MODULE_DIR = Path(__file__).resolve().parent
DEFAULT_OUTPUT_ROOT = MODULE_DIR / "data" / "outputs"


# ============================================================
# JSON HELPERS
# ============================================================

def make_json_serializable(value):

    if value is None or isinstance(value, (str, int, float, bool)):
        return value

    if isinstance(value, Path):
        return str(value)

    if isinstance(value, dict):
        return {
            str(key): make_json_serializable(item)
            for key, item in value.items()
        }

    if isinstance(value, (list, tuple)):
        return [make_json_serializable(item) for item in value]

    if hasattr(value, "tolist"):
        try:
            return make_json_serializable(value.tolist())
        except Exception:
            pass

    if hasattr(value, "item"):
        try:
            return make_json_serializable(value.item())
        except Exception:
            pass

    return str(value)


def get_value(obj, key, default=None):

    if isinstance(obj, dict):
        return obj.get(key, default)

    return getattr(obj, key, default)


def extract_text_from_item(item):

    if item is None:
        return ""

    if isinstance(item, str):
        return item.strip()

    if isinstance(item, dict):

        for key in ("text", "content", "rec_text"):
            value = item.get(key)

            if isinstance(value, str) and value.strip():
                return value.strip()

        return ""

    for key in ("text", "content", "rec_text"):

        value = getattr(item, key, None)

        if isinstance(value, str) and value.strip():
            return value.strip()

    return ""


def extract_ocr_text(result):
    """Extract OCR text while preserving result and line order."""

    if result is None:
        return ""

    extracted_parts = []

    result_items = (
        result if isinstance(result, (list, tuple))
        else [result]
    )

    for result_item in result_items:

        item_parts = []

        parsing_results = get_value(
            result_item,
            "parsing_res_list",
            []
        )

        if parsing_results:

            for item in parsing_results:

                text = extract_text_from_item(item)

                if text:
                    item_parts.append(text)

        if not item_parts:

            markdown_texts = get_value(
                result_item,
                "markdown_texts",
                []
            )

            if isinstance(markdown_texts, str):
                markdown_texts = [markdown_texts]

            if isinstance(markdown_texts, (list, tuple)):

                for item in markdown_texts:

                    text = extract_text_from_item(item)

                    if text:
                        item_parts.append(text)

        if not item_parts:

            direct_text = get_value(
                result_item,
                "text",
                ""
            )

            if isinstance(direct_text, str) and direct_text.strip():
                item_parts.append(direct_text.strip())

        extracted_parts.extend(item_parts)

    return "\n".join(extracted_parts).strip()


def save_json(data, output_path):

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with open(output_path, "w", encoding="utf-8") as file:

        json.dump(
            make_json_serializable(data),
            file,
            ensure_ascii=False,
            indent=2
        )

    print(f"Saved: {output_path}")


# ============================================================
# PAGE HELPERS
# ============================================================

def get_page_number(path):

    match = re.search(
        r"page[_-]?(\d+)",
        Path(path).stem,
        re.IGNORECASE
    )

    if match:
        return int(match.group(1))

    numbers = re.findall(r"\d+", Path(path).stem)

    if numbers:
        return int(numbers[-1])

    return 0


def get_page_images(input_dir):
    """Find and sort preprocessed page images."""

    input_dir = Path(input_dir)

    if not input_dir.exists():
        raise FileNotFoundError(
            f"Preprocessed image directory not found: {input_dir}"
        )

    extensions = {".png", ".jpg", ".jpeg", ".tif", ".tiff"}

    images = [
        path
        for path in input_dir.iterdir()
        if path.is_file()
        and path.suffix.lower() in extensions
        and "preprocessed" in path.stem.lower()
    ]

    images.sort(
        key=lambda path: (
            get_page_number(path),
            path.name
        )
    )

    if not images:
        raise FileNotFoundError(
            f"No preprocessed page images found in: {input_dir}"
        )

    page_numbers = [get_page_number(path) for path in images]

    if any(number <= 0 for number in page_numbers):
        raise ValueError(
            "One or more preprocessed image filenames "
            "do not contain a valid page number."
        )

    if len(page_numbers) != len(set(page_numbers)):
        raise ValueError(
            "Duplicate page numbers found in preprocessed images."
        )

    return images


# ============================================================
# OCR ENGINE
# ============================================================

def initialize_ocr_engine(device="gpu"):

    if device.startswith("gpu"):

        if not paddle.is_compiled_with_cuda():

            raise RuntimeError(
                "GPU was requested, but Paddle is not compiled with CUDA. "
                "Use device='cpu' or install a compatible Paddle GPU build."
            )

    paddle.set_device(device)

    print(f"Paddle device: {paddle.get_device()}")

    engine = PaddleOCRVL()

    print("PaddleOCR-VL initialized successfully.")

    return engine


def run_vl_on_image(ocr_engine, image_path):

    return ocr_engine.predict(
        input=str(image_path)
    )


# ============================================================
# FULL-PAGE OCR
# ============================================================

def run_full_page_ocr(
    input_dir,
    output_dir,
    ocr_engine
):

    input_dir = Path(input_dir)
    output_dir = Path(output_dir)

    output_dir.mkdir(parents=True, exist_ok=True)

    page_images = get_page_images(input_dir)

    page_results = []
    empty_pages = []

    print("\nStarting full-page OCR...")
    print(f"Pages found: {len(page_images)}")

    for index, image_path in enumerate(page_images, start=1):

        page_number = get_page_number(image_path)

        print(
            f"\nProcessing page {page_number} "
            f"({index}/{len(page_images)})"
        )

        start_time = time.time()

        try:

            raw_result = run_vl_on_image(
                ocr_engine,
                image_path
            )

            recognized_text = extract_ocr_text(raw_result)

            status = (
                "success"
                if recognized_text.strip()
                else "empty"
            )

            page_record = {
                "page_number": page_number,
                "page_name": image_path.name,
                "source": "full_page",
                "status": status,
                "text": recognized_text,
                "processing_time_seconds": round(
                    time.time() - start_time,
                    2
                )
            }

            if status == "empty":
                empty_pages.append(page_number)

            page_results.append(page_record)

            print(f"Status: {status}")
            print(f"Characters: {len(recognized_text)}")

        except Exception as error:

            raise RuntimeError(
                f"Full-page OCR failed on page {page_number}: {error}"
            ) from error

    save_json(
        page_results,
        output_dir / "full_page_ocr.json"
    )

    with open(
        output_dir / "full_page_ocr.jsonl",
        "w",
        encoding="utf-8"
    ) as file:

        for record in page_results:

            file.write(
                json.dumps(
                    make_json_serializable(record),
                    ensure_ascii=False
                ) + "\n"
            )

    save_json(
        empty_pages,
        output_dir / "empty_pages.json"
    )

    print("\nFull-page OCR completed.")
    print(f"Total pages: {len(page_results)}")
    print(f"Empty pages: {empty_pages}")

    return page_results, empty_pages


# ============================================================
# DBNET FALLBACK HELPERS
# ============================================================

def find_dbnet_crop_directory(output_dir, page_number):

    output_dir = Path(output_dir)

    expected_names = [
        f"page_{page_number:02d}_dbnet_lines",
        f"page_{page_number}_dbnet_lines",
        f"page_{page_number:02d}",
        f"page_{page_number}"
    ]

    for name in expected_names:

        candidate = output_dir / name

        if candidate.is_dir():

            image_files = list(candidate.glob("*.png"))

            if image_files:
                return candidate

    for candidate in output_dir.rglob("*"):

        if not candidate.is_dir():
            continue

        if (
            candidate.name in expected_names
            or f"page_{page_number:02d}" in candidate.name
            or f"page_{page_number}" in candidate.name
        ):

            image_files = list(candidate.glob("*.png"))

            if image_files:
                return candidate

    return None


def run_dbnet_crop_ocr(
    empty_pages,
    input_dir,
    output_dir,
    ocr_engine,
    device="gpu",
    batch_size=2,
    crop_padding=3,
    save_visualizations=False,
    resume=True
):

    if not empty_pages:

        print("\nNo empty pages. DBNet fallback is not required.")

        return {}

    input_dir = Path(input_dir)
    output_dir = Path(output_dir)

    print("\nStarting DBNet fallback...")
    print(f"Pages requiring fallback: {empty_pages}")

    empty_pages_json = output_dir / "empty_pages.json"

    save_json(
        empty_pages,
        empty_pages_json
    )

    run_dbnet_fallback(
        input_dir=str(input_dir),
        output_dir=str(output_dir),
        empty_pages_json=str(empty_pages_json),
        device=device,
        batch_size=batch_size,
        crop_padding=crop_padding,
        save_visualizations=save_visualizations,
        resume=resume
    )

    fallback_results = {}

    for page_number in empty_pages:

        crop_dir = find_dbnet_crop_directory(
            output_dir,
            page_number
        )

        if crop_dir is None:

            print(
                f"WARNING: No DBNet crop directory found "
                f"for page {page_number}"
            )

            fallback_results[page_number] = {
                "page_number": page_number,
                "source": "dbnet_crop",
                "status": "no_crops_found",
                "text": ""
            }

            continue

        crop_images = sorted(
            crop_dir.glob("*.png"),
            key=lambda path: (
                get_page_number(path),
                path.name
            )
        )

        crop_texts = []

        print(
            f"\nOCR on DBNet crops for page {page_number}: "
            f"{len(crop_images)} crops"
        )

        for crop_index, crop_path in enumerate(
            crop_images,
            start=1
        ):

            print(
                f"  Crop {crop_index}/{len(crop_images)}: "
                f"{crop_path.name}"
            )

            try:

                raw_result = run_vl_on_image(
                    ocr_engine,
                    crop_path
                )

                crop_text = extract_ocr_text(raw_result)

                if crop_text.strip():
                    crop_texts.append(crop_text)

            except Exception as error:

                raise RuntimeError(
                    f"DBNet crop OCR failed for {crop_path}: {error}"
                ) from error

        combined_text = "\n".join(crop_texts).strip()

        fallback_results[page_number] = {
            "page_number": page_number,
            "source": "dbnet_crop",
            "status": (
                "success"
                if combined_text
                else "empty"
            ),
            "text": combined_text,
            "crop_count": len(crop_images)
        }

        print(f"Fallback characters: {len(combined_text)}")

    save_json(
        fallback_results,
        output_dir / "dbnet_fallback_ocr.json"
    )

    print("\nDBNet fallback OCR completed.")

    return fallback_results


# ============================================================
# FINAL PAGE-WISE OCR OUTPUT
# ============================================================

def build_final_output(
    full_page_results,
    fallback_results,
    output_dir
):

    final_results = []

    fallback_results = {
        int(key): value
        for key, value in fallback_results.items()
    }

    for page in full_page_results:

        page_number = int(page["page_number"])

        full_text = page.get("text", "")

        if full_text and full_text.strip():

            final_record = {
                "page_number": page_number,
                "page_name": page["page_name"],
                "source": "full_page",
                "status": "success",
                "text": full_text
            }

        else:

            fallback = fallback_results.get(page_number)

            if fallback and fallback.get("text", "").strip():

                final_record = {
                    "page_number": page_number,
                    "page_name": page["page_name"],
                    "source": "dbnet_crop",
                    "status": "success",
                    "text": fallback["text"]
                }

            else:

                final_record = {
                    "page_number": page_number,
                    "page_name": page["page_name"],
                    "source": "none",
                    "status": "empty",
                    "text": ""
                }

        final_results.append(final_record)

    final_results.sort(
        key=lambda item: item["page_number"]
    )

    save_json(
        final_results,
        Path(output_dir) / "final_ocr_output.json"
    )

    return final_results


# ============================================================
# MAIN PIPELINE
# ============================================================

def run_ocr_pipeline(
    input_dir,
    output_dir=None,
    device="gpu",
    batch_size=2,
    crop_padding=3,
    save_visualizations=False,
    resume=True,
    ocr_engine=None
):
    """Run OCR for any student's preprocessed answer sheet."""

    input_dir = Path(input_dir).expanduser().resolve()

    if not input_dir.exists():
        raise FileNotFoundError(
            f"Input directory does not exist: {input_dir}"
        )

    if not input_dir.is_dir():
        raise ValueError(
            f"Input path is not a directory: {input_dir}"
        )

    # Default: preprocessed folder is inside the student's output folder.
    if output_dir is None:
        output_dir = input_dir.parent
    else:
        output_dir = Path(output_dir).expanduser().resolve()

    output_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    start_time = time.time()

    print("=" * 60)
    print("EVALAI OCR PIPELINE")
    print("=" * 60)

    print(f"Input directory: {input_dir}")
    print(f"Output directory: {output_dir}")
    print(f"Device: {device}")

    # Initialize OCR engine only once.
    if ocr_engine is None:
        ocr_engine = initialize_ocr_engine(device)

    # Step 1: Full-page OCR.
    full_page_results, empty_pages = run_full_page_ocr(
        input_dir=input_dir,
        output_dir=output_dir,
        ocr_engine=ocr_engine
    )

    # Step 2: DBNet fallback for empty pages only.
    fallback_results = run_dbnet_crop_ocr(
        empty_pages=empty_pages,
        input_dir=input_dir,
        output_dir=output_dir,
        ocr_engine=ocr_engine,
        device=device,
        batch_size=batch_size,
        crop_padding=crop_padding,
        save_visualizations=save_visualizations,
        resume=resume
    )

    # Step 3: Build final page-wise OCR output.
    final_results = build_final_output(
        full_page_results=full_page_results,
        fallback_results=fallback_results,
        output_dir=output_dir
    )

    processing_time = round(
        time.time() - start_time,
        2
    )

    successful_pages = sum(
        1
        for page in final_results
        if page["status"] == "success"
    )

    empty_final_pages = [
        page["page_number"]
        for page in final_results
        if page["status"] == "empty"
    ]

    summary = {
        "total_pages": len(final_results),
        "successful_pages": successful_pages,
        "empty_pages": empty_final_pages,
        "dbnet_fallback_pages": [
            int(page_number)
            for page_number in fallback_results.keys()
        ],
        "processing_time_seconds": processing_time,
        "input_directory": str(input_dir),
        "output_directory": str(output_dir),
        "final_output_file": str(
            output_dir / "final_ocr_output.json"
        )
    }

    save_json(
        summary,
        output_dir / "pipeline_summary.json"
    )

    print("\n" + "=" * 60)
    print("OCR PIPELINE COMPLETED")
    print("=" * 60)

    print(f"Total pages: {summary['total_pages']}")
    print(f"Successful pages: {summary['successful_pages']}")
    print(f"Empty pages: {summary['empty_pages']}")
    print(
        "DBNet fallback pages: "
        f"{summary['dbnet_fallback_pages']}"
    )
    print(
        "Processing time: "
        f"{summary['processing_time_seconds']} seconds"
    )
    print(
        "Final output: "
        f"{summary['final_output_file']}"
    )

    return summary, final_results


# ============================================================
# COMMAND-LINE INTERFACE
# ============================================================

def main():

    parser = argparse.ArgumentParser(
        description="Run EvalAI OCR on a student's preprocessed PDF pages."
    )

    parser.add_argument(
        "--input-dir",
        required=True,
        help="Directory containing preprocessed page images."
    )

    parser.add_argument(
        "--output-dir",
        default=None,
        help="Student-specific output directory. Defaults to parent of input-dir."
    )

    parser.add_argument(
        "--device",
        default="gpu",
        choices=["gpu", "cpu"],
        help="OCR device (default: gpu)."
    )

    parser.add_argument(
        "--batch-size",
        type=int,
        default=2
    )

    parser.add_argument(
        "--crop-padding",
        type=int,
        default=3
    )

    parser.add_argument(
        "--save-visualizations",
        action="store_true"
    )

    parser.add_argument(
        "--no-resume",
        action="store_true"
    )

    args = parser.parse_args()

    if args.batch_size <= 0:
        parser.error("--batch-size must be greater than zero.")

    if args.crop_padding < 0:
        parser.error("--crop-padding cannot be negative.")

    run_ocr_pipeline(
        input_dir=args.input_dir,
        output_dir=args.output_dir,
        device=args.device,
        batch_size=args.batch_size,
        crop_padding=args.crop_padding,
        save_visualizations=args.save_visualizations,
        resume=not args.no_resume
    )


if __name__ == "__main__":
    main()
