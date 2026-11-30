"""Regex patterns for business fields, with English/Bengali/Chinese labels."""
from __future__ import annotations

import re

AMOUNT_LABEL = re.compile(
    r"(?:grand\s*total|total\s*amount|total|amount(?:\s*(?:paid|due))?|paid|due|balance|"
    r"subtotal|sub\s*total|মোট|সর্বমোট|টাকা|পরিমাণ|总计|合计|金额|付款|余额|小计|元)",
    re.IGNORECASE,
)

QUANTITY_LABEL = re.compile(
    r"(?:qty|quantity|pcs|pieces|units?|পরিমাণ|সংখ্যা|数量|件|台)\s*[:：=\-]?\s*(\d{1,4})",
    re.IGNORECASE,
)

INVOICE_NUMBER = re.compile(
    r"(?:invoice|inv|bill|receipt|voucher|challan|ইনভয়েস|চালান|发票|单据)"
    r"\s*(?:no\.?|number|#|নং|号|号码)?\s*[:：#\-]?\s*(?=[A-Za-z0-9\-/_]*\d)([A-Za-z0-9][A-Za-z0-9\-/_]{2,})",
    re.IGNORECASE,
)

REFERENCE_NUMBER = re.compile(
    r"(?:txn\s*id|trx\s*id|transaction\s*(?:id|no|number|ref)|reference|ref\s*no|"
    r"payment\s*id|অর্ডার\s*আইডি|লেনদেন\s*নম্বর|交易号|流水号|订单号)"
    r"\s*[:：#\-]?\s*([A-Za-z0-9][A-Za-z0-9\-_/.]{3,})",
    re.IGNORECASE,
)

IMEI_LABEL = re.compile(
    r"(?:imei\s*1|imei\s*2|imei|serial\s*(?:no|number)?|s/?n|সিরিয়াল|আইএমইআই|序列号|串号)"
    r"\s*[:：#\-]?\s*([0-9][0-9\s\-]{12,22}[0-9])",
    re.IGNORECASE,
)

PHONE = re.compile(
    r"(?:\+?88[\s-]?)?(?:01[3-9]\d{8}|\+?86[\s-]?1[3-9]\d{9}|(?:\+?\d{1,3}[\s-]?)?\d{8,12})"
)

EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")

CUSTOMER_LABEL = re.compile(
    r"(?:customer(?:\s*name)?|client|buyer|bill\s*to|sold\s*to|গ্রাহক|ক্রেতা|客户|买家)"
    r"\s*[:：\-]?\s*([^\n|]{2,80})",
    re.IGNORECASE,
)

SUPPLIER_LABEL = re.compile(
    r"(?:supplier(?:\s*name)?|vendor|seller|bill\s*from|purchased\s*from|"
    r"সরবরাহকারী|বিক্রেতা|供应商|卖家|商户)"
    r"\s*[:：\-]?\s*([^\n|]{2,80})",
    re.IGNORECASE,
)

SENDER_LABEL = re.compile(
    r"(?:sender|from|paid\s*by|sent\s*by|প্রেরক|থেকে|付款人|发送方)\s*[:：\-]?\s*([^\n|]{2,80})",
    re.IGNORECASE,
)
RECEIVER_LABEL = re.compile(
    r"(?:receiver|receiver\s*name|to|paid\s*to|received\s*by|প্রাপক|গ্রহীতা|收款人|接收方)"
    r"\s*[:：\-]?\s*([^\n|]{2,80})",
    re.IGNORECASE,
)

PRODUCT_PATTERNS = [
    re.compile(r"\b(iPhone\s*(?:\d{1,2}|SE|XR|XS|X|11|12|13|14|15|16|17)(?:\s*(?:Pro|Max|Plus|Mini|Ultra))?)", re.I),
    re.compile(r"\b(Galaxy\s*[A-Z]\d{1,3}(?:\s*(?:Ultra|Plus|FE|Lite))?)", re.I),
    re.compile(r"\b(Redmi\s*(?:Note\s*)?\d{1,3}(?:\s*(?:Pro|Plus|Max))?)", re.I),
    re.compile(r"\b(Realme\s*[A-Za-z0-9]{1,10}(?:\s*(?:Pro|Plus))?)", re.I),
    re.compile(r"\b(Oppo\s*[A-Za-z0-9]{1,10}(?:\s*(?:Pro|Plus))?)", re.I),
    re.compile(r"\b(Vivo\s*[A-Za-z0-9]{1,10}(?:\s*(?:Pro|Plus))?)", re.I),
    re.compile(r"\b(OnePlus\s*[A-Za-z0-9]{1,10}(?:\s*(?:Pro|Nord))?)", re.I),
    re.compile(r"\b(Nokia\s*[A-Za-z0-9.\-]{1,12})", re.I),
    re.compile(r"\b(Tecno\s*[A-Za-z0-9]{1,12})", re.I),
    re.compile(r"\b(Infinix\s*[A-Za-z0-9]{1,12})", re.I),
    re.compile(r"\b(Walton\s*[A-Za-z0-9]{1,12})", re.I),
    re.compile(r"\b(Samsung\s*[A-Za-z0-9]{1,12})", re.I),
    re.compile(r"\b(华为|Huawei)\s*[A-Za-z0-9]{0,12}", re.I),
    re.compile(r"\b(小米|Xiaomi)\s*[A-Za-z0-9]{0,12}", re.I),
]

TRANSACTION_STATUS = re.compile(
    r"\b(success(?:ful)?|completed|failed|pending|declined|cancelled|canceled|refunded|"
    r"সফল|ব্যর্থ|অপেক্ষমাণ|成功|失败|处理中)\b",
    re.IGNORECASE,
)

MFS_METHODS = re.compile(r"\b(bkash|b-kash|nagad|rocket|upay|m-cash|mcash|tap|cellfin)\b", re.I)
BANK_METHODS = re.compile(
    r"\b(bank|bkash\s*bank|dbbl|brac|city\s*bank|islami\s*bank|dutch-bangla|"
    r"sonali|agrani|janata|rupali|pubali|ucb|prime\s*bank|transfer|neft|rtgs|swift)\b",
    re.I,
)

STOCK_WORDS = re.compile(
    r"\b(stock|inventory|opening\s*stock|closing\s*stock|stock\s*in|stock\s*out|"
    r"warehouse|godown|branch\s*transfer|stock\s*transfer|স্টক|গুদাম|মজুদ|库存|仓库|调拨)\b",
    re.I,
)

CONVERSATION_WORDS = re.compile(
    r"\b(whatsapp|messenger|telegram|wechat|viber|imo|typing\.{0,3}|online|last\s*seen|"
    r"hoy|আজ|কাল|ভাই|bhai|dada|আপনি| আপনি|微信|你好|在吗)\b",
    re.I,
)

REFUND_WORDS = re.compile(r"\b(refund|refunded|return|returned|exchange|ফেরত|রিফান্ড|退货|退款)\b", re.I)
DISPUTE_WORDS = re.compile(r"\b(dispute|complain|complaint|wrong|missing|damaged|broken|অভিযোগ|ভুল|নষ্ট|投诉|错误|损坏)\b", re.I)
