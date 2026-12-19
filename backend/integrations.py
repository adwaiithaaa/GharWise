"""AWS S3, Open-Source Bill OCR (pypdf + Tesseract), SNS, Gmail OAuth & WhatsApp Business Webhook helpers."""

import io
import os
import re
import shutil
import uuid
import zlib
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

ALLOWED_BILL_CONTENT_TYPES: Dict[str, str] = {
    "application/pdf": ".pdf",
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/tiff": ".tif",
}

EXTENSION_TO_CONTENT_TYPE: Dict[str, str] = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
}

MAX_BILL_FILE_BYTES = 15 * 1024 * 1024

_MONTH_MAP = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}

_KNOWN_PROVIDERS = [
    ("Tata Power", "Electricity"),
    ("Adani Electricity", "Electricity"),
    ("BESCOM", "Electricity"),
    ("MSEDCL", "Electricity"),
    ("BSES", "Electricity"),
    ("Reliance Energy", "Electricity"),
    ("TANGEDCO", "Electricity"),
    ("DEWA", "Electricity"),
    ("JioFiber", "Internet"),
    ("Jio Fiber", "Internet"),
    ("Airtel", "Internet"),
    ("ACT Fibernet", "Internet"),
    ("BSNL", "Internet"),
    ("Hathway", "Internet"),
    ("Spectra", "Internet"),
    ("BMC", "Water"),
    ("Jal Board", "Water"),
    ("BWSSB", "Water"),
    ("Mahanagar Gas", "Utilities"),
    ("Indraprastha Gas", "Utilities"),
    ("IGL", "Utilities"),
    ("Adani Gas", "Utilities"),
]


class BillIntegrationError(Exception):
    """Explicit error for AWS S3 / Textract / validation failures (no silent demo fallback)."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


class BillProcessingPendingError(Exception):
    """Raised when an async Textract PDF job has not yet completed within the sync poll window."""

    def __init__(self, job_id: str, job_type: str):
        super().__init__("Document text extraction is still in progress.")
        self.job_id = job_id
        self.job_type = job_type


def sanitize_bill_filename(filename: str) -> str:
    base = os.path.basename((filename or "").strip())
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._")
    return cleaned[:100] or "document.pdf"


def resolve_bill_content_type(filename: str, content_type: Optional[str]) -> str:
    ct = (content_type or "").strip().lower().split(";")[0].strip()
    ext = os.path.splitext((filename or "").strip().lower())[1]
    if ct in ALLOWED_BILL_CONTENT_TYPES:
        return "image/jpeg" if ct == "image/jpg" else ct
    if ext in EXTENSION_TO_CONTENT_TYPE:
        return EXTENSION_TO_CONTENT_TYPE[ext]
    raise BillIntegrationError(
        "Unsupported document type. Upload a PDF, PNG, JPEG, or TIFF bill.",
        status_code=400,
    )


def build_bill_s3_key(household_id: str, bill_id: str, filename: str) -> str:
    safe_name = sanitize_bill_filename(filename)
    return f"households/{household_id}/bills/{bill_id}/{safe_name}"


def assert_household_bill_s3_key(household_id: str, s3_key: str) -> str:
    key = (s3_key or "").strip().lstrip("/")
    expected_prefix = f"households/{household_id}/bills/"
    if not key or ".." in key.split("/") or not key.startswith(expected_prefix):
        raise BillIntegrationError(
            "Access denied: document S3 key does not belong to this household.",
            status_code=403,
        )
    return key


def _get_s3_client(config: Any, s3_client: Any = None):
    if s3_client is not None:
        return s3_client
    import boto3  # type: ignore
    from botocore.config import Config  # type: ignore

    region = (getattr(config, "aws_region", None) or "ap-south-1").strip() or "ap-south-1"
    # Force SigV4 + virtual-hosted regional endpoint so browsers never hit a
    # 307 Temporary Redirect on the global s3.amazonaws.com host (which breaks CORS).
    return boto3.client(
        "s3",
        region_name=region,
        endpoint_url=f"https://s3.{region}.amazonaws.com",
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "virtual"},
        ),
    )


def _require_s3_configured(config: Any) -> None:
    if not getattr(config, "is_aws_enabled", False):
        raise BillIntegrationError(
            "AWS mode is not enabled on the backend.",
            status_code=503,
        )
    if not getattr(config, "s3_bucket", ""):
        raise BillIntegrationError(
            "S3 document bucket (S3_DOCUMENTS_BUCKET) is not configured.",
            status_code=503,
        )


def create_bill_presigned_upload(
    household_id: str,
    filename: str,
    content_type: Optional[str],
    config: Any,
    file_size: Optional[int] = None,
    bill_id: Optional[str] = None,
    s3_client: Any = None,
) -> Dict[str, Any]:
    """Generate a short-lived S3 presigned PUT URL scoped strictly to the household prefix."""
    _require_s3_configured(config)
    resolved_ct = resolve_bill_content_type(filename, content_type)
    if file_size is not None:
        if file_size <= 0:
            raise BillIntegrationError("Uploaded file cannot be empty.", status_code=400)
        if file_size > MAX_BILL_FILE_BYTES:
            raise BillIntegrationError(
                f"File exceeds maximum allowed size ({MAX_BILL_FILE_BYTES // (1024 * 1024)} MB).",
                status_code=400,
            )

    resolved_bill_id = bill_id or f"bil-{uuid.uuid4().hex[:8]}"
    s3_key = build_bill_s3_key(household_id, resolved_bill_id, filename)
    client = _get_s3_client(config, s3_client)
    try:
        upload_url = client.generate_presigned_url(
            "put_object",
            Params={
                "Bucket": config.s3_bucket,
                "Key": s3_key,
                "ContentType": resolved_ct,
            },
            ExpiresIn=300,
        )
    except Exception as exc:
        raise BillIntegrationError(
            f"Failed to generate S3 presigned upload URL: {exc}",
            status_code=502,
        )

    return {
        "billId": resolved_bill_id,
        "uploadUrl": upload_url,
        "s3Key": s3_key,
        "contentType": resolved_ct,
        "expiresIn": 300,
    }


def verify_s3_bill_object(
    household_id: str,
    s3_key: str,
    config: Any,
    s3_client: Any = None,
) -> Dict[str, Any]:
    """Verify the uploaded document exists in S3 under the household's prefix and is non-empty."""
    _require_s3_configured(config)
    scoped_key = assert_household_bill_s3_key(household_id, s3_key)
    client = _get_s3_client(config, s3_client)
    try:
        head = client.head_object(Bucket=config.s3_bucket, Key=scoped_key)
    except Exception as exc:
        msg = str(exc)
        if "404" in msg or "NoSuchKey" in msg or "NotFound" in msg:
            raise BillIntegrationError(
                "Uploaded document was not found in S3. Please upload the file before processing.",
                status_code=404,
            )
        raise BillIntegrationError(
            f"Unable to verify S3 document object: {exc}",
            status_code=502,
        )

    size = int(head.get("ContentLength") or 0)
    if size <= 0:
        raise BillIntegrationError("Uploaded S3 document is empty.", status_code=400)

    return {
        "s3Key": scoped_key,
        "contentLength": size,
        "contentType": (head.get("ContentType") or "").split(";")[0].strip().lower(),
        "eTag": str(head.get("ETag") or "").strip('"'),
    }


