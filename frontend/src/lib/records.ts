export type FieldType = "text" | "number" | "money" | "date" | "select" | "textarea";

export interface RecordField {
  key: string;
  label: string;
  type: FieldType;
  read?: string;
  options?: string[];
  wide?: boolean;
  hint?: string;
}

export interface RecordConfig {
  title: string;
  singular: string;
  description: string;
  fields: RecordField[];
}

const VERIFICATION = ["unverified", "verified", "disputed", "rejected"];

export const RECORD_CONFIGS: Record<string, RecordConfig> = {
  sales: {
    title: "Sales Register",
    singular: "Sale",
    description: "Sales and customer invoices extracted from evidence. An invoice is not proof that payment was received.",
    fields: [
      { key: "sale_date", label: "Sale date", type: "date", read: "date" },
      { key: "invoice_number", label: "Invoice number", type: "text" },
      { key: "customer_name", label: "Customer", type: "text" },
      { key: "product_text", label: "Product", type: "text", wide: true },
      { key: "model", label: "Model", type: "text" },
      { key: "variant", label: "Variant", type: "text" },
      { key: "quantity", label: "Quantity", type: "number" },
      { key: "unit_price", label: "Unit price", type: "money", read: "unit_price_minor" },
      { key: "discount", label: "Discount", type: "money", read: "discount_minor" },
      { key: "total", label: "Total", type: "money", read: "total_minor" },
      { key: "currency", label: "Currency", type: "text" },
      { key: "payment_status", label: "Payment status", type: "select", options: ["unknown", "unpaid", "partial", "paid", "refunded"] },
      { key: "verification_status", label: "Verification", type: "select", options: VERIFICATION },
      { key: "notes", label: "Reviewer notes", type: "textarea", wide: true },
    ],
  },
  purchases: {
    title: "Purchase Register",
    singular: "Purchase",
    description: "Purchases and supplier invoices. Extracted totals stay provisional until a human verifies them.",
    fields: [
      { key: "purchase_date", label: "Purchase date", type: "date", read: "date" },
      { key: "invoice_number", label: "Invoice number", type: "text" },
      { key: "supplier_name", label: "Supplier", type: "text" },
      { key: "product_text", label: "Product", type: "text", wide: true },
      { key: "model", label: "Model", type: "text" },
      { key: "quantity", label: "Quantity", type: "number" },
      { key: "unit_cost", label: "Unit cost", type: "money", read: "unit_cost_minor" },
      { key: "total", label: "Total", type: "money", read: "total_minor" },
      { key: "currency", label: "Currency", type: "text" },
      { key: "verification_status", label: "Verification", type: "select", options: VERIFICATION },
      { key: "notes", label: "Reviewer notes", type: "textarea", wide: true },
    ],
  },
  transactions: {
    title: "Transaction Ledger",
    singular: "Transaction",
    description: "Payments and transfers (bKash, Nagad, bank, cash). Direction is inferred conservatively and can be corrected.",
    fields: [
      { key: "txn_date", label: "Date", type: "date", read: "date" },
      { key: "txn_time", label: "Time", type: "text" },
      { key: "sender", label: "Sender", type: "text" },
      { key: "receiver", label: "Receiver", type: "text" },
      { key: "amount", label: "Amount", type: "money", read: "amount_minor" },
      { key: "currency", label: "Currency", type: "text" },
      { key: "method", label: "Method", type: "text" },
      { key: "reference_number", label: "Reference / TrxID", type: "text" },
      { key: "account_description", label: "Account", type: "text" },
      { key: "txn_status", label: "Status on receipt", type: "text" },
      { key: "direction", label: "Direction", type: "select", options: ["unknown", "in", "out"] },
      { key: "verification_status", label: "Verification", type: "select", options: VERIFICATION },
      { key: "notes", label: "Reviewer notes", type: "textarea", wide: true },
    ],
  },
  inventory: {
    title: "Inventory Master",
    singular: "Movement",
    description: "Stock movements and inventory evidence. Quantities are never auto-corrected.",
    fields: [
      { key: "product_text", label: "Product", type: "text", wide: true },
      { key: "brand", label: "Brand", type: "text" },
      { key: "model", label: "Model", type: "text" },
      { key: "variant", label: "Variant", type: "text" },
      { key: "color", label: "Colour", type: "text" },
      { key: "quantity", label: "Quantity", type: "number" },
      { key: "stock_location", label: "Location", type: "text" },
      { key: "movement_type", label: "Movement", type: "select", options: ["in", "out", "adjustment", "transfer"] },
      { key: "movement_date", label: "Date", type: "date", read: "date" },
      { key: "reference", label: "Reference", type: "text" },
      { key: "verification_status", label: "Verification", type: "select", options: VERIFICATION },
      { key: "notes", label: "Reviewer notes", type: "textarea", wide: true },
    ],
  },
  imei: {
    title: "IMEI Register",
    singular: "IMEI record",
    description: "Device identifiers. IMEIs are text, never numbers, and checksum failures are flagged rather than altered.",
    fields: [
      { key: "imei1", label: "IMEI 1", type: "text" },
      { key: "imei2", label: "IMEI 2", type: "text" },
      { key: "serial_number", label: "Serial number", type: "text" },
      { key: "product_model", label: "Device model", type: "text" },
      { key: "invoice_reference", label: "Invoice reference", type: "text" },
      { key: "stock_status", label: "Stock status", type: "text" },
      { key: "transaction_reference", label: "Transaction reference", type: "text" },
      { key: "verification_status", label: "Verification", type: "select", options: VERIFICATION },
      { key: "notes", label: "Reviewer notes", type: "textarea", wide: true },
    ],
  },
  customers: {
    title: "Customer Database",
    singular: "Customer",
    description: "Customers discovered in evidence, with ledger totals from verified and provisional records.",
    fields: [
      { key: "name", label: "Name", type: "text" },
      { key: "phone", label: "Phone", type: "text" },
      { key: "address", label: "Address", type: "text", wide: true },
      { key: "business_identifier", label: "Business ID", type: "text" },
      { key: "verification_status", label: "Verification", type: "select", options: VERIFICATION },
      { key: "notes", label: "Reviewer notes", type: "textarea", wide: true },
    ],
  },
  suppliers: {
    title: "Supplier Database",
    singular: "Supplier",
    description: "Suppliers and vendors discovered in purchases and invoices.",
    fields: [
      { key: "name", label: "Name", type: "text" },
      { key: "phone", label: "Phone", type: "text" },
      { key: "address", label: "Address", type: "text", wide: true },
      { key: "business_identifier", label: "Business ID", type: "text" },
      { key: "verification_status", label: "Verification", type: "select", options: VERIFICATION },
      { key: "notes", label: "Reviewer notes", type: "textarea", wide: true },
    ],
  },
  conversations: {
    title: "Conversation Records",
    singular: "Conversation",
    description: "Chat screenshots. Messages are transcribed; promises in chat are never counted as money received.",
    fields: [
      { key: "platform", label: "Platform", type: "select", options: ["unknown", "whatsapp", "messenger", "telegram", "wechat", "viber", "imo"] },
      { key: "verification_status", label: "Verification", type: "select", options: VERIFICATION },
      { key: "notes", label: "Reviewer notes", type: "textarea", wide: true },
    ],
  },
  products: {
    title: "Product Catalogue",
    singular: "Product",
    description: "Products detected in evidence with reference pricing.",
    fields: [
      { key: "name", label: "Name", type: "text" },
      { key: "brand", label: "Brand", type: "text" },
      { key: "model", label: "Model", type: "text" },
      { key: "variant", label: "Variant", type: "text" },
      { key: "color", label: "Colour", type: "text" },
      { key: "category", label: "Category", type: "text" },
      { key: "default_price", label: "Default price", type: "money", read: "default_price_minor" },
      { key: "currency", label: "Currency", type: "text" },
      { key: "verification_status", label: "Verification", type: "select", options: VERIFICATION },
    ],
  },
};

export function readValue(record: any, field: RecordField): any {
  const raw = record?.[field.read || field.key];
  if (raw === null || raw === undefined) return "";
  if (field.type === "money") return (raw / 100).toFixed(2);
  if (field.type === "date") return String(raw).slice(0, 10);
  return raw;
}
