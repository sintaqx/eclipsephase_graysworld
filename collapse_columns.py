import os
import re

def collapse_columns(input_file, output_file):
    if not os.path.exists(input_file):
        print(f"Error: {input_file} not found.")
        return

    print(f"Reading {input_file}...")
    with open(input_file, 'r', encoding='utf-8', errors='ignore') as f:
        content = f.read()

    # Split by form feed (page break character \f)
    pages = content.split('\f')
    collapsed_pages = []

    print(f"Processing {len(pages)} pages...")
    for p_idx, page in enumerate(pages):
        lines = page.splitlines()
        if not lines:
            continue

        # 1. Clean up backspaces (often used for kerning/overlapping text in PDFs)
        cleaned_lines = [l.replace('\x08', '').rstrip() for l in lines]

        # 2. Find max width of the page
        max_w = max(len(l) for l in cleaned_lines) if cleaned_lines else 0
        if max_w < 10:
            collapsed_pages.append("\n".join(cleaned_lines))
            continue

        # 3. Calculate horizontal character density
        density = [0] * max_w
        for l in cleaned_lines:
            for i, char in enumerate(l):
                if not char.isspace():
                    density[i] += 1

        # 4. Detect gutters (vertical gaps)
        # We use a small threshold to allow for occasional lines that span columns
        threshold = max(1, len(cleaned_lines) // 20) 
        gutters = []
        start = -1
        for i in range(max_w):
            if density[i] <= threshold:
                if start == -1:
                    start = i
            else:
                if start != -1:
                    if i - start >= 5: # Minimum gutter width
                        gutters.append((start, i))
                    start = -1
        if start != -1:
            gutters.append((start, max_w))

        # 5. Filter for "internal" gutters that split columns (ignore edges)
        internal_gutters = [g for g in gutters if g[0] > 5 and g[1] < max_w - 5]

        if not internal_gutters:
            collapsed_pages.append("\n".join(cleaned_lines))
            continue

        # 6. Define column boundaries
        col_ranges = []
        curr = 0
        for g_start, g_end in internal_gutters:
            col_ranges.append((curr, g_start))
            curr = g_end
        col_ranges.append((curr, max_w))

        # 7. Extract text column by column
        page_columns = [[] for _ in range(len(col_ranges))]
        for l in cleaned_lines:
            for i, (start, end) in enumerate(col_ranges):
                chunk = l[start:end].strip()
                if chunk:
                    page_columns[i].append(chunk)

        # 8. Reconstruct page text (Column 1, then Column 2, etc.)
        new_page = []
        for col_text in page_columns:
            if col_text:
                new_page.extend(col_text)
                new_page.append("") # Blank line between columns
        
        collapsed_pages.append("\n".join(new_page))

    print(f"Saving to {output_file}...")
    with open(output_file, 'w', encoding='utf-8') as f:
        f.write("\n\f\n".join(collapsed_pages))
    
    print("Done!")

if __name__ == "__main__":
    # Update paths to match your project structure
    input_path = "pdfxtract/output/text/eclipse_phase_full.txt"
    output_path = "pdfxtract/output/text/eclipse_phase_collapsed.txt"
    collapse_columns(input_path, output_path)