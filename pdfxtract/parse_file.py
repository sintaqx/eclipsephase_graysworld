from nt import write
import os, sys, json, re
from pathlib import Path
from typing import List, Tuple, Optional, Dict, Any
from collections import Counter, defaultdict
from dataclasses import dataclass, field, asdict

import argparse

parser = argparse.ArgumentParser(
    description="Parse a file into a document object"
)
parser.add_argument("input_file", help="The file to parse")
parser.add_argument("output_file", help="The file to output the document to")   
parser.add_argument("--start_page", type=int, help="The page to start parsing from")
parser.add_argument("--end_page", type=int, help="The page to end parsing at")
parser.add_argument("--rule", type=str, help="The rule to use for parsing")
args = parser.parse_args()

class Column:
    def __init__(self):
        self.lines = []
    def add_line(self, line: str):
        self.lines.append(line)
    def get_lines(self) -> List[str]:
        return self.lines
    def __repr__(self):
        return f"Column({len(self.lines)} lines)"

class Table:
    def __init__(self):
        pass

class Page:
    def __init__(self, page_num: int, lines: List[str], rule=None):
        self.page_num = page_num
        self.rule = rule
        self.lines = lines
        self.columns = []
        self.analyze_page()

    def add_column(self, column: Column):
        self.columns.append(column)

    def _segment_page_regions(
        self, lines: List[str], top_zone: int = 10, min_blank: int = 2
    ) -> List[Tuple[str, List[int]]]:
        """Split page into main vs inset regions. Returns list of (region_type, line_indices)."""
        regions: List[Tuple[str, List[int]]] = []
        i = 0
        while i < len(lines):
            while i < len(lines) and not lines[i].strip():
                i += 1
            if i >= len(lines):
                break
            blank_count = 0
            j = i - 1
            while j >= 0 and not lines[j].strip():
                blank_count += 1
                j -= 1
            start = i
            while i < len(lines) and lines[i].strip():
                i += 1
            end = i - 1
            if start > top_zone and blank_count >= min_blank:
                region_type = "inset"
            else:
                region_type = "main"
            regions.append((region_type, list(range(start, end + 1))))
        return regions

    def analyze_page(self):
        print(f"Analyzing page {self.page_num}...")
        print(f"Rule: {self.rule}")

        if self.rule is None:
            for line in self.lines:
                if line.strip():
                    # Create a single column if needed
                    if len(self.columns) == 0:
                        self.columns.append(Column())
                    self.columns[0].add_line(line)
            return


        rule_config = self.ruleset()[self.rule]
        pattern = rule_config["pattern"]
        action_method_name = rule_config["action"]
        action_method = getattr(self, action_method_name)

        if self.rule == "2col":
            regions = self._segment_page_regions(self.lines, top_zone=10, min_blank=2)
            main_col1 = Column()
            main_col2 = Column()
            inset_columns: List[Column] = []
            for region_type, line_indices in regions:
                if region_type == "main":
                    for idx in line_indices:
                        line = self.lines[idx]
                        processed = action_method(line, pattern)
                        if len(processed) > 0:
                            if len(processed) > 0 and processed[0]:
                                main_col1.add_line(processed[0])
                            if len(processed) > 1 and processed[1]:
                                main_col2.add_line(processed[1])
                else:
                    inset_col = Column()
                    for idx in line_indices:
                        line = self.lines[idx]
                        processed = action_method(line, pattern)
                        if len(processed) > 0:
                            if len(processed) > 0 and processed[0]:
                                inset_col.add_line(processed[0])
                            if len(processed) > 1 and processed[1]:
                                inset_col.add_line(processed[1])
                    if inset_col.get_lines():
                        inset_columns.append(inset_col)
            combined_main = Column()
            for line in main_col1.get_lines():
                combined_main.add_line(line)
            for line in main_col2.get_lines():
                combined_main.add_line(line)
            self.columns = [combined_main] + inset_columns
            return

        for line in self.lines:
            processed_line = action_method(line, pattern)
            if len(processed_line) > 0:
                for i, col in enumerate(processed_line):
                    print(f"Adding column {i} with text {col}")
                    if i >= len(self.columns):
                        self.columns.append(Column())
                        print(f"Added column {i}")
                    self.columns[i].add_line(col)
        
        if self.rule == "toc":
            combined_columns = []
            for column in self.columns:
                for line in column.get_lines():
                    combined_columns.append(line)
            column_order = self.toc_reorder(combined_columns)
            self.columns = [Column()]
            for line in column_order:
                self.columns[0].add_line(line)
        # print("--------------------------------")
        # for column in (self.columns):
        #     print(f"Column: {column}")
        #     for line in column.get_lines():
        #         print(f"Line: {line}")
        

    def get_output(self) -> List[str]:
        output = []
        for column in self.columns:
            for line in column.get_lines():
                output.append(line)
        return output

    def ruleset(self) -> Dict[str, Any]:
        return {
            "toc": {
                "pattern": r"([^\x08]+?)\x08[\s]*([\d]+)",
                "action": "toc_collapse"
            },
            "tables": {
                "pattern": r"^[0-9]+\.",
                "collapse": True
            },
            "2col": {
                "pattern": r"^(.+?)(?:[ ]{2,}|\t+)(.+)$",
                "action": "two_col_collapse"
            }
        }
    def toc_collapse(self, line: str, pattern: str) -> list[str]:
        # line = line.replace('\x08', '')
        matches = re.findall(pattern, line)
        results = []
        for title, page_num in matches:
            clean_title = ' '.join(title.split())
            # print(f"Title: {clean_title}, Page Number: {page_num}")
            results.append(f"{clean_title.strip()} - {page_num.strip()}")
        return results
    def two_col_collapse(self, line: str, pattern: str) -> list[str]:
        cleaned = re.sub(r"^\s{1,20}", "", line)
        if not cleaned.strip():
            return ("", "")
        substantial_leading = re.match(r"^(\s{20,})(.+)$", cleaned)
        if substantial_leading and substantial_leading.group(2).strip():
            return ("", substantial_leading.group(2).strip())
        two_col = re.match(r"^(.+?)(?:[ ]{2,}|\t+)(.+)$", cleaned)
        if two_col:
            return (two_col.group(1).strip(), two_col.group(2).strip())
        col2_only = re.match(r"^(\s+)(\S.*)$", cleaned)
        if col2_only:
            return ("", col2_only.group(2).strip())
        return (cleaned.strip(), "")
    def toc_reorder(self, lines: List[str]) -> List[str]:
        return sorted(lines, key=lambda x: int(x.split(' - ')[1]))

