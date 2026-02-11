"""
Spacing Diagnostic Tool
=======================
Analyzes spacing patterns in PDF text to help refine column detection rules.
Run on a subset of the file to understand spacing patterns.
"""

import sys
from pathlib import Path
from collections import Counter, defaultdict
from typing import List, Tuple


def truncate_line_text(line: str, first_chars: int = 4, last_chars: int = 4) -> str:
    """
    Truncate line text to show first and last N non-space characters.
    
    Args:
        line: The line to truncate
        first_chars: Number of non-space characters to show at start
        last_chars: Number of non-space characters to show at end
        
    Returns:
        Truncated line representation
    """
    if not line.strip():
        return "[EMPTY]"
    
    # Get first N non-space characters
    first_part = ""
    count = 0
    for char in line:
        if not char.isspace():
            first_part += char
            count += 1
            if count >= first_chars:
                break
    
    # Get last N non-space characters
    last_part = ""
    count = 0
    for char in reversed(line):
        if not char.isspace():
            last_part = char + last_part
            count += 1
            if count >= last_chars:
                break
    
    # If line is short enough, show it all
    non_space_chars = ''.join(c for c in line if not c.isspace())
    if len(non_space_chars) <= first_chars + last_chars:
        return line.strip()
    
    # Show truncated version
    return f"{first_part}...{last_part}"


def analyze_line_spacing(line: str, line_num: int) -> dict:
    """
    Analyze spacing patterns in a single line.
    
    Returns:
        Dictionary with spacing analysis
    """
    if not line.strip():
        return {
            "type": "empty",
            "line_num": line_num,
            "line_text": "[EMPTY]"
        }
    
    # Find all sequences of spaces (including single spaces)
    space_sequences = []
    i = 0
    while i < len(line):
        if line[i] == ' ':
            start = i
            while i < len(line) and line[i] == ' ':
                i += 1
            length = i - start
            if length > 0:
                space_sequences.append((start, length))
        else:
            i += 1
    
    # Separate single spaces from multi-space gaps
    single_spaces = [s for s in space_sequences if s[1] == 1]
    multi_spaces = [s for s in space_sequences if s[1] > 1]
    column_gaps = [s for s in space_sequences if s[1] >= 10]
    
    # Analyze patterns
    result = {
        "line_num": line_num,
        "line_length": len(line),
        "line_text": truncate_line_text(line, 4, 4),
        "space_sequences": space_sequences,
        "single_spaces": len(single_spaces),
        "multi_spaces": len(multi_spaces),
        "column_gaps": len(column_gaps),
        "max_gap": max([s[1] for s in space_sequences], default=0),
        "gap_count": len(space_sequences),
        "gap_positions": [s[0] for s in space_sequences],
        "gap_lengths": [s[1] for s in space_sequences],
    }
    
    # Determine likely column count (only count gaps >= 10 spaces)
    if len(column_gaps) == 1:
        result["likely_columns"] = 2
    elif len(column_gaps) >= 2:
        result["likely_columns"] = 3
    else:
        result["likely_columns"] = 1
    
    return result


