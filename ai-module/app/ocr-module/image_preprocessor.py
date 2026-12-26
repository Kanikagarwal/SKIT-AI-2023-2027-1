
"""
PDF-to-image preprocessing pipeline for EvalAI.

Renders each PDF page at the configured DPI, then applies the existing
ImagePreprocessor pipeline (resize + optional deskew).

Compatible with:
- Google Colab
- Kaggle
- Local Windows/Linux environments
"""

from pathlib import Path
import json
import time

import cv2
import fitz  # PyMuPDF

from preprocessing import ImagePreprocessor


# ============================================================
# DEFAULT CONFIGURATION
# ============================================================

MODULE_DIR = Path(__file__).resolve().parent

PDF_PATH = MODULE_DIR / "data" / "Social_Science.pdf"
OUTPUT_DIR = MODULE_DIR / "data" / "Social_Science_processed"

RENDER_DPI = 300
TARGET_WIDTH = 1200
ENABLE_DESKEW = True
RESUME = True


# ============================================================
# VALIDATE INPUT PATH
# ============================================================

def validate_paths(pdf_path: Path, output_dir: Path) -> None:

    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")

    if not pdf_path.is_file():
        raise ValueError(f"PDF path is not a file: {pdf_path}")

    if pdf_path.suffix.lower() != ".pdf":
        raise ValueError(f"Expected a PDF file: {pdf_path}")

    output_dir.mkdir(parents=True, exist_ok=True)


# ============================================================
# RENDER ONE PDF PAGE
# ============================================================

def render_pdf_page(
    page,
    page_number: int,
    output_dir: Path,
    render_dpi: int = RENDER_DPI
) -> Path:

    zoom = render_dpi / 72.0
    matrix = fitz.Matrix(zoom, zoom)

    pixmap = page.get_pixmap(
        matrix=matrix,
        colorspace=fitz.csGRAY,
        alpha=False,
    )

    rendered_path = output_dir / f"page_{page_number:02d}_rendered.png"

    pixmap.save(str(rendered_path))

    return rendered_path


# ============================================================
# PREPROCESS ONE PAGE
# ============================================================

def preprocess_page(
    rendered_path: Path,
    preprocessor: ImagePreprocessor,
    page_number: int,
    output_dir: Path,
) -> Path:

    processed = preprocessor.process_single_image(str(rendered_path))

    if processed is None:
        raise RuntimeError(
            f"Preprocessing returned no image for page {page_number}."
        )

    processed_path = output_dir / f"page_{page_number:02d}_preprocessed.png"

    if not cv2.imwrite(str(processed_path), processed):
        raise IOError(f"Could not save image: {processed_path}")

    return processed_path


# ============================================================
# CHECK COMPLETED PAGE
# ============================================================

def page_is_complete(page_number: int, output_dir: Path) -> bool:

    rendered_path = output_dir / f"page_{page_number:02d}_rendered.png"
    processed_path = output_dir / f"page_{page_number:02d}_preprocessed.png"

    return (
        rendered_path.exists()
        and processed_path.exists()
        and rendered_path.stat().st_size > 0
        and processed_path.stat().st_size > 0
    )


# ============================================================
# PROCESS COMPLETE PDF
# ============================================================