def create_bill_presigned_download(
    household_id: str,
    s3_key: str,
    config: Any,
    s3_client: Any = None,
) -> Dict[str, Any]:
    """Verify ownership & existence in S3, then generate a short-lived GET presigned URL."""
    verified = verify_s3_bill_object(household_id, s3_key, config, s3_client=s3_client)
    client = _get_s3_client(config, s3_client)
    try:
        download_url = client.generate_presigned_url(
            "get_object",
            Params={"Bucket": config.s3_bucket, "Key": verified["s3Key"]},
            ExpiresIn=300,
        )
    except Exception as exc:
        raise BillIntegrationError(
            f"Failed to generate document download URL: {exc}",
            status_code=502,
        )
    return {"downloadUrl": download_url, "s3Key": verified["s3Key"], "expiresIn": 300}


def delete_s3_bill_object(
    household_id: str,
    s3_key: str,
    config: Any,
    s3_client: Any = None,
) -> None:
    if not getattr(config, "is_aws_enabled", False) or not getattr(config, "s3_bucket", ""):
        return
    if not s3_key or not s3_key.startswith(f"households/{household_id}/bills/"):
        return
    client = _get_s3_client(config, s3_client)
    try:
        client.delete_object(Bucket=config.s3_bucket, Key=s3_key)
    except Exception:
        pass


def _normalize_bill_date(raw: str) -> Optional[str]:
    text = (raw or "").strip()
    if not text:
        return None

    iso = re.search(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b", text)
    if iso:
        try:
            dt = datetime(int(iso.group(1)), int(iso.group(2)), int(iso.group(3)))
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            pass

    dmy = re.search(r"\b(\d{1,2})[/-](\d{1,2})[/-](20\d{2}|\d{2})\b", text)
    if dmy:
        a, b, y_raw = int(dmy.group(1)), int(dmy.group(2)), dmy.group(3)
        y = int(y_raw) if len(y_raw) == 4 else 2000 + int(y_raw)
        day, month = (b, a) if b > 12 and a <= 12 else (a, b)
        try:
            return datetime(y, month, day).strftime("%Y-%m-%d")
        except ValueError:
            pass

    d_mon = re.search(
        r"\b(\d{1,2})(?:st|nd|rd|th)?[\s,-]+(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)[,\s-]+(20\d{2})\b",
        text,
        re.IGNORECASE,
    )
    if d_mon:
        try:
            return datetime(
                int(d_mon.group(3)), _MONTH_MAP[d_mon.group(2).lower()], int(d_mon.group(1))
            ).strftime("%Y-%m-%d")
        except ValueError:
            pass

    mon_d = re.search(
        r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s*(20\d{2}))\b",
        text,
        re.IGNORECASE,
    )
    if mon_d:
        try:
            return datetime(
                int(mon_d.group(3)), _MONTH_MAP[mon_d.group(1).lower()], int(mon_d.group(2))
            ).strftime("%Y-%m-%d")
        except ValueError:
            pass

    return None


def _parse_amount_value(raw: str) -> Optional[float]:
    if not raw:
        return None
    cleaned = raw.replace(",", "")
    m = re.search(r"(\d+(?:\.\d{1,2})?)", cleaned)
    if not m:
        return None
    try:
        val = float(m.group(1))
        return round(val, 2) if val > 0 else None
    except ValueError:
        return None


