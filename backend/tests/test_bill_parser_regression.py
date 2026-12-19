"""Regression tests for bill OCR parsing using the exact pypdf text extraction
of the real Sample_Utility_Bill.pdf (Clark Regional Wastewater District sewer bill).

The extracted text below is verbatim pypdf output (PdfReader.extract_text per page,
stripped, empty lines removed) so layout/order artifacts are preserved.
"""

import io

from backend import integrations as integ
from backend.config import AppConfig


SAMPLE_UTILITY_BILL_LINES = [
    ',    .',
    '2  1/1',
    'P.O. Box 3855',
    'Seattle, WA 98124-3855',
    '(360) 750-5876',
    '(360) 993-8800 SelfPay',
    '(360) 750-7570 Fax',
    'www.crwwd.com',
    'Billing Statement',
    'ACCOUNT INFORMATION',
    'CUSTOMER NAME',
    '123 MAIN STREET',
    'VANCOUVER, WA 98661',
    'ACCOUNT:',
    'SERVICE ADDRESS:',
    'SERVICE PERIOD:',
    'BILLING DATE:',
    'DUE DATE:',
    '000000-000',
    '123 MAIN STREET',
    '12/1/2017 To 1/31/2018',
    '12/29/2017',
    '1/31/2018',
    'SPECIAL MESSAGE',
    'PLEASE TAKE NOTE, P.O. BOX 3855,',
    "Seattle, WA 98124 is the District's new mailing",
    'address. Payments received by mail or online',
    'banking must be sent to the new address!',
    'Please allow additional time for processing',
    'payments.',
    'CURRENT CHARGES',
    'SEWER SERVICE 76.00',
    'TOTAL CURRENT CHARGES 76.00',
    'BILL SUMMARY',
    'PREVIOUS BALANCE 76.00',
    'PAYMENTS -76.00',
    'ADJUSTMENTS 0.00',
    'MISCELLANEOUS 0.00',
    'FINANCE CHARGE 0.00',
    'LIEN INTEREST 0.00',
    'CURRENT CHARGES 76.00',
    'TOTAL AMOUNT DUE 76.00',
    '10/18/17_v2',
    'P.O. Box 3855',
    'Seattle, WA 98124-3855',
    '(360) 750-5876',
    '(360) 993-8800 SelfPay',
    '(360) 750-7570 Fax',
    'www.crwwd.com',
    'Clark Regional Wastewater District',
    'AMOUNT DUE',
    'TOTAL AMOUNT DUE BY  1/31/2018 76.00',
    'AMOUNT ENCLOSED',
    'Please return stub with payment. Make check payable to CRWWD.',
    'ACCOUNT:',
    'SERVICE ADDRESS:',
    'SERVICE PERIOD:',
    'BILLING DATE:',
    'DUE DATE:',
    '000000-000',
    '123 MAIN STREET',
    '12/1/2017  To 1/31/2018',
    '12/29/2017',
    '1/31/2018',
    '$',
    '2*1**G50**0.74**1/1*********AUTOALL FOR AADC 990',
    'CUSTOMER NAME',
    '123 MAIN STREET',
    'Please check box to indicate change of ownership',
    'or mailing address for owner (see other side)',
    'VANCOUVER WA  98661',
    '00778500000000076006',
    'CLARK REGIONAL WASTEWATER DISTRICT',
    'CUSTOMER SERVICE:',
    'Email: finance@crwwd.com',
    'SELFPAY PAYMENTS:',
    '• 24 HOUR EMERGENCY:',
    'FAX NUMBER:',
    'WEB SITE: www.crwwd.com',
    'PAYMENT OPTIONS',
    'All customers:',
    '360-750-5876',
    '360-993-8800',
    '360-750-5876',
    '360-750-7570',
    '};> Mailing address: PO Box 3855; Seattle, WA',
    '98124-3855',
    '};> AutoPay: Direct Debit authorization form available at',
    'www.crwwd.com or Customer Service at 360-750-5876',
    '};> In person (business hours) or drop box (2417) with check',
    'at 8000 NE 52nd Court; Vancouver, WA 98665',
    'Additional residential customer options:',
    '};> SelfPay: VISa/MasterCard credit/debit card or electronic',
    'check payments (24/7) at 360-993-8800',
    '};> WebPay: Visa/MasterCard credit/debit card or electronic',
    'check payments at www.crwwd.com',
    '};> PhonePay: Visa/MasterCard credit/debit card by phoning',
    'Customer Service (business hours) at 360-750-5876',
    '};> In person (business hours) with Visa/MasterCard credit/',
    'debit card at 8000 NE 52nd Court; Vancouver, WA 98665',
    'DISTRICT BUSINESS HOURS:',
    'Monday through Friday, BAM to SPM',
    'Except District Holidays',
    'MOVING?',
    'Please contact Customer Service at 360-750-5876 to',
    'transfer service and make arrangements for a final bilL',
    'RETURNED PAYMENT FEE',
    'There will be a bank chargeback fee assessed for any',
    'returned payment.',
    'ABOUT YOUR BILL',
    'Residential: The monthly rate reflects operating and capital costs',
    'of pumping, transmitting and treatment of wastewater. The bill is',
    'charged to the property owner (customer) whether the property is',
    'occupied or vacant.',
    'Commercial: The amount charged is based upon several factors',
    'relating to use, i.e., number of people, activities, number/type of',
    'facilities, etc., that can affect the sewer system, and is charged to',
    'the tenant/owner whether the unit is occupied or vacant.',
    'WHEN YOUR BILL IS DUE',
    'A billing is due and payable on the last day of the month in which',
    'the billing is mailed. A billing becomes delinquent on the first day',
    'of the month following the month in which the billing is due and',
    'payable.',
    'DELINQUENT BILLINGS',
    'On the last day of the month following the billing due date, the',
    "District shall add a penalty equal to 10% ofthe current month's",
    'past due billing for monthly service. This amount will show on',
    "the customer's next regular billing as a finance charge.",
    'LIENS',
    'On or after the day the third billing becomes delinquent, the District',
    'will send a Notice of Intent to Lien, advising that a lien will be filed',
    '(against the property)with the County Auditor if the past due billing',
    'amounts, finance charges and returned payment fees, if any, are',
    'not paid within 15 days ofthe date of notice. ltthe customer fails to',
    'pay within 15 days, the District will add the lien recording fee,',
    'record a lien with the County Auditor, and begin charging interest',
    'as authorized by District Code. The customer will receive a lien',
    'letter listing these charges.',
    'COLLECTIONS',
    'After filing the lien, the District will send a notice advising that the',
    'total amount due as ofthe date offiling, if not paid within 30 days of',
    'the lien letter, will be turned over to a collection agency.',
    'FORECLOSURES',
    'After filing the lien, the District may bring a foreclosure suit against',
    "the property to collect all amounts due, plus attorneys' fees and",
    'costs.',
    'BILLING DISPUTE',
    'Unless a written notice is received by the Finance Department',
    'within 20 days of the billing date, the bill is considered correct and',
    'payable.',
    'New Own r s Name -~--------- Effect1v Date:---------',
    'N Ma1hng Addre s for Owner',
    'Telepl one umber.',
]


