"""
Ollama Text Processor
=====================
Processes PDF-extracted text using Ollama LLM to reorganize pages
into clean single-column format, one page at a time.
"""

import os
import sys
from pathlib import Path
from typing import List, Optional
import time

# Import ollama Client for explicit host configuration
from ollama import Client


class OllamaTextProcessor:
    """Processes text pages using Ollama LLM."""
    
    def __init__(self, model: str = "nemotron-3-nano", ollama_host: Optional[str] = None):
        """
        Initialize the processor.
        
        Args:
            model: Ollama model name to use
            ollama_host: Optional Ollama host URL (e.g., 'https://example.com' or 'http://localhost:11434').
                        If None, uses default (localhost:11434) or existing OLLAMA_HOST env var.
        """
        self.model = model
        self.processed_count = 0
        self.total_pages = 0
        
        # Determine the host to use
        if ollama_host is not None:
            self.ollama_host = ollama_host
        elif 'OLLAMA_HOST' in os.environ:
            self.ollama_host = os.environ['OLLAMA_HOST']
        else:
            self.ollama_host = 'http://localhost:11434'
        
        # Create Ollama client with explicit host
        self.client = Client(host=self.ollama_host)
        print(f"Using Ollama host: {self.ollama_host}")
    
    def check_model_available(self) -> bool:
        """Check if the specified model is available."""
        try:
            print(f"Checking models at: {self.ollama_host}")
            models_response = self.client.list()
            
            # Extract model names from response
            available_models = []
            
            # Handle ListResponse object with .models attribute
            if hasattr(models_response, 'models'):
                models_list = models_response.models
            elif isinstance(models_response, dict):
                models_list = models_response.get('models', [])
            elif isinstance(models_response, (list, tuple)):
                models_list = models_response
            else:
                models_list = []
            
            for m in models_list:
                # Handle Model objects with .model attribute
                if hasattr(m, 'model'):
                    model_name = m.model
                elif isinstance(m, dict):
                    model_name = m.get('name', m.get('model', ''))
                else:
                    model_name = str(m)
                
                if model_name:
                    available_models.append(model_name)
                    # Also add base name without tag for matching
                    base_name = model_name.split(':')[0]
                    if base_name not in available_models:
                        available_models.append(base_name)
            
            # Check if model exists (with or without :latest or other tags)
            model_found = False
            actual_model_name = None
            for available in available_models:
                # Check exact match or prefix match
                if available == self.model:
                    model_found = True
                    actual_model_name = available
                    break
                elif available.startswith(f"{self.model}:"):
                    model_found = True
                    actual_model_name = available
                    break
                elif self.model.startswith(f"{available.split(':')[0]}:"):
                    model_found = True
                    actual_model_name = available
                    break
            
            if model_found and actual_model_name:
                # Use the actual model name from Ollama
                self.model = actual_model_name.split(':')[0]  # Use base name, Ollama handles tags
                print(f"Found model: {actual_model_name}")
                return True
            
            if not model_found:
                print(f"Warning: Model '{self.model}' not found.")
                if available_models:
                    print(f"Available models:")
                    unique_models = set(m.split(':')[0] for m in available_models if m and ':' in m)
                    for m in sorted(unique_models):
                        print(f"  - {m}")
                print(f"\nTo pull the model, run: ollama pull {self.model}")
                return False
            
            return True
        except Exception as e:
            print(f"Error checking models: {e}")
            print("Make sure Ollama is running. Start it with: ollama serve")
            print("Or check if Ollama service is running in the background.")
            # Continue anyway - let the actual processing fail if model doesn't exist
            return True
    
    def process_page(self, page_text: str, page_num: int) -> str:
        """
        Process a single page through Ollama.
        
        Args:
            page_text: Raw text from the page
            page_num: Page number (1-indexed for display)
            
        Returns:
            Cleaned and reorganized text
        """
        if not page_text.strip():
            return ""
        
        prompt = f"""You are processing a page from the Eclipse Phase 2nd Edition RPG rulebook.
This text was extracted from a PDF and has formatting issues from multi-column layouts.  This is a Table of Contents page.

Your task: Reorganize this text into a clean, single-column format while:
1. Preserving the correct reading order (left-to-right, top-to-bottom) for each column
2. Maintaining text hierarchy (headers, body text, lists, tables)
3. Keeping all content intact (no deletions)
4. Preserving page numbers, references, and citations
5. Fixing any obvious column misalignments
6. Arranging the column contents numerically by page number

Page {page_num} content:
{page_text}

Output only the cleaned, reorganized text in single-column format. Do not add explanations, notes, or commentary."""

        try:
            print(f"  Processing page {page_num} (streaming enabled)...", end="", flush=True)
            start_time = time.time()
            
            # Use streaming to avoid timeout issues with remote endpoints
            full_response = ""
            # Streaming is enabled - this sends data incrementally to avoid gateway timeouts
            stream = self.client.chat(
                model=self.model,
                messages=[{
                    'role': 'user',
                    'content': prompt
                }],
                options={
                    'temperature': 0.1,  # Low temperature for consistent, factual output
                    'num_predict': 8192,  # Max tokens for output
                },
                stream=True  # Enable streaming - REQUIRED for remote endpoints through tunnels
            )
            
            # Collect streaming response
            # Streaming response format: each chunk is a dict
            # Format can be: {'message': {'content': '...', 'role': 'assistant'}, 'done': False}
            chunk_count = 0
            last_chunk_debug = None
            try:
                for chunk in stream:
                    chunk_count += 1
                    last_chunk_debug = chunk  # Keep last chunk for debugging
                    
                    # Handle different possible stream formats
                    if isinstance(chunk, dict):
                        content_piece = None
                        
                        # Try standard format first: {'message': {'content': '...'}}
                        if 'message' in chunk:
                            message = chunk['message']
                            if isinstance(message, dict) and 'content' in message:
                                content_piece = message['content']
                            elif isinstance(message, str):
                                # Sometimes message is a string directly
                                content_piece = message
                        
                        # Try alternative format: {'content': '...'}
                        if content_piece is None and 'content' in chunk:
                            content_piece = chunk['content']
                        
                        # Try response format: {'response': '...'}
                        if content_piece is None and 'response' in chunk:
                            content_piece = chunk['response']
                        
                        # Add content if we found any (including empty strings for formatting)
                        if content_piece is not None:
                            full_response += str(content_piece)
                        
                        # Check if stream is done
                        if chunk.get('done', False):
                            break
                    else:
                        # If chunk is not a dict, try to convert it
                        full_response += str(chunk)
                
            except Exception as stream_error:
                print(f" ERROR during stream processing: {stream_error}", end="", flush=True)
                if last_chunk_debug:
                    print(f" Last chunk structure: {type(last_chunk_debug)}", end="", flush=True)
            
            if chunk_count == 0:
                print(" WARNING: No chunks received from stream", end="", flush=True)
            elif not full_response.strip():
                print(f" WARNING: Received {chunk_count} chunks but no content", end="", flush=True)
                if last_chunk_debug and isinstance(last_chunk_debug, dict):
                    print(f" Sample chunk keys: {list(last_chunk_debug.keys())}", end="", flush=True)
            
            elapsed = time.time() - start_time
            cleaned_text = full_response
            
            self.processed_count += 1
            print(f" done ({elapsed:.1f}s)")
            
            return cleaned_text
            
        except Exception as e:
            print(f" ERROR: {e}")
            # Return original text on error
            return page_text
    
    def process_document(self, input_file: Path, output_file: Path, 
                        start_page: Optional[int] = None,
                        end_page: Optional[int] = None,
                        skip_empty: bool = True) -> None:
        """
        Process the entire document page by page.
        
        Args:
            input_file: Path to input text file
            output_file: Path to output file
            start_page: Optional starting page (1-indexed)
            end_page: Optional ending page (1-indexed)
            skip_empty: Skip processing empty pages
        """
        print(f"Reading {input_file}...")
        
        with open(input_file, 'r', encoding='utf-8', errors='ignore') as f:
            content = f.read()
        
        # Split by page breaks
        if '\f' in content:
            pages = content.split('\f')
        else:
            # No page breaks - treat entire file as one page
            pages = [content]
        
        self.total_pages = len(pages)
        print(f"Found {self.total_pages} page(s)")
        
        # Determine page range
        if start_page is None:
            start_page = 1
        if end_page is None:
            end_page = self.total_pages
        
        # Convert to 0-indexed
        start_idx = max(0, start_page - 1)
        end_idx = min(self.total_pages, end_page)
        
        pages_to_process = pages[start_idx:end_idx]
        print(f"Processing pages {start_page} to {end_idx} ({len(pages_to_process)} pages)")
        print()
        
        # Process each page
        processed_pages = []
        
        for i, page_text in enumerate(pages_to_process):
            page_num = start_idx + i + 1
            
            # Skip empty pages if requested
            if skip_empty and not page_text.strip():
                print(f"  Skipping empty page {page_num}")
                processed_pages.append("")
                continue
            
            # Process through Ollama
            cleaned = self.process_page(page_text, page_num)
            processed_pages.append(cleaned)
        
        # Write output
        print(f"\nWriting output to {output_file}...")
        with open(output_file, 'w', encoding='utf-8') as f:
            for i, page in enumerate(processed_pages):
                f.write(page)
                # Add page break between pages (except after last)
                if i < len(processed_pages) - 1:
                    f.write("\n\f\n")
        
        print(f"Done! Processed {self.processed_count} pages.")
        print(f"Output saved to: {output_file}")


