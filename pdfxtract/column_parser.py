"""
Column Parser for PDF Text Extraction
======================================
Intelligently detects and extracts multi-column layouts from PDF text
by analyzing whitespace patterns.
"""

import re
from typing import List, Tuple, Optional
from collections import Counter, defaultdict


def detect_column_gaps(line: str, min_gap: int = 10) -> List[Tuple[int, int]]:
    """
    Scans a line for sequences of consecutive spaces (column gaps).
    
    Args:
        line: The line to analyze
        min_gap: Minimum number of consecutive spaces to consider a gap
        
    Returns:
        List of (start, end) positions for each gap found
    """
    gaps = []
    i = 0
    
    while i < len(line):
        if line[i] == ' ':
            # Found start of potential gap
            start = i
            # Count consecutive spaces
            while i < len(line) and line[i] == ' ':
                i += 1
            end = i
            
            # If gap is large enough, record it
            if end - start >= min_gap:
                gaps.append((start, end))
        else:
            i += 1
    
    return gaps


def extract_column_positions(line: str, gaps: List[Tuple[int, int]]) -> List[Tuple[int, int]]:
    """
    Given detected gaps, calculates column boundaries.
    
    Args:
        line: The line being analyzed
        gaps: List of (start, end) gap positions
        
    Returns:
        List of (start, end) tuples for each column
    """
    if not gaps:
        # No gaps means single column (or no content)
        stripped = line.rstrip()
        if stripped:
            return [(0, len(stripped))]
        return []
    
    columns = []
    start = 0
    
    for gap_start, gap_end in gaps:
        # Column before this gap
        if gap_start > start:
            columns.append((start, gap_start))
        start = gap_end
    
    # Column after last gap
    if start < len(line):
        end = len(line.rstrip())
        if end > start:
            columns.append((start, end))
    
    return columns


def match_column_structure(
    current_positions: List[Tuple[int, int]],
    previous_positions: List[Tuple[int, int]],
    tolerance: int = 2
) -> bool:
    """
    Compares column positions between consecutive lines.
    
    Args:
        current_positions: Column positions from current line
        previous_positions: Column positions from previous line
        tolerance: Maximum character difference allowed for a match
        
    Returns:
        True if structures are similar enough
    """
    if not current_positions or not previous_positions:
        return False
    
    if len(current_positions) != len(previous_positions):
        return False
    
    # Check if each column position matches within tolerance
    for curr, prev in zip(current_positions, previous_positions):
        curr_start, curr_end = curr
        prev_start, prev_end = prev
        
        # Check start positions
        if abs(curr_start - prev_start) > tolerance:
            return False
        
        # Check end positions (if both have meaningful ends)
        if abs(curr_end - prev_end) > tolerance:
            return False
    
    return True


def detect_table_section(
    lines: List[str],
    start_idx: int,
    min_rows: int = 5
) -> Tuple[bool, int]:
    """
    Detects if a columnar section is actually a table.
    
    Criteria: consistent column alignment across multiple consecutive lines.
    
    Args:
        lines: All lines from the page
        start_idx: Index where the columnar section starts
        min_rows: Minimum number of consecutive matching lines to consider it a table
        
    Returns:
        Tuple of (is_table, end_idx)
    """
    if start_idx >= len(lines):
        return False, start_idx
    
    # Get column structure of first line
    first_line = lines[start_idx]
    first_gaps = detect_column_gaps(first_line)
    
    if not first_gaps:
        return False, start_idx
    
    first_positions = extract_column_positions(first_line, first_gaps)
    
    if not first_positions:
        return False, start_idx
    
    # Count consecutive lines with matching structure
    matching_count = 1
    end_idx = start_idx + 1
    
    while end_idx < len(lines):
        line = lines[end_idx]
        
        # Skip empty lines
        if not line.strip():
            end_idx += 1
            continue
        
        # Check if this line has matching column structure
        gaps = detect_column_gaps(line)
        if not gaps:
            # No gaps means end of columnar section
            break
        
        positions = extract_column_positions(line, gaps)
        
        if match_column_structure(positions, first_positions):
            matching_count += 1
            end_idx += 1
        else:
            # Structure changed, end of potential table
            break
    
    # If we have enough matching rows, it's a table
    is_table = matching_count >= min_rows
    
    return is_table, end_idx


