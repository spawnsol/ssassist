import logging
from typing import List, Dict, Any
import re
import tiktoken

logger = logging.getLogger(__name__)


class ContentExtractor:
    """Extracts text content from various document formats."""
    
    def __init__(self):
        self.tokenizer = tiktoken.get_encoding("cl100k_base")
    
    def extract(self, content: bytes, mime_type: str) -> str:
        """Main entry point for text extraction."""
        try:
            if mime_type == "text/plain" or mime_type == "text/markdown":
                return content.decode('utf-8', errors='ignore')
            
            elif mime_type == "application/pdf":
                return self._extract_pdf_text(content)
            
            elif mime_type == "text/csv":
                return self._extract_csv_text(content)
            
            elif mime_type in [
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                "application/msword"
            ]:
                return self._extract_docx_text(content)
            
            elif mime_type in [
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                "application/vnd.ms-excel"
            ]:
                return self._extract_excel_text(content)
            
            else:
                logger.warning(f"Unsupported MIME type: {mime_type}")
                return ""
                
        except Exception as e:
            logger.error(f"Failed to extract text from {mime_type}: {e}")
            return ""
    
    def _extract_pdf_text(self, file_content: bytes) -> str:
        """Extract text from PDF content."""
        try:
            # Try pdfplumber first for better text extraction
            try:
                import pdfplumber
                from io import BytesIO
                
                pdf_file = BytesIO(file_content)
                text_content = []
                
                with pdfplumber.open(pdf_file) as pdf:
                    for page in pdf.pages:
                        page_text = page.extract_text()
                        if page_text:
                            text_content.append(page_text)
                
                return "\n\n".join(text_content)
                
            except ImportError:
                logger.info("pdfplumber not available, falling back to PyPDF2")
                
            # Fallback to PyPDF2
            import PyPDF2
            from io import BytesIO
            
            pdf_file = BytesIO(file_content)
            pdf_reader = PyPDF2.PdfReader(pdf_file)
            
            text_content = []
            for page in pdf_reader.pages:
                page_text = page.extract_text()
                if page_text:
                    text_content.append(page_text)
            
            return "\n\n".join(text_content)
            
        except ImportError:
            logger.error("Neither pdfplumber nor PyPDF2 available, cannot extract PDF text")
            return "PDF text extraction not available"
        except Exception as e:
            logger.error(f"PDF extraction failed: {e}")
            return ""
    
    def _extract_docx_text(self, file_content: bytes) -> str:
        """Extract text from DOCX content."""
        try:
            from docx import Document
            from io import BytesIO
            
            doc_file = BytesIO(file_content)
            doc = Document(doc_file)
            
            text_content = []
            for paragraph in doc.paragraphs:
                if paragraph.text.strip():
                    text_content.append(paragraph.text)
            
            # Extract tables
            for table in doc.tables:
                for row in table.rows:
                    row_text = []
                    for cell in row.cells:
                        if cell.text.strip():
                            row_text.append(cell.text.strip())
                    if row_text:
                        text_content.append(" | ".join(row_text))
            
            return "\n\n".join(text_content)
            
        except ImportError:
            logger.error("python-docx not available, cannot extract DOCX text")
            return "DOCX text extraction not available"
        except Exception as e:
            logger.error(f"DOCX extraction failed: {e}")
            return ""
    
    def _extract_excel_text(self, file_content: bytes) -> str:
        """Extract text from Excel content."""
        try:
            import pandas as pd
            from io import BytesIO
            
            excel_file = BytesIO(file_content)
            
            # Read all sheets
            all_sheets = pd.read_excel(excel_file, sheet_name=None)
            
            text_content = []
            for sheet_name, df in all_sheets.items():
                text_content.append(f"Sheet: {sheet_name}")
                
                # Convert DataFrame to readable text
                if not df.empty:
                    # Headers
                    headers = df.columns.tolist()
                    text_content.append("Headers: " + " | ".join(str(h) for h in headers))
                    
                    # Rows (limit to prevent huge text blocks)
                    for i, row in df.head(100).iterrows():
                        row_values = []
                        for val in row:
                            if pd.notna(val):
                                row_values.append(str(val))
                            else:
                                row_values.append("")
                        text_content.append(" | ".join(row_values))
                
                text_content.append("")  # Empty line between sheets
            
            return "\n".join(text_content)
            
        except ImportError:
            logger.error("pandas not available, cannot extract Excel text")
            return "Excel text extraction not available"
        except Exception as e:
            logger.error(f"Excel extraction failed: {e}")
            return ""
    
    def _extract_csv_text(self, file_content: bytes) -> str:
        """Extract text from CSV content (for Google Sheets exports)."""
        try:
            import pandas as pd
            from io import StringIO
            
            csv_text = file_content.decode('utf-8', errors='ignore')
            df = pd.read_csv(StringIO(csv_text))
            
            text_content = []
            
            # Headers
            if not df.empty:
                headers = df.columns.tolist()
                text_content.append("Headers: " + " | ".join(str(h) for h in headers))
                
                # Rows (limit to prevent huge text blocks)
                for i, row in df.head(100).iterrows():
                    row_values = []
                    for val in row:
                        if pd.notna(val):
                            row_values.append(str(val))
                        else:
                            row_values.append("")
                    text_content.append(" | ".join(row_values))
            
            return "\n".join(text_content)
            
        except Exception as e:
            logger.error(f"CSV extraction failed: {e}")
            # Fallback to plain text
            return file_content.decode('utf-8', errors='ignore')
    
    def chunk_text(self, text: str, max_tokens: int = 500, overlap: int = 50) -> List[str]:
        """Split text into overlapping chunks using sliding window approach."""
        if not text.strip():
            return []
        
        # Clean the text
        text = self.extract_plain_text(text)
        
        # Tokenize the text
        tokens = self.tokenizer.encode(text)
        
        if len(tokens) <= max_tokens:
            return [text]
        
        chunks = []
        start = 0
        
        while start < len(tokens):
            # Get chunk tokens
            end = min(start + max_tokens, len(tokens))
            chunk_tokens = tokens[start:end]
            
            # Decode back to text
            chunk_text = self.tokenizer.decode(chunk_tokens)
            
            if chunk_text.strip():
                chunks.append(chunk_text.strip())
            
            # Move start position with overlap
            if end >= len(tokens):
                break
            start = end - overlap
        
        return chunks
    
    def extract_plain_text(self, content: str) -> str:
        """Clean whitespace and remove excess newlines."""
        if not content:
            return ""
        
        # Remove excessive whitespace
        content = re.sub(r'\n\s*\n\s*\n+', '\n\n', content)  # Max 2 consecutive newlines
        content = re.sub(r'[ \t]+', ' ', content)  # Multiple spaces to single space
        
        # Remove control characters except newlines and tabs
        content = re.sub(r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F-\x9F]', '', content)
        
        return content.strip()