def process_pdf(
    pdf_path: Path,
    output_dir: Path,
    render_dpi: int = RENDER_DPI,
    target_width: int = TARGET_WIDTH,
    enable_deskew: bool = ENABLE_DESKEW,
    resume: bool = RESUME,
) -> dict:

    pdf_path = Path(pdf_path)
    output_dir = Path(output_dir)

    validate_paths(pdf_path, output_dir)

    if render_dpi <= 0:
        raise ValueError("render_dpi must be greater than zero.")

    if target_width <= 0:
        raise ValueError("target_width must be greater than zero.")

    preprocessor = ImagePreprocessor(
        target_width=target_width,
        enable_deskew=enable_deskew,
    )

    pdf = fitz.open(str(pdf_path))

    total_pages = len(pdf)
    processed_pages = 0
    skipped_pages = 0
    failed_pages = []
    page_records = []

    total_start = time.time()

    print("\n========== PDF PREPROCESSING ==========")
    print(f"PDF: {pdf_path}")
    print(f"Number of pages: {total_pages}")
    print(f"Output folder: {output_dir}")
    print(f"Render DPI: {render_dpi}")
    print(f"Target width: {target_width}")
    print(f"Deskew enabled: {enable_deskew}")
    print("=======================================\n")

    try:

        for page_number, page in enumerate(pdf, start=1):

            page_start = time.time()

            print(f"Processing page {page_number}/{total_pages}")

            if resume and page_is_complete(page_number, output_dir):

                print(f"Already completed: page {page_number}\n")

                skipped_pages += 1

                page_records.append({
                    "page_number": page_number,
                    "status": "skipped_existing",
                    "rendered_file": f"page_{page_number:02d}_rendered.png",
                    "preprocessed_file": f"page_{page_number:02d}_preprocessed.png",
                })

                continue

            try:

                rendered_path = render_pdf_page(
                    page,
                    page_number,
                    output_dir,
                    render_dpi=render_dpi
                )

                processed_path = preprocess_page(
                    rendered_path,
                    preprocessor,
                    page_number,
                    output_dir,
                )

                processed_image = cv2.imread(
                    str(processed_path),
                    cv2.IMREAD_GRAYSCALE,
                )

                if processed_image is None:
                    raise RuntimeError(
                        f"Could not verify saved image: {processed_path}"
                    )

                elapsed = time.time() - page_start

                processed_pages += 1

                page_records.append({
                    "page_number": page_number,
                    "status": "success",
                    "rendered_file": rendered_path.name,
                    "preprocessed_file": processed_path.name,
                    "width": int(processed_image.shape[1]),
                    "height": int(processed_image.shape[0]),
                    "processing_time_seconds": round(elapsed, 2),
                })

                print(f"Rendered: {rendered_path.name}")

                print(
                    f"Preprocessed: {processed_path.name} "
                    f"({processed_image.shape[1]} x {processed_image.shape[0]})"
                )

                print(f"Time: {elapsed:.2f}s\n")

            except Exception as page_error:

                failed_pages.append(page_number)

                page_records.append({
                    "page_number": page_number,
                    "status": "failed",
                    "error": str(page_error),
                })

                print(f"FAILED page {page_number}: {page_error}\n")

    finally:

        pdf.close()

    total_time = time.time() - total_start

    summary = {
        "pdf_file": pdf_path.name,
        "total_pages": total_pages,
        "processed_pages": processed_pages,
        "skipped_pages": skipped_pages,
        "failed_pages": failed_pages,
        "render_dpi": render_dpi,
        "target_width": target_width,
        "deskew_enabled": enable_deskew,
        "total_time_seconds": round(total_time, 2),
        "output_dir": str(output_dir),
        "pages": page_records,
    }

    summary_path = output_dir / "preprocessing_summary.json"

    with open(summary_path, "w", encoding="utf-8") as file:
        json.dump(summary, file, indent=2, ensure_ascii=False)

    print("\n========== PREPROCESSING SUMMARY ==========")

    print("Total pages:", total_pages)
    print("Newly processed:", processed_pages)
    print("Skipped existing:", skipped_pages)
    print("Failed pages:", failed_pages)
    print("Total time:", round(total_time, 2), "seconds")
    print("Output folder:", output_dir)
    print("Summary file:", summary_path)

    print("===========================================\n")

    if failed_pages:
        print("Some pages failed. Check preprocessing_summary.json.")
    else:
        print("PDF preprocessing completed successfully.")

    return summary


# ============================================================
# STANDALONE EXECUTION
# ============================================================

def main() -> None:

    process_pdf(
        pdf_path=PDF_PATH,
        output_dir=OUTPUT_DIR,
        render_dpi=RENDER_DPI,
        target_width=TARGET_WIDTH,
        enable_deskew=ENABLE_DESKEW,
        resume=RESUME,
    )


if __name__ == "__main__":
    main()