def extract_columns_from_section(
    lines: List[str],
    start_idx: int,
    end_idx: int,
    column_positions: List[Tuple[int, int]]
) -> List[List[str]]:
    """
    Extracts text from each column in a section.
    
    Args:
        lines: All lines from the page
        start_idx: Start of section
        end_idx: End of section (exclusive)
        column_positions: Column boundaries to use
        
    Returns:
        List of lists, one per column, containing the text lines
    """
    num_columns = len(column_positions)
    columns = [[] for _ in range(num_columns)]
    
    for i in range(start_idx, end_idx):
        line = lines[i]
        
        # Skip empty lines
        if not line.strip():
            continue
        
        # Extract text from each column
        for col_idx, (start, end) in enumerate(column_positions):
            if end <= len(line):
                chunk = line[start:end].rstrip()
                if chunk:
                    columns[col_idx].append(chunk)
            elif start < len(line):
                # Column extends beyond line
                chunk = line[start:].rstrip()
                if chunk:
                    columns[col_idx].append(chunk)
    
    return columns


def format_table_output(columns: List[List[str]]) -> List[str]:
    """
    Formats extracted columns as a markdown-style table.
    
    Args:
        columns: List of column data (each column is a list of lines)
        
    Returns:
        List of formatted lines
    """
    output = ["[TABLE START]"]
    
    # Find maximum number of rows
    max_rows = max(len(col) for col in columns) if columns else 0
    
    if max_rows == 0:
        return ["[TABLE START]", "[TABLE END]"]
    
    # Format each row
    for row_idx in range(max_rows):
        row_parts = []
        for col in columns:
            if row_idx < len(col):
                row_parts.append(col[row_idx])
            else:
                row_parts.append("")
        
        # Join with pipe separators
        row_line = "| " + " | ".join(row_parts) + " |"
        output.append(row_line)
    
    output.append("[TABLE END]")
    return output