def analyze_page_spacing(lines: List[str], page_num: int = 0) -> dict:
    """
    Analyze spacing patterns across an entire page.
    
    Returns:
        Dictionary with page-level analysis
    """
    if not lines:
        return {
            "page_num": page_num,
            "empty": True,
            "total_lines": 0,
            "non_empty_lines": 0,
            "dominant_layout": 1,
            "column_distribution": {},
            "gap_length_distribution": {},
            "min_gap": 0,
            "max_gap": 0,
            "avg_gap": 0,
            "line_analyses": []
        }
    
    line_analyses = []
    gap_lengths = []
    gap_positions = defaultdict(list)
    column_counts = Counter()
    
    for i, line in enumerate(lines):
        analysis = analyze_line_spacing(line, i)
        line_analyses.append(analysis)
        
        if analysis.get("space_sequences"):
            for pos, length in analysis["space_sequences"]:
                gap_lengths.append(length)
                gap_positions[length].append(pos)
            
            col_count = analysis.get("likely_columns", 1)
            column_counts[col_count] += 1
    
    # Determine dominant column layout
    if column_counts:
        dominant_layout = column_counts.most_common(1)[0][0]
    else:
        dominant_layout = 1
    
    # Find common gap positions (indicating column boundaries)
    common_gap_lengths = Counter(gap_lengths)
    
    return {
        "page_num": page_num,
        "total_lines": len(lines),
        "non_empty_lines": len([l for l in lines if l.strip()]),
        "dominant_layout": dominant_layout,
        "column_distribution": dict(column_counts),
        "gap_length_distribution": dict(common_gap_lengths.most_common(10)),
        "min_gap": min(gap_lengths) if gap_lengths else 0,
        "max_gap": max(gap_lengths) if gap_lengths else 0,
        "avg_gap": sum(gap_lengths) / len(gap_lengths) if gap_lengths else 0,
        "line_analyses": line_analyses[:20],  # First 20 lines for detail
    }


def detect_footer(lines: List[str]) -> Tuple[bool, int]:
    """
    Detect if the last few lines look like a footer.
    
    Returns:
        (is_footer, footer_start_line)
    """
    if len(lines) < 3:
        return False, -1
    
    # Check last 5 lines for footer patterns
    footer_candidates = lines[-5:]
    
    # Footer indicators:
    # - Page numbers (just digits)
    # - Centered text
    # - Repeated patterns
    # - Very short lines
    
    footer_score = 0
    footer_start = len(lines) - 5
    
    for line in footer_candidates:
        stripped = line.strip()
        
        # Page number pattern
        if stripped.isdigit() or (stripped and len(stripped) < 10 and stripped.replace('.', '').isdigit()):
            footer_score += 3
        
        # Very short line
        if len(stripped) < 20:
            footer_score += 1
        
        # Centered (lots of leading spaces)
        leading_spaces = len(line) - len(line.lstrip())
        if leading_spaces > 30:
            footer_score += 1
    
    is_footer = footer_score >= 3
    return is_footer, footer_start if is_footer else -1


def print_diagnostic_report(analysis: dict, show_lines: bool = True):
    """
    Print a formatted diagnostic report.
    """
    print("=" * 80)
    print(f"SPACING DIAGNOSTIC REPORT - Page {analysis['page_num']}")
    print("=" * 80)
    print()
    
    print(f"Total lines: {analysis['total_lines']}")
    print(f"Non-empty lines: {analysis['non_empty_lines']}")
    print(f"Dominant layout: {analysis['dominant_layout']}-column")
    print()
    
    print("Column distribution:")
    for cols, count in sorted(analysis['column_distribution'].items()):
        print(f"  {cols}-column: {count} lines")
    print()
    
    if analysis['gap_length_distribution']:
        print("Most common gap lengths:")
        for length, count in sorted(analysis['gap_length_distribution'].items(), reverse=True):
            indicator = " (column indicator)" if length >= 10 else " (not column indicator)"
            if length == 1:
                indicator = " (single space, never column indicator)"
            print(f"  {length} spaces: {count} occurrences{indicator}")
        print()
    
    if analysis['gap_length_distribution']:
        print(f"Gap statistics:")
        print(f"  Min: {analysis['min_gap']} spaces")
        print(f"  Max: {analysis['max_gap']} spaces")
        print(f"  Avg: {analysis['avg_gap']:.1f} spaces")
        print()
    
    if show_lines and analysis.get('line_analyses'):
        print("Sample line analyses (first 20 lines):")
        print("-" * 80)
        for line_analysis in analysis['line_analyses']:
            if line_analysis.get('type') == 'empty':
                print(f"Line {line_analysis['line_num']}: [EMPTY]")
            else:
                line_text = line_analysis.get('line_text', '')
                gaps = line_analysis.get('gap_lengths', [])
                single_spaces = line_analysis.get('single_spaces', 0)
                column_gaps = line_analysis.get('column_gaps', 0)
                
                # Filter out single spaces from gap display (they're not column indicators)
                multi_gaps = [g for g in gaps if g > 1]
                
                if multi_gaps:
                    gap_str = ', '.join([f"{g}sp" for g in multi_gaps])
                    if single_spaces > 0:
                        gap_str += f" (+{single_spaces}×1sp, not column indicators)"
                    print(f"Line {line_analysis['line_num']}: {line_analysis['likely_columns']}-col | "
                          f"Text: '{line_text}' | Gaps: [{gap_str}], max={line_analysis['max_gap']}sp")
                else:
                    if single_spaces > 0:
                        print(f"Line {line_analysis['line_num']}: 1-col | "
                              f"Text: '{line_text}' | {single_spaces}×1sp (not column indicators)")
                    else:
                        print(f"Line {line_analysis['line_num']}: 1-col | "
                              f"Text: '{line_text}' | (no gaps)")
        print()