class Document:
    def __init__(self):
        self.pages: List[Page] = []
    def add_page(self, page: Page):
        self.pages.append(page)
    def get_output(self) -> List[str]:
        output = []
        for i, page in enumerate(self.pages):
            output.extend(page.get_output())
            if i < len(self.pages) - 1:
                output.append("\f")
                output.append("")
        return output
    def __repr__(self):
        return f"Document({len(self.pages)} pages)"

def parse_file(input_file: str, output_file: str, start_page: Optional[int] = None, end_page: Optional[int] = None, rule: Optional[str] = None):
    
    with open(output_file, 'w', encoding='utf-8') as outfile:
        current_page_lines = []
        page_num = 0
        document = Document()

        with open(input_file, 'r', encoding='utf-8', errors='ignore') as infile:
            print(f"Parsing file {input_file}...")
            for i, line in enumerate(infile):  
                print(f"Processing line {i}...")
                print(f"Current Page: {page_num}")
                if '\f' in line:
                    print(f"Found page break at line {i}")
                    
                    
                    parts = line.split('\f', 1)
                    if parts[0].strip():
                        current_page_lines.append(parts[0].rstrip('\n'))

                    if current_page_lines:
                        print(f"Processing page {page_num}...")
                        page = Page(page_num, current_page_lines, rule=rule)
                        document.add_page(page)
                        current_page_lines = []
                    page_num += 1
                    if page_num > end_page:
                        print(f"Page {page_num} is greater than end page {end_page}, stopping")
                        break
                    elif page_num <= start_page:
                        print(f"Page {page_num} is less than start page {start_page}, skipping")
                        continue
                    
                    if len(parts) > 1 and parts[1].strip():
                        current_page_lines.append(parts[1].rstrip('\n'))
                elif start_page is not None and end_page is not None and page_num >= start_page and page_num <= end_page and line.strip():
                    print(f"Adding line {line.rstrip('\n')} to page {page_num}")
                    current_page_lines.append(line.rstrip('\n'))
                elif page_num > end_page:
                    print(f"Page {page_num} is greater than end page {end_page}, stopping")
                    break
                elif page_num < start_page:
                    print(f"Page {page_num} is less than start page {start_page}, skipping")
                    continue
        # Process last page
        if current_page_lines and page_num >= start_page and page_num <= end_page:
            print(f"Processing last page {page_num}...")
            page = Page(page_num, current_page_lines, rule=rule)
            document.add_page(page)

        outfile.write('\n'.join(document.get_output()))
        return document

if __name__ == "__main__":
    document = parse_file(args.input_file, args.output_file, start_page=args.start_page, end_page=args.end_page, rule=args.rule)
