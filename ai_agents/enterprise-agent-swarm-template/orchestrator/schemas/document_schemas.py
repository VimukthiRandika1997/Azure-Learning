"""Pydantic schemas specifically tailored for enterprise document data extraction."""

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class ExtractedField(BaseModel):
    name: str = Field(description="Name or key of the extracted entity (e.g., invoice_number, total_revenue)")
    value: Any = Field(description="Extracted value (string, number, boolean, date)")
    page_number: Optional[int] = Field(default=None, description="Source page number where entity was located")
    confidence: float = Field(default=1.0, ge=0.0, le=1.0, description="Confidence score")
    raw_context: Optional[str] = Field(default=None, description="Verbatim text snippet surrounding the extracted entity")


class ExtractedTable(BaseModel):
    table_name: str = Field(description="Name or description of table (e.g., balance_sheet_liabilities)")
    page_number: Optional[int] = Field(default=None)
    headers: List[str] = Field(default_factory=list, description="Column headers")
    rows: List[List[Any]] = Field(default_factory=list, description="Table rows")
    summary: Optional[str] = Field(default=None, description="Brief summary of table contents")


class SectionExtractionResult(BaseModel):
    section_name: str
    page_range: str
    key_fields: List[ExtractedField] = Field(default_factory=list)
    tables: List[ExtractedTable] = Field(default_factory=list)
    anomalies_or_notes: List[str] = Field(default_factory=list, description="Discrepancies, blurry text, or caveats noted")


class DocumentDossier(BaseModel):
    document_id: str
    document_title: str
    total_pages_processed: int
    sections: List[SectionExtractionResult] = Field(default_factory=list)
    reconciled_totals: Dict[str, Any] = Field(default_factory=dict, description="Cross-checked calculations (e.g. sum of line items matches total)")
    verification_passed: bool = Field(default=True)
    audit_notes: List[str] = Field(default_factory=list)
