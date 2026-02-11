"""
Eclipse Phase PDF Extractor
===========================
Extracts pages from the Eclipse Phase PDF as images or text
using the local Poppler installation.

Usage:
    python extract_pdf.py [--mode images|text|both] [--pages START-END] [--dpi DPI] [--column-cleanup]

Examples:
    python extract_pdf.py --mode text
    python extract_pdf.py --mode text --column-cleanup
    python extract_pdf.py --mode images --pages 1-50 --dpi 150
    python extract_pdf.py --mode both --pages 100-150
"""

import os
import sys
import subprocess
import argparse
from pathlib import Path
from column_parser import process_columnar_text

# Configuration
SCRIPT_DIR = Path(__file__).parent
POPPLER_BIN = SCRIPT_DIR / "poppler" / "Library" / "bin"
PDF_PATH = SCRIPT_DIR.parent / "EclipsePhase_SecondEdition.pdf"
OUTPUT_DIR = SCRIPT_DIR / "output"

# Poppler executables
PDFTOPPM = POPPLER_BIN / "pdftoppm.exe"
PDFTOTEXT = POPPLER_BIN / "pdftotext.exe"
PDFINFO = POPPLER_BIN / "pdfinfo.exe"


def check_setup():
    """Verify all required files exist."""
    errors = []
    
    if not PDF_PATH.exists():
        errors.append(f"PDF not found: {PDF_PATH}")
    
    if not PDFTOPPM.exists():
        errors.append(f"pdftoppm not found: {PDFTOPPM}")
    
    if not PDFTOTEXT.exists():
        errors.append(f"pdftotext not found: {PDFTOTEXT}")
    
    if errors:
        print("Setup errors:")
        for err in errors:
            print(f"  - {err}")
        sys.exit(1)
    
    print(f"PDF: {PDF_PATH}")
    print(f"Poppler: {POPPLER_BIN}")
    print()


def get_page_count():
    """Get total number of pages in the PDF."""
    try:
        result = subprocess.run(
            [str(PDFINFO), str(PDF_PATH)],
            capture_output=True,
            text=True,
            check=True
        )
        for line in result.stdout.split('\n'):
            if line.startswith('Pages:'):
                return int(line.split(':')[1].strip())
    except Exception as e:
        print(f"Warning: Could not get page count: {e}")
    return None


def extract_text(start_page=None, end_page=None, output_file=None):
    """Extract text from PDF using pdftotext."""
    text_dir = OUTPUT_DIR / "text"
    text_dir.mkdir(parents=True, exist_ok=True)
    
    if output_file is None:
        output_file = text_dir / "eclipse_phase_full_nopgbrk.txt"
    
    cmd = [str(PDFTOTEXT), "-nopgbrk"]
    
    if start_page:
        cmd.extend(["-f", str(start_page)])
    if end_page:
        cmd.extend(["-l", str(end_page)])
    
    cmd.extend([str(PDF_PATH), str(output_file)])
    
    print(f"Extracting text...")
    print(f"  Command: {' '.join(cmd)}")
    
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        print(f"  Output: {output_file}")
        
        # Check file size
        size = output_file.stat().st_size
        print(f"  Size: {size:,} bytes")
        
        return output_file
    except subprocess.CalledProcessError as e:
        print(f"  Error: {e.stderr}")
        return None


def extract_text_by_chapter(chapters):
    """Extract text for specific page ranges (chapters)."""
    text_dir = OUTPUT_DIR / "text" / "chapters"
    text_dir.mkdir(parents=True, exist_ok=True)
    
    for name, (start, end) in chapters.items():
        output_file = text_dir / f"{name}.txt"
        print(f"\nExtracting: {name} (pages {start}-{end})")
        extract_text(start, end, output_file)