def _classify_bill_category(text: str, provider: str = "") -> str:
    combined = f"{provider} {text}".lower()
    for pname, cat in _KNOWN_PROVIDERS:
        if pname.lower() in combined:
            return cat
    if any(k in combined for k in ("electric", "power", "kwh", "watt", "energy")):
        return "Electricity"
    if any(k in combined for k in ("internet", "broadband", "fiber", "wifi", "mbps", "gbps")):
        return "Internet"
    if any(k in combined for k in ("sewer", "wastewater", "waste water", "effluent", "drainage")):
        return "Utilities"
    if any(k in combined for k in ("water", "municipal water")):
        return "Water"
    if any(k in combined for k in ("school", "tuition", "college", "university", "fee")):
        return "Education"
    if any(k in combined for k in ("rent", "maintenance", "housing", "society", "hoa")):
        return "Housing"
    return "Utilities"


_MONTH_NAME = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?"
    r"|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)

_NUMERIC_DATE_RE = re.compile(r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b")
_MONTH_DATE_RE = re.compile(
    rf"\b\d{{1,2}}(?:st|nd|rd|th)?[\s,-]+{_MONTH_NAME}[\s,-]+\d{{2,4}}\b"
    rf"|\b{_MONTH_NAME}\s+\d{{1,2}}(?:st|nd|rd|th)?(?:,?\s*\d{{2,4}})?\b",
    re.IGNORECASE,
)

_CURRENCY_PATTERNS: List[Tuple[str, str]] = [
    ("INR", r"(?:₹|\brs\.?\b|\binr\b)"),
    ("USD", r"(?:\$(?=[ \t]*\d)|\busd\b)"),
    ("EUR", r"(?:€|\beur\b)"),
    ("GBP", r"(?:£|\bgbp\b)"),
    ("AED", r"\baed\b"),
]

# Ordered most-specific-first so "TOTAL AMOUNT DUE BY <date> <amount>" wins over bare "total".
_AMOUNT_LABEL_RES = [
    r"total\s+amount\s+due(?:\s+by)?",
    r"amount\s+due(?:\s+by)?",
    r"balance\s+due",
    r"total\s+due",
    r"net\s+(?:amount\s+)?payable",
    r"total\s+amount\s+payable",
    r"amount\s+payable",
    r"total\s+current\s+charges",
    r"current\s+charges",
    r"grand\s+total",
    r"total\s+amount",
    r"\btotal\b",
]

_DUE_DATE_LABEL_RES = [
    r"total\s+amount\s+due\s+by",
    r"amount\s+due\s+by",
    r"payment\s+due\s+date",
    r"payment\s+due",
    r"due\s*date",
    r"please\s+pay\s+by",
    r"pay\s*by",
    r"remit\s+by",
    r"last\s+date\s+of\s+payment",
    r"payment\s+deadline",
]

_BILL_DATE_LABEL_RES = [
    r"invoice\s+receipt\s+date",
    r"billing\s*date",
    r"bill\s*date",
    r"invoice\s*date",
    r"statement\s*date",
    r"date\s+of\s+issue",
    r"issue\s*date",
    r"receipt\s*date",
]

_PROVIDER_LABEL_RE = re.compile(
    r"(?:service\s+provider|provider\s+name|provider|district\s+name|utility\s+(?:provider|name|district)"
    r"|company\s+name|bill\s+from|issued\s+by|vendor\s+name|supplier\s+name)"
    r"\s*[:\-]?\s*([^\n]{2,80})",
    re.IGNORECASE,
)

_LABEL_LINE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9 /&()'.,#-]{0,48}:\s*$")
_SERVICE_PERIOD_RE = re.compile(
    r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\s*(?:to|through|-)\s*\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b",
    re.IGNORECASE,
)

_ORG_HINT_RE = re.compile(
    r"\b(?:district|authority|corporation|corp\.?|inc\.?|llc|ltd\.?|company|co\.|utilities|utility"
    r"|department|dept\.?|board|ministry|municipal(?:ity)?|services|energy|power|water|sewer"
    r"|wastewater|broadband|fiber|gas|electric|telephone|communications|group|holdings"
    r"|enterprises|labs?|studios?)\b",
    re.IGNORECASE,
)

_PROVIDER_DENY_SUBSTR = (
    "p.o. box", "po box", "statement", "invoice", "receipt", "account", "customer",
    "service address", "service period", "billing date", "due date", "current charges",
    "bill summary", "special message", "payment options", "amount due", "amount enclosed",
    "please take note", "please return", "make check", "page ", "tax id", "federal",
    "www.", "http", "@", "autopay", "selfpay", "fax", "email", "phone",
)

_PROVIDER_REJECT_CHARS_RE = re.compile(r"[*#{}<>|~^`_;=]")
_STREET_ADDRESS_RE = re.compile(
    r"\b\d{1,6}\s+[\w.'-]+\s+(?:street|st\.?|avenue|ave\.?|road|rd\.?|lane|ln\.?|drive|dr\.?"
    r"|boulevard|blvd\.?|way|court|ct\.?|place|pl\.?|highway|hwy|suite|ste\.?|floor|fl\.?)\b",
    re.IGNORECASE,
)
_PHONE_RE = re.compile(r"\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}")
_ZIP_RE = re.compile(r"\b[A-Z]{2}\s+\d{5}(?:-\d{4})?\b")


def _detect_bill_currency(text: str) -> Optional[str]:
    """Detect an explicit currency marker; returns None when the document does not specify one."""
    for code, pattern in _CURRENCY_PATTERNS:
        if re.search(pattern, text, re.IGNORECASE):
            return code
    return None


def _amount_from_segment(segment: str) -> Optional[float]:
    """Extract the last non-date number from a short text segment (dates are stripped first)."""
    cleaned = _MONTH_DATE_RE.sub(" ", _NUMERIC_DATE_RE.sub(" ", segment or ""))
    values = []
    for m in re.finditer(r"\d[\d,]*(?:\.\d{1,2})?", cleaned):
        val = _parse_amount_value(m.group(0))
        if val is not None:
            values.append(val)
    return values[-1] if values else None


def _extract_labeled_amount(text: str) -> Optional[float]:
    """Find the amount following explicit bill labels, in priority order."""
    for label in _AMOUNT_LABEL_RES:
        for m in re.finditer(label + r"\s*[:\-]?\s*([^\n]{0,60})", text, re.IGNORECASE):
            amount = _amount_from_segment(m.group(1))
            if amount is not None:
                return amount
    return None


def _extract_labeled_date(text: str, label_res: List[str]) -> Optional[str]:
    """Find the first parseable date that follows an explicit label on the same line."""
    for label in label_res:
        for m in re.finditer(label + r"\s*[:\-]?\s*([^\n]{0,45})", text, re.IGNORECASE):
            parsed = _normalize_bill_date(m.group(1))
            if parsed:
                return parsed
    return None


def _is_label_line(line: str) -> bool:
    return bool(_LABEL_LINE_RE.match(line.strip()))


def _extract_label_value_tables(lines: List[str]) -> Dict[str, str]:
    """
    Pair columnar label/value blocks (e.g. 'DUE DATE:' label lines followed by
    positional value lines) so table-style bills resolve the correct field value.
    """
    tables: Dict[str, str] = {}
    i, n = 0, len(lines)
    while i < n:
        if not _is_label_line(lines[i]):
            i += 1
            continue
        j = i
        labels: List[str] = []
        while j < n and _is_label_line(lines[j]):
            labels.append(re.sub(r"\s+", " ", lines[j].strip().rstrip(":")).strip().upper())
            j += 1
        values: List[str] = []
        k = j
        while k < n and lines[k].strip() and not _is_label_line(lines[k]) and len(values) < len(labels):
            values.append(lines[k].strip())
            k += 1
        if len(labels) >= 2 and len(values) >= len(labels):
            for label, value in zip(labels, values):
                tables.setdefault(label, value)
        i = k if values else j
    return tables


def _is_plausible_provider_line(clean: str) -> bool:
    if not (3 <= len(clean) <= 65):
        return False
    if clean.endswith(":") or _PROVIDER_REJECT_CHARS_RE.search(clean):
        return False
    if not re.search(r"[A-Za-z]{3,}", clean):
        return False
    low = clean.lower()
    if any(skip in low for skip in _PROVIDER_DENY_SUBSTR):
        return False
    if (
        re.match(r"^[\d\s:/.(),+*-]+$", clean)
        or _STREET_ADDRESS_RE.search(clean)
        or _PHONE_RE.search(clean)
        or _ZIP_RE.search(clean)
        or re.search(r"\d[\d,]*\.\d{2}\b", clean)
        or (re.search(r"\b\d{3,}\b", clean) and clean.count(" ") > 4)
    ):
        return False
    return True


def _is_name_like(clean: str) -> bool:
    """Provider names are short, comma-free, capitalized token sequences — not sentences or addresses."""
    if "," in clean:
        return False
    words = clean.split()
    if not (1 <= len(words) <= 8):
        return False
    return clean[0].isupper()


def _extract_provider_from_lines(lines: List[str], filename: str) -> str:
    combined = "\n".join(lines)
    for pname, _ in _KNOWN_PROVIDERS:
        if pname.lower() in combined.lower():
            return pname

    # 1. Explicit contextual labels (PROVIDER, DISTRICT NAME, VENDOR NAME, ...).
    for m in _PROVIDER_LABEL_RE.finditer(combined):
        candidate = m.group(1).splitlines()[0].strip(" .:-")
        if _is_plausible_provider_line(candidate) and _is_name_like(candidate):
            return candidate

    # 2. Organization-name lines anywhere in the document (not just the header block),
    #    preferring lines with institutional keywords over the mailing address block.
    fallback = ""
    for line in lines:
        clean = line.strip()
        if not (_is_plausible_provider_line(clean) and _is_name_like(clean)):
            continue
        if _ORG_HINT_RE.search(clean):
            return clean
        if not fallback:
            fallback = clean
    if fallback:
        return fallback

    stem = os.path.splitext(os.path.basename(filename))[0].replace("-", " ").replace("_", " ").strip()
    return stem.title() if stem else "Utility Provider"


def parse_textract_expense_and_text(
    expense_docs: List[Dict[str, Any]],
    text_lines: List[str],
    filename: str = "",
) -> Dict[str, Any]:
    """
    Parse structured Amazon Textract AnalyzeExpense summary fields plus OCR text lines
    into canonical bill metadata: amount, dueDate, billingDate, provider, billType.
    """
    summary_map: Dict[str, str] = {}
    all_lines = list(text_lines)

    for doc in expense_docs:
        for field in doc.get("SummaryFields", []) or []:
            ftype = ((field.get("Type") or {}).get("Text") or "").upper().strip()
            val = ((field.get("ValueDetection") or {}).get("Text") or "").strip()
            lbl = ((field.get("LabelDetection") or {}).get("Text") or "").strip()
            if val:
                all_lines.append(f"{lbl}: {val}" if lbl else val)
            if ftype and val and ftype not in summary_map:
                summary_map[ftype] = val

    amount: Optional[float] = None
    for key in ("AMOUNT_DUE", "TOTAL", "NET_AMOUNT", "BALANCE_DUE", "SUBTOTAL"):
        if key in summary_map:
            amount = _parse_amount_value(summary_map[key])
            if amount is not None:
                break

    full_text = "\n".join(all_lines)
    if amount is None:
        amount = _extract_labeled_amount(full_text)

    if amount is None:
        currency_matches = re.findall(
            r"(?:₹|rs\.?|inr|\$|usd)\s*(\d[\d,]*(?:\.\d{1,2})?)",
            full_text,
            re.IGNORECASE,
        )
        parsed_nums = [v for v in (_parse_amount_value(c) for c in currency_matches) if v is not None]
        if parsed_nums:
            amount = max(parsed_nums)

    tables = _extract_label_value_tables(all_lines)

    due_date: Optional[str] = None
    for key in ("DUE_DATE", "PAYMENT_DUE_DATE"):
        if key in summary_map:
            due_date = _normalize_bill_date(summary_map[key])
            if due_date:
                break

    if not due_date:
        due_date = _extract_labeled_date(full_text, _DUE_DATE_LABEL_RES)

    if not due_date:
        for table_key in ("DUE DATE", "PAYMENT DUE DATE", "PAYMENT DUE", "PAY BY", "DUE"):
            if tables.get(table_key):
                due_date = _normalize_bill_date(tables[table_key])
                if due_date:
                    break

    billing_date: Optional[str] = None
    for key in ("INVOICE_RECEIPT_DATE", "BILL_DATE", "STATEMENT_DATE", "ORDER_DATE"):
        if key in summary_map:
            billing_date = _normalize_bill_date(summary_map[key])
            if billing_date:
                break

    if not billing_date:
        billing_date = _extract_labeled_date(full_text, _BILL_DATE_LABEL_RES)

    if not billing_date:
        for table_key in ("BILLING DATE", "BILL DATE", "INVOICE DATE", "STATEMENT DATE", "DATE OF ISSUE", "ISSUE DATE"):
            if tables.get(table_key):
                billing_date = _normalize_bill_date(tables[table_key])
                if billing_date:
                    break

    if not due_date:
        for line in all_lines:
            if _SERVICE_PERIOD_RE.search(line):
                continue
            candidate = _normalize_bill_date(line)
            if candidate and candidate != billing_date:
                due_date = candidate
                break

    provider = ""
    for key in ("VENDOR_NAME", "VENDOR", "SUPPLIER_NAME", "NAME"):
        if summary_map.get(key):
            provider = summary_map[key].splitlines()[0].strip()
            break
    if not provider:
        for table_key in ("PROVIDER", "DISTRICT NAME", "UTILITY NAME", "COMPANY NAME", "VENDOR NAME", "BILL FROM"):
            if tables.get(table_key):
                provider = tables[table_key].splitlines()[0].strip()
                break
    if not provider:
        provider = _extract_provider_from_lines(all_lines, filename)

    bill_type = _classify_bill_category(f"{filename}\n{full_text}", provider=provider)

    return {
        "amount": amount,
        "dueDate": due_date,
        "billingDate": billing_date,
        "provider": provider,
        "billType": bill_type,
        "currency": _detect_bill_currency(full_text),
        "extractedLinesCount": len(all_lines),
    }


def parse_bill_ocr_text(text_lines: List[str], filename: str = "") -> Dict[str, Any]:
    """Parse extracted PDF/OCR text lines into canonical bill metadata."""
    return parse_textract_expense_and_text([], text_lines, filename=filename)


def _resolve_tesseract_cmd() -> Optional[str]:
    configured = (os.getenv("TESSERACT_CMD") or "").strip()
    if configured and os.path.exists(configured):
        return configured
    found = shutil.which("tesseract")
    if found:
        return found
    for candidate in ("/opt/bin/tesseract", "/usr/bin/tesseract"):
        if os.path.exists(candidate):
            return candidate
    return None


def _unescape_pdf_literal(raw: bytes) -> str:
    out = bytearray()
    i = 0
    n = len(raw)
    while i < n:
        b = raw[i]
        if b == 92 and i + 1 < n:  # backslash escape
            nxt = raw[i + 1]
            if nxt == ord("n"):
                out.append(10)
                i += 2
                continue
            if nxt == ord("r"):
                out.append(13)
                i += 2
                continue
            if nxt == ord("t"):
                out.append(9)
                i += 2
                continue
            if nxt in (40, 41, 92):  # (, ), \
                out.append(nxt)
                i += 2
                continue
            if 48 <= nxt <= 55:  # octal \ddd
                oct_digits = bytes([nxt])
                j = i + 2
                while j < min(n, i + 4) and 48 <= raw[j] <= 55:
                    oct_digits += bytes([raw[j]])
                    j += 1
                out.append(int(oct_digits, 8) & 0xFF)
                i = j
                continue
        out.append(b)
        i += 1
    if out.startswith(b"\xfe\xff"):
        return out[2:].decode("utf-16-be", errors="ignore")
    return out.decode("utf-8", errors="ignore")


def _extract_pdf_text_operators_fallback(pdf_bytes: bytes) -> List[str]:
    """
    Lightweight pure-stdlib PDF text-stream reader used only if `pypdf` is not installed.
    Decompresses FlateDecode streams and extracts string literals passed to Tj/TJ operators.
    """
    streams: List[bytes] = []
    for match in re.finditer(rb"stream\r?\n(.*?)\r?\n?endstream", pdf_bytes, re.DOTALL):
        chunk = match.group(1)
        try:
            streams.append(zlib.decompress(chunk))
        except Exception:
            streams.append(chunk)

    lines: List[str] = []
    literal_re = re.compile(rb"\(((?:\\.|[^\\()])*)\)")
    for content in streams:
        if b"BT" not in content and b"Tj" not in content and b"TJ" not in content:
            continue
        for raw_line in content.splitlines():
            parts = [_unescape_pdf_literal(m.group(1)) for m in literal_re.finditer(raw_line)]
            joined = "".join(parts).strip()
            if joined:
                lines.append(joined)
    return lines


def _extract_pdf_embedded_text(
    pdf_bytes: bytes,
    pdf_reader_cls: Any = None,
) -> Tuple[List[str], str]:
    """Extract embedded text from digital PDFs via pypdf (with stdlib stream fallback)."""
    reader_cls = pdf_reader_cls
    engine = "pypdf"
    if reader_cls is None:
        try:
            from pypdf import PdfReader  # type: ignore

            reader_cls = PdfReader
        except ImportError:
            reader_cls = None

    if reader_cls is not None:
        try:
            reader = reader_cls(io.BytesIO(pdf_bytes))
            lines: List[str] = []
            for page in getattr(reader, "pages", []) or []:
                text = page.extract_text() or ""
                for ln in text.splitlines():
                    clean = ln.strip()
                    if clean:
                        lines.append(clean)
            return lines, engine
        except Exception:
            return [], engine

    return _extract_pdf_text_operators_fallback(pdf_bytes), "pdf-stream"


def _extract_pdf_images_for_ocr(pdf_bytes: bytes) -> List[Any]:
    """
    Render scanned PDF pages (or extract embedded page raster images) into PIL Images
    for Tesseract OCR. Tries pdf2image (Poppler), then pypdfium2, then pypdf page images.
    """
    try:
        from pdf2image import convert_from_bytes  # type: ignore

        poppler_path = (os.getenv("POPPLER_PATH") or "").strip() or (
            "/opt/bin" if os.path.exists("/opt/bin/pdftoppm") else None
        )
        kwargs: Dict[str, Any] = {"dpi": 200}
        if poppler_path:
            kwargs["poppler_path"] = poppler_path
        images = convert_from_bytes(pdf_bytes, **kwargs)
        if images:
            return list(images)
    except Exception:
        pass

    try:
        import pypdfium2 as pdfium  # type: ignore

        doc = pdfium.PdfDocument(pdf_bytes)
        images = [page.render(scale=2.0).to_pil() for page in doc]
        if images:
            return images
    except Exception:
        pass

    try:
        from pypdf import PdfReader  # type: ignore
        from PIL import Image  # type: ignore

        reader = PdfReader(io.BytesIO(pdf_bytes))
        extracted: List[Any] = []
        for page in reader.pages:
            for img_file in getattr(page, "images", []) or []:
                data = getattr(img_file, "data", None)
                if data:
                    extracted.append(Image.open(io.BytesIO(data)))
        return extracted
    except Exception:
        return []


def _run_tesseract_ocr_on_images(
    images: List[Any],
    ocr_runner: Optional[Callable[[Any], str]] = None,
) -> List[str]:
    """Run Tesseract OCR on one or more PIL images, returning non-empty text lines."""
    if not images:
        return []

    if ocr_runner is None:
        try:
            import pytesseract  # type: ignore
        except ImportError as exc:
            raise BillIntegrationError(
                "Tesseract OCR Python wrapper (pytesseract) is not installed in the backend runtime.",
                status_code=503,
            ) from exc

        cmd = _resolve_tesseract_cmd()
        if not cmd:
            raise BillIntegrationError(
                "Tesseract OCR binary is not installed in the runtime (attach a Tesseract Lambda Layer or container image, or upload a digital text PDF).",
                status_code=503,
            )
        pytesseract.pytesseract.tesseract_cmd = cmd
        if not os.getenv("TESSDATA_PREFIX") and os.path.isdir("/opt/share/tessdata"):
            os.environ["TESSDATA_PREFIX"] = "/opt/share/tessdata"

        def _default_runner(img: Any) -> str:
            return pytesseract.image_to_string(img)

        active_runner: Callable[[Any], str] = _default_runner
    else:
        active_runner = ocr_runner

    lines: List[str] = []
    for image in images:
        try:
            raw_text = active_runner(image) or ""
        except BillIntegrationError:
            raise
        except Exception as exc:
            err_name = type(exc).__name__
            if "TesseractNotFound" in err_name or isinstance(exc, FileNotFoundError):
                raise BillIntegrationError(
                    "Tesseract OCR binary could not be executed in the runtime (attach a Tesseract Lambda Layer or container image).",
                    status_code=503,
                ) from exc
            raise BillIntegrationError(
                f"Local OCR failed to process the uploaded document: {exc}",
                status_code=502,
            ) from exc

        for ln in raw_text.splitlines():
            clean = ln.strip()
            if clean:
                lines.append(clean)
    return lines


def extract_bill_from_s3_ocr(
    household_id: str,
    s3_key: str,
    filename: str,
    config: Any,
    content_type: Optional[str] = None,
    s3_client: Any = None,
    pdf_reader_cls: Any = None,
    ocr_runner: Optional[Callable[[Any], str]] = None,
) -> Dict[str, Any]:
    """
    Verify the uploaded document exists in S3 under the household prefix, download
    the actual object bytes, and extract bill metadata using open-source PDF/OCR
    extraction (pypdf for digital PDFs, Tesseract OCR via pytesseract for images
    and scanned PDFs). Never falls back to demo text in AWS mode.
    """
    verified = verify_s3_bill_object(household_id, s3_key, config, s3_client=s3_client)
    resolved_ct = verified["contentType"] or resolve_bill_content_type(filename, content_type)
    client = _get_s3_client(config, s3_client)
    bucket = config.s3_bucket
    scoped_key = verified["s3Key"]

    try:
        s3_obj = client.get_object(Bucket=bucket, Key=scoped_key)
        raw_bytes = s3_obj["Body"].read()
    except BillIntegrationError:
        raise
    except Exception as exc:
        raise BillIntegrationError(
            f"Unable to download uploaded document from S3: {exc}",
            status_code=502,
        ) from exc

    if not raw_bytes:
        raise BillIntegrationError("Uploaded S3 document is empty.", status_code=400)

    text_lines: List[str] = []
    used_methods: List[str] = []

    if resolved_ct == "application/pdf":
        text_lines, pdf_engine = _extract_pdf_embedded_text(
            raw_bytes, pdf_reader_cls=pdf_reader_cls
        )
        has_readable = any(re.search(r"[A-Za-z0-9]", ln) for ln in text_lines)
        if has_readable:
            used_methods.append(f"PDF Text ({pdf_engine})")
        else:
            pdf_images = _extract_pdf_images_for_ocr(raw_bytes)
            if not pdf_images:
                raise BillIntegrationError(
                    "Uploaded PDF has no embedded text (scanned PDF) and could not be rendered to images in this runtime (requires poppler/pdf2image, pypdfium2, or embedded raster images with Tesseract OCR).",
                    status_code=422,
                )
            text_lines = _run_tesseract_ocr_on_images(pdf_images, ocr_runner=ocr_runner)
            used_methods.append("Tesseract OCR (Scanned PDF)")
    else:
        try:
            from PIL import Image  # type: ignore

            image = Image.open(io.BytesIO(raw_bytes))
            image.load()
        except ImportError as exc:
            raise BillIntegrationError(
                "Pillow image library is required to decode uploaded bill images.",
                status_code=503,
            ) from exc
        except Exception as exc:
            raise BillIntegrationError(
                f"Uploaded image could not be decoded for OCR: {exc}",
                status_code=400,
            ) from exc

        text_lines = _run_tesseract_ocr_on_images([image], ocr_runner=ocr_runner)
        used_methods.append("Tesseract OCR (Image)")

    parsed = parse_bill_ocr_text(text_lines, filename=filename)

    if parsed["extractedLinesCount"] == 0 and parsed["amount"] is None:
        raise BillIntegrationError(
            "Document OCR could not extract readable text or bill fields from the uploaded document.",
            status_code=422,
        )

    if parsed["amount"] is None:
        raise BillIntegrationError(
            "Document OCR processed the uploaded file, but could not detect an amount due.",
            status_code=422,
        )

    return {
        "billType": parsed["billType"],
        "amount": parsed["amount"],
        "dueDate": parsed["dueDate"] or datetime.now().strftime("%Y-%m-%d"),
        "billingDate": parsed["billingDate"] or "",
        "provider": parsed["provider"],
        "currency": parsed.get("currency"),
        "s3Key": scoped_key,
        "contentType": resolved_ct,
        "s3ObjectSize": verified["contentLength"],
        "extractionMethod": f"Local OCR ({' + '.join(used_methods)})",
    }


def save_or_dedupe_bill(
    repo: Any,
    household_id: str,
    existing_bills: List[Dict[str, Any]],
    candidate: Dict[str, Any],
) -> Tuple[Dict[str, Any], bool]:
    """
    Persist bill metadata to DynamoDB (or local demo store), preventing duplicate records
    for exact S3 re-processing or recurring bills in the same billing month/amount.
    """
    now_iso = datetime.now().strftime("%Y-%m-%dT%H:%M:%SZ")
    cand_s3 = (candidate.get("s3Key") or "").strip()
    cand_provider = (candidate.get("provider") or candidate.get("title") or "").strip().lower()
    cand_month = (candidate.get("billingDate") or candidate.get("dueDate") or "")[:7]
    cand_amt = float(candidate.get("amount") or 0.0)
    is_recurring = bool(candidate.get("recurring", False))

    duplicate = None
    for b in existing_bills:
        if cand_s3 and b.get("s3Key") == cand_s3:
            duplicate = b
            break
        if is_recurring and b.get("recurring"):
            b_prov = (b.get("provider") or b.get("title") or "").strip().lower()
            b_month = (b.get("billingDate") or b.get("dueDate") or "")[:7]
            b_amt = float(b.get("amount") or 0.0)
            if cand_provider and b_prov == cand_provider and cand_month and b_month == cand_month and abs(b_amt - cand_amt) < 0.01:
                duplicate = b
                break

    if duplicate:
        updated = {
            **duplicate,
            "title": candidate.get("title") or duplicate.get("title"),
            "provider": candidate.get("provider") or duplicate.get("provider", ""),
            "category": candidate.get("category") or duplicate.get("category", "Utilities"),
            "amount": cand_amt,
            "dueDate": candidate.get("dueDate") or duplicate.get("dueDate"),
            "billingDate": candidate.get("billingDate") or duplicate.get("billingDate", ""),
            "s3Key": cand_s3 or duplicate.get("s3Key", ""),
            "extractionMethod": candidate.get("extractionMethod") or duplicate.get("extractionMethod"),
            "recurring": is_recurring,
            "updatedAt": now_iso,
        }
        repo.put_entity("bills", updated, "BILL")
        return updated, True

    bill_record = {
        **candidate,
        "householdId": household_id,
        "createdAt": candidate.get("createdAt") or now_iso,
        "updatedAt": now_iso,
    }
    repo.put_entity("bills", bill_record, "BILL")
    return bill_record, False


def build_monthly_bills_breakdown(bills: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Build monthly and category totals from persisted household bills."""
    by_month: Dict[str, Dict[str, Any]] = {}
    by_category: Dict[str, float] = {}
    upcoming_total = 0.0
    paid_total = 0.0

    for b in bills:
        amt = float(b.get("amount") or 0.0)
        cat = str(b.get("category") or "Utilities")
        status = str(b.get("status") or "Upcoming")
        ref_date = str(b.get("billingDate") or b.get("dueDate") or b.get("uploadedAt") or "")
        month_key = ref_date[:7] if len(ref_date) >= 7 else "Unknown"

        by_category[cat] = round(by_category.get(cat, 0.0) + amt, 2)
        if status == "Paid":
            paid_total += amt
        else:
            upcoming_total += amt

        bucket = by_month.setdefault(
            month_key,
            {"month": month_key, "total": 0.0, "paid": 0.0, "upcoming": 0.0, "count": 0},
        )
        bucket["total"] = round(bucket["total"] + amt, 2)
        if status == "Paid":
            bucket["paid"] = round(bucket["paid"] + amt, 2)
        else:
            bucket["upcoming"] = round(bucket["upcoming"] + amt, 2)
        bucket["count"] += 1

    months_sorted = [by_month[k] for k in sorted(by_month.keys(), reverse=True)]
    categories_sorted = [
        {"category": k, "amount": v} for k, v in sorted(by_category.items(), key=lambda x: -x[1])
    ]
    return {
        "months": months_sorted,
        "categories": categories_sorted,
        "upcomingTotal": round(upcoming_total, 2),
        "paidTotal": round(paid_total, 2),
    }


def extract_bill_metadata(filename: str, raw_text: str, config: Any) -> Dict[str, Any]:
    """
    Demo-mode local pattern extractor fallback.
    In AWS mode, refuses silent fallback so callers must use S3 + Local OCR (/api/bills/process).
    """
    if getattr(config, "is_aws_enabled", False):
        raise BillIntegrationError(
            "Direct raw-text bill fallback is disabled in AWS mode. Upload a document to S3 via /api/bills/upload-url and process via /api/bills/process.",
            status_code=400,
        )

    lower = f"{filename} {raw_text}".lower()
    bill_type = _classify_bill_category(lower)

    amt_match = re.search(r"(?:₹|rs\.?|inr|\$)?\s*(\d[\d,]*(?:\.\d{1,2})?)", raw_text, re.IGNORECASE)
    amount = float(amt_match.group(1).replace(",", "")) if amt_match else 1850.0

    due_date = _normalize_bill_date(raw_text) or datetime.now().strftime("%Y-%m-%d")
    provider = _extract_provider_from_lines(raw_text.splitlines(), filename)

    return {
        "billType": bill_type,
        "amount": amount,
        "dueDate": due_date,
        "billingDate": "",
        "provider": provider,
        "extractionMethod": "Local Pattern Extractor (Demo Fallback — AWS OCR inactive)",
    }


def dispatch_notification(
    household_id: str, title: str, message: str, channel_type: str, config: Any
) -> Dict[str, Any]:
    """Dispatch via Amazon SNS in AWS mode, or record as demo delivery."""
    if getattr(config, "is_aws_enabled", False) and getattr(config, "sns_topic_arn", ""):
        try:
            import boto3  # type: ignore

            sns = boto3.client("sns", region_name=config.aws_region)
            sns.publish(
                TopicArn=config.sns_topic_arn,
                Subject=f"[GharWise] {title}",
                Message=message,
            )
            return {"deliveredVia": "Amazon SNS", "status": "sent"}
        except Exception as exc:
            return {"deliveredVia": "Demo Fallback", "status": "fallback", "note": str(exc)}

    return {
        "deliveredVia": f"Demo Notification Bus ({channel_type})",
        "status": "simulated",
        "householdId": household_id,
    }


def parse_whatsapp_forward(message_text: str) -> Dict[str, Any]:
    """Extract structured candidate event/task from an explicitly forwarded WhatsApp message."""
    lower = message_text.lower()
    time_match = re.search(r"(\d{1,2}(?::\d{2})?\s*(?:am|pm))", lower)
    return {
        "source": "WhatsApp Business Webhook",
        "rawText": message_text,
        "extractedType": "Bill" if ("bill" in lower or "₹" in lower) else "Event",
        "extractedTime": time_match.group(1).upper() if time_match else "17:00",
        "requiresConfirmation": True,
    }