class _FakeS3:
    def __init__(self, body: bytes):
        self._body = body

    def head_object(self, Bucket, Key):
        return {"ContentLength": len(self._body), "ContentType": "application/pdf", "ETag": '"e"'}

    def get_object(self, Bucket, Key):
        return {"Body": io.BytesIO(self._body), "ContentLength": len(self._body), "ContentType": "application/pdf"}


def _cfg():
    return AppConfig(
        mode="aws",
        aws_region="ap-south-1",
        dynamodb_table="GharWise",
        s3_bucket="gharwise-bills-bucket",
        bedrock_model_id="",
        bedrock_enabled=False,
        cognito_user_pool_id="",
        cognito_app_client_id="",
        eventbridge_bus="",
        sns_topic_arn="",
        frontend_url="",
        cors_allowed_origins="",
        token_encryption_key="test-secret",
        google_client_id="",
        google_client_secret="",
        google_redirect_uri="",
        gmail_pubsub_topic="",
        whatsapp_verify_token="",
        whatsapp_access_token="",
        whatsapp_phone_number_id="",
        whatsapp_app_secret="",
        whatsapp_graph_version="v21.0",
    )


def _pdf_bytes_from_lines(lines):
    import zlib

    text_cmds = ["BT", "/F1 12 Tf", "72 720 Td"]
    for idx, ln in enumerate(lines):
        escaped = ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        if idx > 0:
            text_cmds.append("0 -16 Td")
        text_cmds.append(f"({escaped}) Tj")
    text_cmds.append("ET")
    stream_raw = "\n".join(text_cmds).encode("latin-1", errors="ignore")
    compressed = zlib.compress(stream_raw)
    return (
        b"%PDF-1.4\n"
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n"
        b"3 0 obj << /Type /Page /Parent 2 0 R /Contents 4 0 R >> endobj\n"
        + f"4 0 obj << /Filter /FlateDecode /Length {len(compressed)} >>\nstream\n".encode("ascii")
        + compressed
        + b"\nendstream\nendobj\n%%EOF\n"
    )


def test_sample_utility_bill_text_parses_expected_fields():
    parsed = integ.parse_bill_ocr_text(
        list(SAMPLE_UTILITY_BILL_LINES), filename="Sample_Utility_Bill.pdf"
    )
    assert parsed["provider"] == "Clark Regional Wastewater District"
    assert parsed["amount"] == 76.0
    assert parsed["dueDate"] == "2018-01-31"
    assert parsed["billingDate"] == "2017-12-29"
    assert parsed["billType"] == "Utilities"
    # The document carries no currency marker; the parser must not assume one.
    assert parsed["currency"] is None


def test_sample_utility_bill_end_to_end_s3_ocr(monkeypatch):
    # Stub only the pypdf layer: the lines below ARE the verbatim pypdf output for
    # the real PDF (verified against the actual S3 object), so the full
    # S3 -> parse -> result pipeline is exercised without a 695KB fixture.
    monkeypatch.setattr(
        integ, "_extract_pdf_embedded_text", lambda _b, pdf_reader_cls=None: (list(SAMPLE_UTILITY_BILL_LINES), "pypdf")
    )
    monkeypatch.setattr(
        integ, "_get_s3_client", lambda _cfg, s3_client=None: _FakeS3(_pdf_bytes_from_lines(SAMPLE_UTILITY_BILL_LINES))
    )
    result = integ.extract_bill_from_s3_ocr(
        household_id="hh-1",
        s3_key="households/hh-1/bills/bil-1/Sample_Utility_Bill.pdf",
        filename="Sample_Utility_Bill.pdf",
        config=_cfg(),
    )
    assert result["provider"] == "Clark Regional Wastewater District"
    assert result["amount"] == 76.0
    assert result["dueDate"] == "2018-01-31"
    assert result["billingDate"] == "2017-12-29"
    assert result["billType"] == "Utilities"
    assert result["currency"] is None