def extract_images(start_page=None, end_page=None, dpi=150, fmt="png"):
    """Extract pages as images using pdftoppm."""
    img_dir = OUTPUT_DIR / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    
    output_prefix = img_dir / "page"
    
    cmd = [
        str(PDFTOPPM),
        f"-{fmt}",
        "-r", str(dpi),
    ]
    
    if start_page:
        cmd.extend(["-f", str(start_page)])
    if end_page:
        cmd.extend(["-l", str(end_page)])
    
    cmd.extend([str(PDF_PATH), str(output_prefix)])
    
    print(f"Extracting images (DPI: {dpi}, Format: {fmt})...")
    print(f"  Command: {' '.join(cmd)}")
    print(f"  Output directory: {img_dir}")
    
    if start_page and end_page:
        print(f"  Pages: {start_page} to {end_page} ({end_page - start_page + 1} pages)")
    
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        
        # Count output files
        image_files = list(img_dir.glob(f"page-*.{fmt}"))
        print(f"  Generated: {len(image_files)} images")
        
        return img_dir
    except subprocess.CalledProcessError as e:
        print(f"  Error: {e.stderr}")
        return None


def main():
    parser = argparse.ArgumentParser(
        description="Extract Eclipse Phase PDF content"
    )
    parser.add_argument(
        "--mode",
        choices=["text", "images", "both", "chapters"],
        default="text",
        help="Extraction mode (default: text)"
    )
    parser.add_argument(
        "--pages",
        type=str,
        default=None,
        help="Page range, e.g., '1-50' or '100-150'"
    )
    parser.add_argument(
        "--dpi",
        type=int,
        default=150,
        help="DPI for image extraction (default: 150)"
    )
    parser.add_argument(
        "--format",
        choices=["png", "jpeg"],
        default="png",
        help="Image format (default: png)"
    )
    parser.add_argument(
        "--column-cleanup",
        action="store_true",
        help="Apply column parsing cleanup to extracted text"
    )
    
    args = parser.parse_args()
    
    # Check setup
    check_setup()
    
    # Get page count
    page_count = get_page_count()
    if page_count:
        print(f"Total pages: {page_count}")
    print()
    
    # Parse page range
    start_page = None
    end_page = None
    if args.pages:
        try:
            parts = args.pages.split("-")
            start_page = int(parts[0])
            end_page = int(parts[1]) if len(parts) > 1 else start_page
        except ValueError:
            print(f"Invalid page range: {args.pages}")
            sys.exit(1)
    
    # Create output directory
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    
    # Execute based on mode
    if args.mode == "text":
        text_file = extract_text(start_page, end_page)
        if text_file and args.column_cleanup:
            print()
            print("Applying column cleanup...")
            cleaned_file = OUTPUT_DIR / "text" / "eclipse_phase_cleaned.txt"
            process_columnar_text(str(text_file), str(cleaned_file))
    
    elif args.mode == "images":
        extract_images(start_page, end_page, args.dpi, args.format)
    
    elif args.mode == "both":
        text_file = extract_text(start_page, end_page)
        if text_file and args.column_cleanup:
            print()
            print("Applying column cleanup...")
            cleaned_file = OUTPUT_DIR / "text" / "eclipse_phase_cleaned.txt"
            process_columnar_text(str(text_file), str(cleaned_file))
        print()
        extract_images(start_page, end_page, args.dpi, args.format)
    
    elif args.mode == "chapters":
        # Eclipse Phase 2E approximate chapter page ranges
        # (These may need adjustment based on actual PDF)
        chapters = {
            "00_introduction": (1, 20),
            "01_the_universe": (21, 60),
            "02_character_creation": (61, 100),
            "03_skills": (101, 130),
            "04_actions_and_combat": (131, 170),
            "05_psi": (171, 190),
            "06_gear": (191, 260),
            "07_morphs": (261, 310),
            "08_the_mesh": (311, 350),
            "09_game_information": (351, 400),
        }
        extract_text_by_chapter(chapters)
    
    print("\nDone!")


if __name__ == "__main__":
    main()