def detect_page_layout(lines: List[str], min_gap: int = 10) -> Tuple[int, List[Tuple[int, int]]]:
    """
    Analyze an entire page to determine its column layout.
    
    Args:
        lines: All lines from the page
        min_gap: Minimum gap size to consider
        
    Returns:
        Tuple of (num_columns, standard_column_positions)
        num_columns: 1, 2, or 3
        standard_column_positions: List of (start, end) for each column
    """
    if not lines:
        return 1, []
    
    # Analyze all lines to find common gap patterns
    gap_positions_by_length = defaultdict(list)
    column_counts = Counter()
    
    for line in lines:
        if not line.strip():
            continue
        
        gaps = detect_column_gaps(line, min_gap)
        if not gaps:
            column_counts[1] += 1
            continue
        
        # Determine likely column count for this line
        if len(gaps) == 1:
            likely_cols = 2
        elif len(gaps) >= 2:
            likely_cols = 3
        else:
            likely_cols = 1
        
        column_counts[likely_cols] += 1
        
        # Record gap positions for the dominant layout
        for gap_start, gap_end in gaps:
            gap_length = gap_end - gap_start
            gap_positions_by_length[gap_length].append(gap_start)
    
    # Determine dominant layout
    if not column_counts:
        return 1, []
    
    dominant_cols = column_counts.most_common(1)[0][0]
    
    # Find standard column positions by analyzing gap positions
    # Look for the most common gap positions
    if dominant_cols == 2:
        # 2-column: find the most common single gap position
        all_gaps = []
        for line in lines:
            if not line.strip():
                continue
            gaps = detect_column_gaps(line, min_gap)
            if len(gaps) == 1:
                all_gaps.append(gaps[0])
        
        if all_gaps:
            # Use median gap position
            gap_starts = sorted([g[0] for g in all_gaps])
            median_start = gap_starts[len(gap_starts) // 2]
            gap_ends = sorted([g[1] for g in all_gaps])
            median_end = gap_ends[len(gap_ends) // 2]
            
            # Calculate column boundaries
            max_line_len = max(len(l) for l in lines if l.strip())
            return 2, [(0, median_start), (median_end, max_line_len)]
    
    elif dominant_cols == 3:
        # 3-column: find the two most common gap positions
        gap1_positions = []
        gap2_positions = []
        
        for line in lines:
            if not line.strip():
                continue
            gaps = detect_column_gaps(line, min_gap)
            if len(gaps) >= 2:
                gap1_positions.append(gaps[0])
                gap2_positions.append(gaps[1])
        
        if gap1_positions and gap2_positions:
            # Use median positions
            gap1_starts = sorted([g[0] for g in gap1_positions])
            gap1_ends = sorted([g[1] for g in gap1_positions])
            gap2_starts = sorted([g[0] for g in gap2_positions])
            gap2_ends = sorted([g[1] for g in gap2_positions])
            
            median_gap1_start = gap1_starts[len(gap1_starts) // 2]
            median_gap1_end = gap1_ends[len(gap1_ends) // 2]
            median_gap2_start = gap2_starts[len(gap2_starts) // 2]
            median_gap2_end = gap2_ends[len(gap2_ends) // 2]
            
            max_line_len = max(len(l) for l in lines if l.strip())
            return 3, [
                (0, median_gap1_start),
                (median_gap1_end, median_gap2_start),
                (median_gap2_end, max_line_len)
            ]
    
    # Default to single column
    return 1, []


def detect_footer(lines: List[str]) -> Tuple[bool, int]:
    """
    Detect if the last few lines look like a footer.
    
    Args:
        lines: All lines from the page
        
    Returns:
        Tuple of (is_footer, footer_start_line_index)
    """
    if len(lines) < 3:
        return False, -1
    
    # Check last 5 lines for footer patterns
    footer_candidates = lines[-5:]
    footer_start = len(lines) - 5
    
    footer_score = 0
    
    for line in footer_candidates:
        stripped = line.strip()
        
        # Page number pattern (just digits, possibly with dots)
        if stripped and (stripped.isdigit() or 
                       (len(stripped) < 15 and stripped.replace('.', '').replace('-', '').isdigit())):
            footer_score += 3
        
        # Very short line (likely footer text)
        if len(stripped) < 20 and stripped:
            footer_score += 1
        
        # Centered (lots of leading spaces)
        leading_spaces = len(line) - len(line.lstrip())
        if leading_spaces > 30:
            footer_score += 1
    
    is_footer = footer_score >= 3
    return is_footer, footer_start if is_footer else -1


def format_column_output(columns: List[List[str]]) -> List[str]:
    """
    Formats extracted columns as separate sections.
    
    Args:
        columns: List of column data (each column is a list of lines)
        
    Returns:
        List of formatted lines
    """
    output = ["[COLUMN SECTION START]"]
    
    for col_idx, col_lines in enumerate(columns):
        if col_lines:
            output.extend(col_lines)
            # Add separator between columns (except after last)
            if col_idx < len(columns) - 1:
                output.append("---")
    
    output.append("[COLUMN SECTION END]")
    return output


def process_columnar_text(input_file: str, output_file: str):
    """
    Main processing function that detects and extracts columns from PDF text.
    
    Args:
        input_file: Path to input text file
        output_file: Path to output cleaned text file
    """
    print(f"Reading {input_file}...")
    
    with open(input_file, 'r', encoding='utf-8', errors='ignore') as f:
        content = f.read()
    
    # Split by page breaks (if present)
    if '\f' in content:
        pages = content.split('\f')
    else:
        # No page breaks - treat entire file as one page
        pages = [content]
    print(f"Processing {len(pages)} page(s)...")
    
    output_lines = []
    
    for page_idx, page in enumerate(pages):
        lines = page.splitlines(keepends=False)
        
        if not lines:
            output_lines.append("")
            continue
        
        # Clean up backspaces (often used for kerning in PDFs)
        cleaned_lines = [line.replace('\x08', '') for line in lines]
        
        # Detect footer and exclude it from processing
        is_footer, footer_start = detect_footer(cleaned_lines)
        content_end = footer_start if is_footer else len(cleaned_lines)
        content_lines = cleaned_lines[:content_end]
        
        if is_footer:
            print(f"  Page {page_idx + 1}: Footer detected at line {footer_start}")
        
        if not content_lines:
            output_lines.append("")
            continue
        
        # Detect page-level layout (2 or 3 columns)
        num_columns, standard_positions = detect_page_layout(content_lines, min_gap=10)
        
        if num_columns > 1 and standard_positions:
            print(f"  Page {page_idx + 1}: Detected {num_columns}-column layout")
            
            # Process page using detected layout
            # Group lines into sections based on whether they match the layout
            i = 0
            section_start = None
            
            while i < len(content_lines):
                line = content_lines[i]
                
                if not line.strip():
                    # Empty line - end current section if any
                    if section_start is not None:
                        _process_section(
                            content_lines, section_start, i,
                            standard_positions, output_lines
                        )
                        section_start = None
                    output_lines.append("")
                    i += 1
                    continue
                
                # Check if line matches the page layout
                gaps = detect_column_gaps(line, min_gap=10)
                if gaps:
                    line_positions = extract_column_positions(line, gaps)
                    
                    # Check if this line matches the page layout
                    if match_column_structure(line_positions, standard_positions, tolerance=5):
                        # Matches page layout - continue/start section
                        if section_start is None:
                            section_start = i
                    else:
                        # Doesn't match - end section and process as single column
                        if section_start is not None:
                            _process_section(
                                content_lines, section_start, i,
                                standard_positions, output_lines
                            )
                            section_start = None
                        
                        # Process as single column
                        output_lines.append(line.rstrip())
                else:
                    # No gaps - single column line
                    if section_start is not None:
                        _process_section(
                            content_lines, section_start, i,
                            standard_positions, output_lines
                        )
                        section_start = None
                    
                    output_lines.append(line.rstrip())
                
                i += 1
            
            # Handle remaining section
            if section_start is not None:
                _process_section(
                    content_lines, section_start, len(content_lines),
                    standard_positions, output_lines
                )
        else:
            # Single column page - just preserve lines
            for line in content_lines:
                output_lines.append(line.rstrip())
        
        # Add page break marker
        if page_idx < len(pages) - 1:
            output_lines.append("")
            output_lines.append("\f")
            output_lines.append("")
    
    # Write output
    print(f"Saving to {output_file}...")
    with open(output_file, 'w', encoding='utf-8') as f:
        f.write('\n'.join(output_lines))
    
    print("Done!")


def _process_section(
    lines: List[str],
    start_idx: int,
    end_idx: int,
    column_positions: List[Tuple[int, int]],
    output_lines: List[str]
):
    """
    Helper function to process a columnar section.
    
    Args:
        lines: All lines from the page
        start_idx: Start of section
        end_idx: End of section (exclusive)
        column_positions: Column boundaries
        output_lines: Output buffer to append to
    """
    # Check if this is a table
    is_table, table_end = detect_table_section(lines, start_idx, min_rows=5)
    
    if is_table and table_end <= end_idx:
        # Process as table
        columns = extract_columns_from_section(
            lines, start_idx, table_end, column_positions
        )
        formatted = format_table_output(columns)
        output_lines.extend(formatted)
    else:
        # Process as regular multi-column text
        columns = extract_columns_from_section(
            lines, start_idx, end_idx, column_positions
        )
        formatted = format_column_output(columns)
        output_lines.extend(formatted)


if __name__ == "__main__":
    import sys
    from pathlib import Path
    
    if len(sys.argv) < 3:
        print("Usage: python column_parser.py <input_file> <output_file>")
        sys.exit(1)
    
    input_file = sys.argv[1]
    output_file = sys.argv[2]
    
    process_columnar_text(input_file, output_file)

