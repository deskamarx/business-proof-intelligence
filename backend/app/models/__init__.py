"""Model registry.  Importing this module registers every table on Base."""
from app.models.evidence import EvidenceFile, ImportBatch, OCRBlock, OCRResult
from app.models.processing import AuditLog, CloudAIJob, ProcessingJob, ProcessingLog
from app.models.business import (
    BusinessEntity, Conversation, ConversationMessage, Customer, DocumentClassification,
    IMEIRecord, InventoryMovement, Product, Purchase, Sale, Supplier, Transaction,
)
from app.models.reference import (
    AppSetting, Discrepancy, EvidenceLink, ExportHistory, ReconciliationMatch,
    SchemaMigration, VerificationQueueItem,
)

__all__ = [
    "EvidenceFile", "ImportBatch", "OCRBlock", "OCRResult",
    "ProcessingJob", "ProcessingLog", "AuditLog", "CloudAIJob",
    "BusinessEntity", "Customer", "Supplier", "Product", "Sale", "Purchase",
    "Transaction", "InventoryMovement", "IMEIRecord", "Conversation",
    "ConversationMessage", "DocumentClassification",
    "EvidenceLink", "ReconciliationMatch", "Discrepancy", "VerificationQueueItem",
    "ExportHistory", "AppSetting", "SchemaMigration",
]