def main():
    if len(sys.argv) < 2:
        print("Usage: python spacing_diagnostic.py <input_file> [start_line] [end_line] [page_num]")
        print()
        print("Examples:")
        print("  python spacing_diagnostic.py output/text/eclipse_phase_full.txt")
        print("  python spacing_diagnostic.py output/text/eclipse_phase_full.txt 60 200")
        print("  python spacing_diagnostic.py output/text/eclipse_phase_full.txt --page 5")
        sys.exit(1)
    
    input_file = Path(sys.argv[1])
    
    if not input_file.exists():
        print(f"Error: File not found: {input_file}")
        sys.exit(1)
    
    # Parse arguments
    start_line = None
    end_line = None
    page_num = None
    
    if len(sys.argv) > 2:
        if sys.argv[2] == '--page':
            page_num = int(sys.argv[3]) if len(sys.argv) > 3 else 0
        else:
            start_line = int(sys.argv[2])
            end_line = int(sys.argv[3]) if len(sys.argv) > 3 else None
    
    # Read file
    print(f"Reading {input_file}...")
    with open(input_file, 'r', encoding='utf-8', errors='ignore') as f:
        content = f.read()
    
    # Split by page breaks if present
    if '\f' in content:
        pages = content.split('\f')
        if page_num is not None:
            if 0 <= page_num < len(pages):
                lines = pages[page_num].splitlines(keepends=False)
                analysis = analyze_page_spacing(lines, page_num)
                is_footer, footer_start = detect_footer(lines)
                if is_footer:
                    print(f"\nFooter detected starting at line {footer_start}")
                print_diagnostic_report(analysis)
            else:
                print(f"Error: Page {page_num} not found (file has {len(pages)} pages)")
        else:
            # Analyze first page or subset
            if pages:
                lines = pages[0].splitlines(keepends=False)
                if start_line is not None:
                    lines = lines[start_line:end_line] if end_line else lines[start_line:]
                if lines:
                    analysis = analyze_page_spacing(lines, 0)
                    is_footer, footer_start = detect_footer(lines)
                    if is_footer:
                        print(f"\nFooter detected starting at line {footer_start}")
                    print_diagnostic_report(analysis)
                else:
                    print("Error: No lines to analyze (empty page or line range)")
            else:
                print("Error: No pages found in file")
    else:
        # No page breaks - treat as single page
        lines = content.splitlines(keepends=False)
        if start_line is not None:
            lines = lines[start_line:end_line] if end_line else lines[start_line:]
        if lines:
            analysis = analyze_page_spacing(lines, 0)
            is_footer, footer_start = detect_footer(lines)
            if is_footer:
                print(f"\nFooter detected starting at line {footer_start}")
            print_diagnostic_report(analysis)
        else:
            print("Error: No lines to analyze")


if __name__ == "__main__":
    main()

