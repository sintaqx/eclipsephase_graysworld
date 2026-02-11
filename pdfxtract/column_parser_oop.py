"""
Column Parser for PDF Text Extraction (Object-Oriented)
========================================================
Intelligently detects and extracts multi-column layouts from PDF text
using an object-oriented design.
"""

import re
import sys
import json
from pathlib import Path
from typing import List, Tuple, Optional, Dict, Any
from collections import Counter, defaultdict
from dataclasses import dataclass, field, asdict

# Optional YAML support
try:
    import yaml
    HAS_YAML = True
except ImportError:
    HAS_YAML = False


@dataclass
class LayoutConfig:
    """Configuration for page layout detection and processing."""
    min_gap: int = 10  # Minimum space to consider a column gap
    column_tolerance: int = 5  # How much columns can shift and still match
    footer_detection: bool = True  # Whether to detect and exclude footers
    layout_type: str = "auto"  # "auto", "toc", "normal", "single", "two", "three"
    force_column_count: Optional[int] = None  # Force specific number of columns (overrides detection)
    custom_column_positions: Optional[List[Tuple[int, int]]] = None  # Manually specify column positions
    gutter: int = 0  # Minimum gutter width between columns (additional to min_gap)
    use_percentage: bool = False  # Use percentage-based column detection
    column_percentages: Optional[List[float]] = None  # Column widths as percentages (e.g., [33.3, 33.3, 33.4] for 3 columns)
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'LayoutConfig':
        """Create LayoutConfig from a dictionary."""
        # Convert custom_column_positions from list of lists to list of tuples
        if 'custom_column_positions' in data and data['custom_column_positions']:
            data['custom_column_positions'] = [tuple(pos) for pos in data['custom_column_positions']]
        # Ensure column_percentages is a list of floats
        if 'column_percentages' in data and data['column_percentages']:
            data['column_percentages'] = [float(p) for p in data['column_percentages']]
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert LayoutConfig to dictionary."""
        result = asdict(self)
        # Convert custom_column_positions from list of tuples to list of lists for JSON
        if result.get('custom_column_positions'):
            result['custom_column_positions'] = [list(pos) for pos in result['custom_column_positions']]
        return result
    
    @classmethod
    def for_toc(cls) -> 'LayoutConfig':
        """Preset configuration for Table of Contents pages."""
        return cls(
            min_gap=15,  # Larger gap for TOC (handles right-aligned page numbers)
            column_tolerance=8,  # More tolerance for TOC alignment
            layout_type="toc",
            footer_detection=True
        )
    
    @classmethod
    def for_normal(cls) -> 'LayoutConfig':
        """Preset configuration for normal multi-column pages."""
        return cls(
            min_gap=10,
            column_tolerance=5,
            layout_type="normal",
            footer_detection=True
        )
    
    @classmethod
    def for_single_column(cls) -> 'LayoutConfig':
        """Preset configuration for single-column pages."""
        return cls(
            min_gap=10,
            column_tolerance=5,
            layout_type="single",
            force_column_count=1
        )


class Column:
    """Represents a single column of text."""
    
    def __init__(self, position: int, start_pos: int, end_pos: int):
        """
        Args:
            position: Column number (1, 2, or 3)
            start_pos: Starting character position
            end_pos: Ending character position
        """
        self.position = position
        self.start_pos = start_pos
        self.end_pos = end_pos
        self.lines: List[str] = []
    
    def add_line(self, text: str):
        """Add a line of text to this column."""
        if text.strip():
            self.lines.append(text.strip())
    
    def get_text(self) -> str:
        """Get all text in this column as a single string."""
        return '\n'.join(self.lines)
    
    def __repr__(self):
        return f"Column({self.position}, {len(self.lines)} lines)"


class Table:
    """Represents a table structure."""
    
    def __init__(self, start_line: int, column_positions: List[Tuple[int, int]]):
        """
        Args:
            start_line: Line number where table starts
            column_positions: List of (start, end) tuples for each column
        """
        self.start_line = start_line
        self.column_positions = column_positions
        self.rows: List[List[str]] = []
    
    def add_row(self, row_data: List[str]):
        """Add a row of data to the table."""
        self.rows.append(row_data)
    
    def get_markdown(self) -> List[str]:
        """Get table as markdown format."""
        if not self.rows:
            return ["[TABLE EMPTY]"]
        
        output = ["[TABLE START]"]
        
        for row in self.rows:
            row_line = "| " + " | ".join(row) + " |"
            output.append(row_line)
        
        output.append("[TABLE END]")
        return output
    
    def __repr__(self):
        return f"Table({len(self.rows)} rows, {len(self.column_positions)} columns)"


class Page:
    """Represents a single page with columns and tables."""
    
    def __init__(self, page_num: int, lines: List[str], config: Optional[LayoutConfig] = None, inspect_only: bool = False):
        """
        Args:
            page_num: Page number (0-indexed)
            lines: All lines from the page
            config: Optional layout configuration (uses default if not provided)
            inspect_only: If True, only detect layout without processing
        """
        self.page_num = page_num
        self.original_lines = lines
        self.columns: List[Column] = []
        self.tables: List[Table] = []
        self.single_column_lines: List[str] = []
        self.footer_start: Optional[int] = None
        self.config = config or LayoutConfig()
        self._inspect_mode = inspect_only
        
        # Detect layout
        self._detect_layout()
        
        # Only process if not in inspect mode
        if not inspect_only:
            self._process_page()
    
    def _detect_layout(self):
        """Detect the page's column layout."""
        # Clean lines
        cleaned = [line.replace('\x08', '') for line in self.original_lines]
        
        # Detect and exclude footer
        is_footer, footer_start = self._detect_footer(cleaned)
        if is_footer:
            self.footer_start = footer_start
            content_lines = cleaned[:footer_start]
        else:
            content_lines = cleaned
        
        # Detect layout (use config or force settings)
        if self.config.use_percentage and self.config.column_percentages:
            # Use percentage-based column detection
            self.num_columns = len(self.config.column_percentages)
            max_line_len = max(len(l) for l in content_lines if l.strip()) if content_lines else 80
            self.column_positions = self._calculate_percentage_positions(max_line_len, self.config.column_percentages)
        elif self.config.force_column_count is not None:
            self.num_columns = self.config.force_column_count
            if self.config.custom_column_positions:
                self.column_positions = self.config.custom_column_positions
            else:
                # Auto-detect positions even with forced count
                _, self.column_positions = self._analyze_page_layout(content_lines)
        else:
            self.num_columns, self.column_positions = self._analyze_page_layout(content_lines)
        
        # Store detection results for inspection
        self.num_columns_detected = self.num_columns
        self.column_positions_detected = self.column_positions
        self.footer_detected = is_footer
        self.footer_line = footer_start if is_footer else None
        
        if not hasattr(self, '_inspect_mode') or not self._inspect_mode:
            print(f"  Page {self.page_num + 1}: {self.num_columns}-column layout detected")
            if self.column_positions:
                print(f"  Page {self.page_num + 1}: Column positions: {self.column_positions}")
            if is_footer:
                print(f"  Page {self.page_num + 1}: Footer detected at line {footer_start}")
    
    def _detect_footer(self, lines: List[str]) -> Tuple[bool, int]:
        """Detect if the last few lines look like a footer."""
        if len(lines) < 3:
            return False, -1
        
        footer_candidates = lines[-5:]
        footer_start = len(lines) - 5
        
        footer_score = 0
        for line in footer_candidates:
            stripped = line.strip()
            
            # Page number pattern
            if stripped and (stripped.isdigit() or 
                           (len(stripped) < 15 and stripped.replace('.', '').replace('-', '').isdigit())):
                footer_score += 3
            
            # Very short line
            if len(stripped) < 20 and stripped:
                footer_score += 1
            
            # Centered (lots of leading spaces)
            leading_spaces = len(line) - len(line.lstrip())
            if leading_spaces > 30:
                footer_score += 1
        
        is_footer = footer_score >= 3
        return is_footer, footer_start if is_footer else -1
    
    def _analyze_page_layout(self, lines: List[str], min_gap: Optional[int] = None) -> Tuple[int, List[Tuple[int, int]]]:
        """Analyze page to determine column layout."""
        if not lines:
            return 1, []
        
        # Use config min_gap if not provided
        if min_gap is None:
            min_gap = self.config.min_gap
        
        column_counts = Counter()
        gap_positions_by_length = defaultdict(list)
        
        for line in lines:
            if not line.strip():
                continue
            
            gaps = self._detect_column_gaps(line, min_gap)
            if not gaps:
                column_counts[1] += 1
                continue
            
            # Determine likely column count
            if len(gaps) == 1:
                likely_cols = 2
            elif len(gaps) >= 2:
                likely_cols = 3
            else:
                likely_cols = 1
            
            column_counts[likely_cols] += 1
            
            for gap_start, gap_end in gaps:
                gap_length = gap_end - gap_start
                gap_positions_by_length[gap_length].append(gap_start)
        
        if not column_counts:
            return 1, []
        
        dominant_cols = column_counts.most_common(1)[0][0]
        
        # Find standard column positions
        if dominant_cols == 2:
            all_gaps = []
            for line in lines:
                if not line.strip():
                    continue
                gaps = self._detect_column_gaps(line, min_gap)
                if len(gaps) == 1:
                    all_gaps.append(gaps[0])
            
            if all_gaps:
                gap_starts = sorted([g[0] for g in all_gaps])
                gap_ends = sorted([g[1] for g in all_gaps])
                median_start = gap_starts[len(gap_starts) // 2]
                median_end = gap_ends[len(gap_ends) // 2]
                
                max_line_len = max(len(l) for l in lines if l.strip())
                return 2, [(0, median_start), (median_end, max_line_len)]
        
        elif dominant_cols == 3:
            gap1_positions = []
            gap2_positions = []
            
            for line in lines:
                if not line.strip():
                    continue
                gaps = self._detect_column_gaps(line, min_gap)
                if len(gaps) >= 2:
                    gap1_positions.append(gaps[0])
                    gap2_positions.append(gaps[1])
            
            if gap1_positions and gap2_positions:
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
        
        return 1, []
    
    def _detect_column_gaps(self, line: str, min_gap: Optional[int] = None) -> List[Tuple[int, int]]:
        """Detect column gaps in a line."""
        if min_gap is None:
            min_gap = self.config.min_gap
        
        # Add gutter to minimum gap requirement
        effective_min_gap = min_gap + self.config.gutter
        
        gaps = []
        i = 0
        
        while i < len(line):
            if line[i] == ' ':
                start = i
                while i < len(line) and line[i] == ' ':
                    i += 1
                end = i
                
                if end - start >= effective_min_gap:
                    gaps.append((start, end))
            else:
                i += 1
        
        return gaps
    
    def _calculate_percentage_positions(self, line_width: int, percentages: List[float]) -> List[Tuple[int, int]]:
        """Calculate column positions based on percentages of line width."""
        if not percentages or sum(percentages) > 100.1:  # Allow small rounding errors
            return []
        
        positions = []
        current_pos = 0
        gutter_width = self.config.gutter if self.config.gutter > 0 else 0
        
        for i, pct in enumerate(percentages):
            col_width = int((line_width * pct) / 100.0)
            start = current_pos
            end = start + col_width
            
            positions.append((start, end))
            
            # Move to next column position (add gutter if not last column)
            if i < len(percentages) - 1:
                current_pos = end + gutter_width
            else:
                current_pos = end
        
        return positions
    
    def _match_column_structure(self, current: List[Tuple[int, int]], 
                               standard: List[Tuple[int, int]], 
                               tolerance: int = 10) -> bool:
        """Check if current column structure matches standard."""
        if not current or not standard:
            return False
        if len(current) != len(standard):
            return False
        
        # More lenient matching - check if start positions are close
        for curr, std in zip(current, standard):
            # Allow more tolerance for start positions (columns can shift slightly)
            if abs(curr[0] - std[0]) > tolerance:
                return False
            # End positions can vary more (text length differences)
            if abs(curr[1] - std[1]) > tolerance * 2:
                return False
        
        return True
    
    def _process_page(self):
        """Process the page and populate columns/tables."""
        # Clean lines
        cleaned = [line.replace('\x08', '') for line in self.original_lines]
        
        # Exclude footer
        content_end = self.footer_start if self.footer_start else len(cleaned)
        content_lines = cleaned[:content_end]
        
        if not content_lines:
            return
        
        # Process based on layout
        if self.num_columns > 1 and self.column_positions:
            self._process_multi_column(content_lines)
        else:
            self._process_single_column(content_lines)
    
    def _process_multi_column(self, lines: List[str]):
        """Process a multi-column page."""
        # First pass: identify tables
        i = 0
        current_table = None
        table_start = None
        table_line_indices = set()
        
        while i < len(lines):
            line = lines[i]
            
            if not line.strip():
                # Empty line - end current table if any
                if current_table:
                    if len(current_table.rows) >= 5:
                        # Mark these lines as part of table
                        for idx in range(table_start, i):
                            table_line_indices.add(idx)
                        self.tables.append(current_table)
                    current_table = None
                    table_start = None
                i += 1
                continue
            
            # Check if line matches page layout
            gaps = self._detect_column_gaps(line)
            if gaps:
                line_positions = self._extract_column_positions(line, gaps)
                
                if self._match_column_structure(line_positions, self.column_positions, tolerance=self.config.column_tolerance):
                    # Matches layout - could be table or regular columns
                    if table_start is None:
                        table_start = i
                        current_table = Table(table_start, self.column_positions)
                    
                    # Extract row data
                    row_data = []
                    for start, end in self.column_positions:
                        if end <= len(line):
                            chunk = line[start:end].rstrip()
                        else:
                            chunk = line[start:].rstrip() if start < len(line) else ""
                        row_data.append(chunk)
                    
                    current_table.add_row(row_data)
                else:
                    # Doesn't match - end table
                    if current_table:
                        if len(current_table.rows) >= 5:
                            for idx in range(table_start, i):
                                table_line_indices.add(idx)
                            self.tables.append(current_table)
                        current_table = None
                        table_start = None
            else:
                # No gaps - end table
                if current_table:
                    if len(current_table.rows) >= 5:
                        for idx in range(table_start, i):
                            table_line_indices.add(idx)
                        self.tables.append(current_table)
                    current_table = None
                    table_start = None
            
            i += 1
        
        # Handle remaining table
        if current_table and len(current_table.rows) >= 5:
            for idx in range(table_start, len(lines)):
                table_line_indices.add(idx)
            self.tables.append(current_table)
        
        # Second pass: extract columns from non-table lines
        self._extract_columns_from_lines(lines, table_line_indices)
    
    def _extract_columns_from_lines(self, lines: List[str], table_line_indices: set):
        """Extract text into column objects."""
        for i, line in enumerate(lines):
            # Skip if this line is part of a table
            if i in table_line_indices:
                continue
            
            if not line.strip():
                continue
            
            gaps = self._detect_column_gaps(line)
            if gaps:
                line_positions = self._extract_column_positions(line, gaps)
                
                # Use standard positions directly instead of matching
                # (since we already determined the page layout)
                if len(line_positions) == len(self.column_positions):
                    # Extract text for each column using standard positions
                    for col_idx, (start, end) in enumerate(self.column_positions):
                        col_position = col_idx + 1
                        
                        # Find or create column
                        column = None
                        for col in self.columns:
                            if col.position == col_position:
                                column = col
                                break
                        
                        if not column:
                            column = Column(col_position, start, end)
                            self.columns.append(column)
                        
                        # Extract text
                        if end <= len(line):
                            chunk = line[start:end].rstrip()
                        else:
                            chunk = line[start:].rstrip() if start < len(line) else ""
                        
                        if chunk:
                            column.add_line(chunk)
                else:
                    # Doesn't match layout - treat as single column
                    self.single_column_lines.append(line.rstrip())
            else:
                # No gaps - single column
                self.single_column_lines.append(line.rstrip())
    
    def _extract_column_positions(self, line: str, gaps: List[Tuple[int, int]]) -> List[Tuple[int, int]]:
        """Extract column positions from a line given gaps."""
        if not gaps:
            stripped = line.rstrip()
            if stripped:
                return [(0, len(stripped))]
            return []
        
        columns = []
        start = 0
        
        for gap_start, gap_end in gaps:
            if gap_start > start:
                columns.append((start, gap_start))
            start = gap_end
        
        if start < len(line):
            end = len(line.rstrip())
            if end > start:
                columns.append((start, end))
        
        return columns
    
    def _process_single_column(self, lines: List[str]):
        """Process a single-column page."""
        for line in lines:
            if line.strip():
                self.single_column_lines.append(line.rstrip())
    
    def get_output(self) -> List[str]:
        """Get formatted output for this page."""
        output = []
        
        # Add tables first
        for table in self.tables:
            output.extend(table.get_markdown())
            output.append("")
        
        # Add multi-column content
        if self.columns:
            output.append("[COLUMN SECTION START]")
            sorted_cols = sorted(self.columns, key=lambda c: c.position)
            for idx, col in enumerate(sorted_cols):
                if col.lines:  # Only add if column has content
                    output.extend(col.lines)
                    if idx < len(sorted_cols) - 1:
                        output.append("---")
            output.append("[COLUMN SECTION END]")
            output.append("")
        
        # Add single-column content
        if self.single_column_lines:
            output.extend(self.single_column_lines)
            output.append("")
        
        return output
    
    def print_summary(self):
        """Print a summary of the page structure."""
        print(f"Page {self.page_num + 1} Summary:")
        print(f"  Layout: {self.num_columns}-column")
        print(f"  Columns: {len(self.columns)}")
        for col in sorted(self.columns, key=lambda c: c.position):
            print(f"    Column {col.position}: {len(col.lines)} lines")
        print(f"  Tables: {len(self.tables)}")
        for table in self.tables:
            print(f"    Table: {len(table.rows)} rows, {len(table.column_positions)} columns")
        print(f"  Single-column lines: {len(self.single_column_lines)}")
    
    def print_inspection(self):
        """Print detailed inspection information without processing."""
        print(f"\n{'='*60}")
        print(f"PAGE {self.page_num + 1} INSPECTION")
        print(f"{'='*60}")
        print(f"Total lines: {len(self.original_lines)}")
        print(f"Config: min_gap={self.config.min_gap}, tolerance={self.config.column_tolerance}, layout_type={self.config.layout_type}, gutter={self.config.gutter}")
        
        if self.footer_detected:
            print(f"Footer: Detected at line {self.footer_line}")
        else:
            print(f"Footer: Not detected")
        
        print(f"\nDetected Layout:")
        print(f"  Column count: {self.num_columns_detected}")
        if self.config.use_percentage and self.config.column_percentages:
            print(f"  Detection method: Percentage-based")
            print(f"  Column percentages: {self.config.column_percentages}")
            print(f"  Gutter width: {self.config.gutter}")
        if self.column_positions_detected:
            print(f"  Column positions:")
            max_line_len = max(len(l) for l in self.original_lines if l.strip()) if self.original_lines else 1
            for idx, (start, end) in enumerate(self.column_positions_detected, 1):
                width = end - start
                pct = (width / max_line_len * 100) if max_line_len > 0 else 0
                print(f"    Column {idx}: position {start} to {end} (width: {width}, ~{pct:.1f}%)")
        else:
            print(f"  Column positions: None (single column)")
        
        # Show sample lines with gap analysis
        print(f"\nSample Line Analysis (first 10 non-empty lines):")
        cleaned = [line.replace('\x08', '') for line in self.original_lines]
        content_end = self.footer_line if self.footer_line else len(cleaned)
        content_lines = cleaned[:content_end]
        
        sample_count = 0
        for i, line in enumerate(content_lines):
            if line.strip() and sample_count < 10:
                gaps = self._detect_column_gaps(line)
                print(f"  Line {i+1}: length={len(line)}, gaps={len(gaps)}")
                if gaps:
                    for gap_idx, (gap_start, gap_end) in enumerate(gaps, 1):
                        gap_size = gap_end - gap_start
                        print(f"    Gap {gap_idx}: position {gap_start}-{gap_end} (size: {gap_size})")
                    line_positions = self._extract_column_positions(line, gaps)
                    print(f"    Extracted columns: {line_positions}")
                else:
                    print(f"    No gaps detected (single column line)")
                sample_count += 1
        
        print(f"{'='*60}\n")
    
    def __repr__(self):
        return f"Page({self.page_num + 1}, {self.num_columns}-col, {len(self.columns)} columns, {len(self.tables)} tables)"


class Document:
    """Represents the entire document with multiple pages."""
    
    def __init__(self):
        self.pages: List[Page] = []
    
    def add_page(self, page: Page):
        """Add a page to the document."""
        self.pages.append(page)
    
    def get_output(self) -> List[str]:
        """Get formatted output for the entire document."""
        output = []
        
        for i, page in enumerate(self.pages):
            output.extend(page.get_output())
            
            # Add page break (except after last page)
            if i < len(self.pages) - 1:
                output.append("")
                output.append("\f")
                output.append("")
        
        return output
    
    def __repr__(self):
        return f"Document({len(self.pages)} pages)"


def load_config_file(config_file: str) -> Dict[int, LayoutConfig]:
    """
    Load configuration from YAML or JSON file.
    
    Expected format:
    {
      "default": { "min_gap": 10, "column_tolerance": 5, ... },
      "pages": {
        "0": { "min_gap": 15, "layout_type": "toc" },
        "5": { "force_column_count": 2 }
      }
    }
    
    Returns dict mapping page numbers (0-indexed) to LayoutConfig objects.
    """
    config_path = Path(config_file)
    if not config_path.exists():
        raise FileNotFoundError(f"Config file not found: {config_file}")
    
    with open(config_path, 'r', encoding='utf-8') as f:
        if config_path.suffix.lower() in ['.yaml', '.yml']:
            if not HAS_YAML:
                raise ImportError("YAML support requires PyYAML. Install with: pip install pyyaml")
            data = yaml.safe_load(f)
        elif config_path.suffix.lower() == '.json':
            data = json.load(f)
        else:
            # Try to auto-detect
            if HAS_YAML:
                try:
                    data = yaml.safe_load(f)
                except:
                    f.seek(0)
                    data = json.load(f)
            else:
                data = json.load(f)
    
    page_configs = {}
    
    # Load default config if present
    default_config = LayoutConfig()
    if 'default' in data:
        default_config = LayoutConfig.from_dict(data['default'])
    
    # Load page-specific configs
    if 'pages' in data:
        for page_str, page_data in data['pages'].items():
            try:
                page_num = int(page_str)
                # Merge with default
                page_dict = default_config.to_dict()
                page_dict.update(page_data)
                page_configs[page_num] = LayoutConfig.from_dict(page_dict)
            except (ValueError, KeyError) as e:
                print(f"Warning: Invalid page config for '{page_str}': {e}")
    
    return page_configs, default_config


def inspect_pages(
    input_file: str,
    page_num: Optional[int] = None,
    start_page: Optional[int] = None,
    end_page: Optional[int] = None,
    config: Optional[LayoutConfig] = None,
    page_configs: Optional[Dict[int, LayoutConfig]] = None
):
    """
    Inspect pages and show detection results without processing.
    
    Args:
        input_file: Path to input text file
        page_num: Optional specific page number to inspect (0-indexed)
        start_page: Optional starting page number (0-indexed, inclusive)
        end_page: Optional ending page number (0-indexed, inclusive)
        config: Optional default layout configuration
        page_configs: Optional dict mapping page numbers to specific configs
    """
    print(f"Reading {input_file}...")
    
    with open(input_file, 'r', encoding='utf-8', errors='ignore') as f:
        content = f.read()
    
    # Split by page breaks
    if '\f' in content:
        pages = content.split('\f')
    else:
        pages = [content]
    
    print(f"Found {len(pages)} page(s)...\n")
    
    # Determine which pages to inspect
    if page_num is not None:
        if 0 <= page_num < len(pages):
            page_config = page_configs.get(page_num, config) if page_configs else config
            lines = pages[page_num].splitlines(keepends=False)
            page = Page(page_num, lines, page_config, inspect_only=True)
            page.print_inspection()
        else:
            print(f"Error: Page {page_num + 1} not found (file has {len(pages)} pages)")
    elif start_page is not None or end_page is not None:
        start = start_page if start_page is not None else 0
        end = end_page if end_page is not None else len(pages) - 1
        start = max(0, start)
        end = min(len(pages) - 1, end)
        
        for page_idx in range(start, end + 1):
            page_config = page_configs.get(page_idx, config) if page_configs else config
            lines = pages[page_idx].splitlines(keepends=False)
            page = Page(page_idx, lines, page_config, inspect_only=True)
            page.print_inspection()
    else:
        print("Error: Must specify --page, --start, or --end for inspection mode")


def process_columnar_text(
    input_file: str, 
    output_file: str, 
    page_num: Optional[int] = None,
    start_page: Optional[int] = None,
    end_page: Optional[int] = None,
    config: Optional[LayoutConfig] = None,
    page_configs: Optional[Dict[int, LayoutConfig]] = None
):
    """
    Main processing function using OOP design.
    
    Args:
        input_file: Path to input text file
        output_file: Path to output cleaned text file
        page_num: Optional specific page number to process (0-indexed)
        start_page: Optional starting page number (0-indexed, inclusive)
        end_page: Optional ending page number (0-indexed, inclusive)
        config: Optional default layout configuration for all pages
        page_configs: Optional dict mapping page numbers (0-indexed) to specific configs
    """
    print(f"Reading {input_file}...")
    
    with open(input_file, 'r', encoding='utf-8', errors='ignore') as f:
        content = f.read()
    
    # Split by page breaks
    if '\f' in content:
        pages = content.split('\f')
    else:
        pages = [content]
    
    print(f"Found {len(pages)} page(s)...")
    
    document = Document()
    
    # Determine which pages to process
    if page_num is not None:
        # Single page mode
        if 0 <= page_num < len(pages):
            print(f"Processing page {page_num + 1} only...")
            page_config = page_configs.get(page_num, config) if page_configs else config
            lines = pages[page_num].splitlines(keepends=False)
            page = Page(page_num, lines, page_config, inspect_only=False)
            document.add_page(page)
            page.print_summary()
        else:
            print(f"Error: Page {page_num + 1} not found (file has {len(pages)} pages)")
            return
    elif start_page is not None or end_page is not None:
        # Page range mode
        start = start_page if start_page is not None else 0
        end = end_page if end_page is not None else len(pages) - 1
        start = max(0, start)
        end = min(len(pages) - 1, end)
        
        print(f"Processing pages {start + 1} to {end + 1} ({end - start + 1} pages)...")
        for page_idx in range(start, end + 1):
            page_config = page_configs.get(page_idx, config) if page_configs else config
            lines = pages[page_idx].splitlines(keepends=False)
            page = Page(page_idx, lines, page_config, inspect_only=False)
            document.add_page(page)
    else:
        # All pages mode
        print(f"Processing all {len(pages)} pages...")
        for page_idx, page_content in enumerate(pages):
            page_config = page_configs.get(page_idx, config) if page_configs else config
            lines = page_content.splitlines(keepends=False)
            page = Page(page_idx, lines, page_config, inspect_only=False)
            document.add_page(page)
    
    # Generate output
    print(f"Saving to {output_file}...")
    output_lines = document.get_output()
    
    with open(output_file, 'w', encoding='utf-8') as f:
        f.write('\n'.join(output_lines))
    
    print("Done!")
    print(f"Document summary: {document}")


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(
        description="Extract columns from PDF text using OOP design",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Inspect single page (no processing)
  python column_parser_oop.py input.txt --inspect --page 5
  
  # Inspect page range
  python column_parser_oop.py input.txt --inspect --start 0 --end 5
  
  # Process single page
  python column_parser_oop.py input.txt output.txt --page 5
  
  # Process with config file
  python column_parser_oop.py input.txt output.txt --start 0 --end 10 --config config.yaml
  
  # Use TOC layout preset for specific pages
  python column_parser_oop.py input.txt output.txt --start 0 --end 5 --layout toc
  
  # Custom min_gap for better detection
  python column_parser_oop.py input.txt output.txt --page 6 --min-gap 15
        """
    )
    parser.add_argument("input_file", help="Input text file")
    parser.add_argument("output_file", nargs='?', default=None, help="Output text file (required unless --inspect)")
    parser.add_argument(
        "--inspect",
        action="store_true",
        help="Inspect mode: show detection results without processing"
    )
    parser.add_argument(
        "--config",
        type=str,
        default=None,
        help="Path to YAML or JSON config file with layout parameters"
    )
    parser.add_argument(
        "--page",
        type=int,
        default=None,
        help="Process specific page only (0-indexed)"
    )
    parser.add_argument(
        "--start",
        type=int,
        default=None,
        help="Starting page number (0-indexed, inclusive)"
    )
    parser.add_argument(
        "--end",
        type=int,
        default=None,
        help="Ending page number (0-indexed, inclusive)"
    )
    parser.add_argument(
        "--layout",
        choices=["auto", "toc", "normal", "single"],
        default="auto",
        help="Layout preset: 'toc' for Table of Contents, 'normal' for standard pages, 'single' for single-column"
    )
    parser.add_argument(
        "--min-gap",
        type=int,
        default=None,
        help="Minimum space to consider a column gap (default: 10, TOC: 15)"
    )
    parser.add_argument(
        "--tolerance",
        type=int,
        default=None,
        help="Column position tolerance (default: 5, TOC: 8)"
    )
    parser.add_argument(
        "--force-columns",
        type=int,
        default=None,
        help="Force specific number of columns (1, 2, or 3)"
    )
    parser.add_argument(
        "--gutter",
        type=int,
        default=None,
        help="Minimum gutter width between columns (added to min_gap)"
    )
    parser.add_argument(
        "--use-percentage",
        action="store_true",
        help="Use percentage-based column detection"
    )
    parser.add_argument(
        "--column-percentages",
        type=str,
        default=None,
        help="Column widths as percentages, comma-separated (e.g., '33.3,33.3,33.4')"
    )
    
    args = parser.parse_args()
    
    # Check if output file is required
    if not args.inspect and not args.output_file:
        parser.error("output_file is required unless using --inspect mode")
    
    # Load config file if provided
    page_configs = None
    default_config = None
    
    if args.config:
        try:
            page_configs, default_config = load_config_file(args.config)
            print(f"Loaded config from {args.config}")
            if page_configs:
                print(f"  Found configs for {len(page_configs)} page(s)")
        except Exception as e:
            print(f"Error loading config file: {e}")
            sys.exit(1)
    
    # Create config based on arguments (override file config)
    if default_config is None:
        if args.layout == "toc":
            config = LayoutConfig.for_toc()
        elif args.layout == "normal":
            config = LayoutConfig.for_normal()
        elif args.layout == "single":
            config = LayoutConfig.for_single_column()
        else:
            config = LayoutConfig()
    else:
        config = default_config
    
    # Override with command-line arguments (highest priority)
    if args.min_gap is not None:
        config.min_gap = args.min_gap
    if args.tolerance is not None:
        config.column_tolerance = args.tolerance
    if args.force_columns is not None:
        config.force_column_count = args.force_columns
    if args.gutter is not None:
        config.gutter = args.gutter
    if args.use_percentage:
        config.use_percentage = True
    if args.column_percentages:
        try:
            config.column_percentages = [float(p.strip()) for p in args.column_percentages.split(',')]
            config.use_percentage = True
        except ValueError:
            print(f"Error: Invalid column percentages format: {args.column_percentages}")
            sys.exit(1)
    
    # Execute based on mode
    if args.inspect:
        inspect_pages(
            args.input_file,
            page_num=args.page,
            start_page=args.start,
            end_page=args.end,
            config=config,
            page_configs=page_configs
        )
    else:
        process_columnar_text(
            args.input_file, 
            args.output_file, 
            page_num=args.page,
            start_page=args.start,
            end_page=args.end,
            config=config,
            page_configs=page_configs
        )

