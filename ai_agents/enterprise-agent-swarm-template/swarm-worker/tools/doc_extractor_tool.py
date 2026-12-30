"""Document parsing and table extraction utilities inside the sandbox."""

import os
from typing import Any, Dict, List


def inspect_file_structure(file_path: str) -> Dict[str, Any]:
    """Inspects text or PDF file metadata, page counts, or preview."""
    if not os.path.exists(file_path):
        return {"error": f"File {file_path} not found"}

    stat = os.stat(file_path)
    info: Dict[str, Any] = {
        "file_name": os.path.basename(file_path),
        "size_bytes": stat.st_size,
    }

    if file_path.lower().endswith(".pdf"):
        try:
            import pypdf
            reader = pypdf.PdfReader(file_path)
            info["total_pages"] = len(reader.pages)
        except Exception as ex:
            info["pdf_error"] = str(ex)

    return info


def extract_pdf_tables(file_path: str, page_numbers: List[int] = None) -> List[Dict[str, Any]]:
    """Extracts tables from specified PDF pages using pdfplumber."""
    if not os.path.exists(file_path):
        return [{"error": f"File {file_path} not found"}]

    tables_found = []
    try:
        import pdfplumber
        with pdfplumber.open(file_path) as pdf:
            pages_to_scan = page_numbers if page_numbers else range(1, len(pdf.pages) + 1)
            for p_num in pages_to_scan:
                if 1 <= p_num <= len(pdf.pages):
                    page = pdf.pages[p_num - 1]
                    extracted = page.extract_tables()
                    for idx, tbl in enumerate(extracted):
                        if tbl and len(tbl) > 1:
                            headers = [str(col).strip() if col else f"col_{c}" for c, col in enumerate(tbl[0])]
                            rows = tbl[1:]
                            tables_found.append({
                                "page": p_num,
                                "table_index": idx,
                                "headers": headers,
                                "rows": rows,
                                "row_count": len(rows),
                            })
    except Exception as ex:
        tables_found.append({"error": f"Table extraction failed: {str(ex)}"})

    return tables_found


def verify_math_reconciliation(items: List[float], expected_total: float, tolerance: float = 0.01) -> Dict[str, Any]:
    """Helper to programmatically verify whether line items reconcile with a reported total."""
    calculated_sum = sum(items)
    diff = abs(calculated_sum - expected_total)
    matches = diff <= tolerance
    return {
        "calculated_sum": round(calculated_sum, 2),
        "expected_total": round(expected_total, 2),
        "difference": round(diff, 2),
        "reconciled": matches,
    }