def main():
    """Main entry point."""
    import argparse
    
    parser = argparse.ArgumentParser(
        description="Process PDF-extracted text using Ollama LLM",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Process all pages (uses localhost or OLLAMA_HOST env var)
  python ollama_text_processor.py input.txt output.txt
  
  # Use remote Ollama endpoint
  python ollama_text_processor.py input.txt output.txt --ollama-host https://example.com
  
  # Process specific page range
  python ollama_text_processor.py input.txt output.txt --start 1 --end 10
  
  # Use different model
  python ollama_text_processor.py input.txt output.txt --model mistral:7b
        """
    )
    
    parser.add_argument(
        "input_file",
        type=Path,
        help="Input text file (PDF-extracted)"
    )
    parser.add_argument(
        "output_file",
        type=Path,
        help="Output text file"
    )
    parser.add_argument(
        "--model",
        default="nemotron-3-nano",
        help="Ollama model to use (default: nemotron-3-nano)"
    )
    parser.add_argument(
        "--ollama-host",
        type=str,
        default=None,
        help="Ollama host URL (e.g., 'https://example.com' or 'http://localhost:11434'). "
             "If not specified, uses OLLAMA_HOST env var or defaults to localhost:11434"
    )
    parser.add_argument(
        "--start",
        type=int,
        default=None,
        help="Starting page number (1-indexed)"
    )
    parser.add_argument(
        "--end",
        type=int,
        default=None,
        help="Ending page number (1-indexed)"
    )
    parser.add_argument(
        "--no-skip-empty",
        action="store_true",
        help="Process empty pages (default: skip them)"
    )
    
    args = parser.parse_args()
    
    # Check input file exists
    if not args.input_file.exists():
        print(f"Error: Input file not found: {args.input_file}")
        sys.exit(1)
    
    # Create processor (pass ollama_host directly, Client will use it)
    processor = OllamaTextProcessor(model=args.model, ollama_host=args.ollama_host)
    
    # Check model availability
    if not processor.check_model_available():
        sys.exit(1)
    
    print(f"Using model: {args.model}")
    print()
    
    # Process document
    try:
        processor.process_document(
            args.input_file,
            args.output_file,
            start_page=args.start,
            end_page=args.end,
            skip_empty=not args.no_skip_empty
        )
    except KeyboardInterrupt:
        print("\n\nProcessing interrupted by user.")
        print(f"Processed {processor.processed_count} pages before interruption.")
        sys.exit(1)
    except Exception as e:
        print(f"\nError: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()

