"""Tests for AWS-mode DynamoDB repository, Cognito JWT identity mapping, security & pagination."""

import json
from typing import Any, Dict, List, Optional

from boto3.dynamodb.conditions import Key
from boto3.dynamodb.types import TypeDeserializer

from backend import lambda_handler as lh
from backend.config import AppConfig
from backend.permissions import PermissionError, require_household_member
from backend.repository import HouseholdRepository


class FakeDynamoTable:
    """In-memory DynamoDB table double supporting PK/SK, GSI1, GSI2 and pagination."""

    def __init__(self, page_size: int = 50):
        self.items: Dict[tuple, Dict[str, Any]] = {}
        self.page_size = page_size
        self.scan_calls = 0
        self.query_calls = 0

    def put_item(self, Item: Dict[str, Any], ConditionExpression: Optional[str] = None):
        key = (Item["PK"], Item["SK"])
        if ConditionExpression in (
            "attribute_not_exists(PK)",
            "attribute_not_exists(PK) AND attribute_not_exists(SK)",
        ) and key in self.items:
            raise RuntimeError("ConditionalCheckFailedException")
        self.items[key] = dict(Item)
        return {"ResponseMetadata": {"HTTPStatusCode": 200}}

    def delete_item(self, Key: Dict[str, Any]):
        key = (Key["PK"], Key["SK"])
        self.items.pop(key, None)
        return {"ResponseMetadata": {"HTTPStatusCode": 200}}

    def get_item(self, Key: Dict[str, Any]):
        key = (Key["PK"], Key["SK"])
        item = self.items.get(key)
        return {"Item": dict(item)} if item else {}

    @staticmethod
    def _eval_key_condition(expr: Any, item: Dict[str, Any]) -> bool:
        # Handle boto3 Key(...) & Key(...) expressions
        expr_dict = expr.get_expression()
        operator = expr_dict.get("operator")
        values = expr_dict.get("values", ())
        if operator == "AND":
            return all(FakeDynamoTable._eval_key_condition(v, item) for v in values)
        if operator == "=":
            attr_name = values[0].name
            expected = values[1]
            return item.get(attr_name) == expected
        raise NotImplementedError(f"Unsupported key condition: {operator}")

    def query(
        self,
        KeyConditionExpression: Any,
        IndexName: Optional[str] = None,
        ExclusiveStartKey: Optional[Dict[str, Any]] = None,
        **_: Any,
    ) -> Dict[str, Any]:
        self.query_calls += 1
        all_rows = list(self.items.values())
        if IndexName == "GSI1":
            all_rows = [r for r in all_rows if "GSI1PK" in r and "GSI1SK" in r]
        elif IndexName == "GSI2":
            all_rows = [r for r in all_rows if "GSI2PK" in r and "GSI2SK" in r]

        matched = [r for r in all_rows if self._eval_key_condition(KeyConditionExpression, r)]
        matched.sort(key=lambda r: (r.get("PK", ""), r.get("SK", "")))

        start_idx = 0
        if ExclusiveStartKey:
            start_idx = int(ExclusiveStartKey.get("_offset", 0))

        page = matched[start_idx : start_idx + self.page_size]
        resp: Dict[str, Any] = {"Items": [dict(r) for r in page]}
        if start_idx + self.page_size < len(matched):
            resp["LastEvaluatedKey"] = {"_offset": start_idx + self.page_size}
        return resp

    def scan(self, ExclusiveStartKey: Optional[Dict[str, Any]] = None, **_: Any) -> Dict[str, Any]:
        self.scan_calls += 1
        rows = list(self.items.values())
        start_idx = int(ExclusiveStartKey.get("_offset", 0)) if ExclusiveStartKey else 0
        page = rows[start_idx : start_idx + self.page_size]
        resp: Dict[str, Any] = {"Items": [dict(r) for r in page]}
        if start_idx + self.page_size < len(rows):
            resp["LastEvaluatedKey"] = {"_offset": start_idx + self.page_size}
        return resp


class FakeDynamoClient:
    def __init__(self, table: FakeDynamoTable):
        self.table = table
        self._deserializer = TypeDeserializer()

    def transact_write_items(self, TransactItems: List[Dict[str, Any]]) -> Dict[str, Any]:
        staged = []
        for op in TransactItems:
            put = op["Put"]
            raw_item = put["Item"]
            py_item = {k: self._deserializer.deserialize(v) for k, v in raw_item.items()}
            key = (py_item["PK"], py_item["SK"])
            if put.get("ConditionExpression") == "attribute_not_exists(PK)" and key in self.table.items:
                raise RuntimeError("TransactionCanceledException: ConditionalCheckFailed")
            staged.append((key, py_item))

        for key, py_item in staged:
            self.table.items[key] = py_item
        return {"ResponseMetadata": {"HTTPStatusCode": 200}}


class FakeDynamoResource:
    def __init__(self, table: FakeDynamoTable):
        self._table = table
        self.meta = type("Meta", (), {"client": FakeDynamoClient(table)})()

    def Table(self, name: str) -> FakeDynamoTable:
        return self._table


def _aws_config(bedrock_enabled: bool = False) -> AppConfig:
    return AppConfig(
        mode="aws",
        aws_region="ap-south-1",
        dynamodb_table="GharWise",
        s3_bucket="",
        bedrock_model_id="anthropic.claude-3-5-sonnet-20241022-v2:0",
        bedrock_enabled=bedrock_enabled,
        cognito_user_pool_id="ap-south-1_zxqdawfRE",
        cognito_app_client_id="3rgo95qfve9pj16tdidqgb9e5i",
        eventbridge_bus="",
        sns_topic_arn="",
        frontend_url="http://localhost:5173",
        cors_allowed_origins="http://localhost:5173",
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


def _jwt_event(
    method: str,
    path: str,
    sub: Optional[str] = None,
    email: str = "",
    name: str = "",
    body: Optional[Dict[str, Any]] = None,
    headers: Optional[Dict[str, str]] = None,
    query_params: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    evt: Dict[str, Any] = {
        "requestContext": {
            "http": {"method": method},
            "authorizer": {"jwt": {"claims": {}}},
        },
        "rawPath": path,
        "headers": headers or {"Origin": "http://localhost:5173"},
    }
    if query_params is not None:
        evt["queryStringParameters"] = query_params
    if sub is not None:
        evt["requestContext"]["authorizer"]["jwt"]["claims"] = {
            "sub": sub,
            "email": email,
            "name": name,
        }
    if body is not None:
        evt["body"] = json.dumps(body)
    return evt


def _with_aws_lambda(cfg: AppConfig, table: FakeDynamoTable):
    repo = HouseholdRepository(cfg, ddb_resource=FakeDynamoResource(table))
    old_cfg, old_repo = lh._CONFIG, lh._REPO
    lh._CONFIG = cfg
    lh._REPO = repo
    return repo, old_cfg, old_repo


def test_aws_household_creation_invite_join_and_cognito_mapping():
    table = FakeDynamoTable()
    cfg = _aws_config()
    repo, old_cfg, old_repo = _with_aws_lambda(cfg, table)
    try:
        # 1. Create household with Cognito sub-1 (ignores client-supplied founderEmail)
        create_resp = lh.lambda_handler(
            _jwt_event(
                "POST",
                "/api/households",
                sub="cognito-sub-1",
                email="adwaitha@cognito.test",
                name="Adwaitha Sharma",
                body={
                    "name": "Sharma Home",
                    "founderName": "Spoofed Name",
                    "founderEmail": "spoofed@evil.test",
                },
            )
        )
        assert create_resp["statusCode"] == 201
        created = json.loads(create_resp["body"])
        hh = created["household"]
        founder = created["member"]
        assert founder["cognitoSub"] == "cognito-sub-1"
        assert founder["email"] == "adwaitha@cognito.test"
        assert founder["id"].startswith("mem-")
        assert founder["id"] != "cognito-sub-1"

        # Verify GSI1 and GSI2 keys stored in DynamoDB
        meta_item = table.items[(f"HOUSEHOLD#{hh['id']}", "META")]
        assert meta_item["GSI2PK"] == f"INVITE#{hh['inviteCode']}"
        assert meta_item["GSI2SK"] == f"HOUSEHOLD#{hh['id']}"

        founder_item = table.items[(f"HOUSEHOLD#{hh['id']}", f"MEMBER#{founder['id']}")]
        assert founder_item["GSI1PK"] == "USER#cognito-sub-1"
        assert founder_item["GSI1SK"] == f"HOUSEHOLD#{hh['id']}"

        assert hh["id"].startswith("hh-") and len(hh["id"]) > 20
        assert len(hh["inviteCode"]) >= 32

        # 2. Invitation preview resolves the household without accepting a client household ID.
        preview_resp = lh.lambda_handler(_jwt_event(
            "POST", "/api/households/invitations/preview", sub="cognito-sub-preview",
            body={"inviteCode": hh["inviteCode"]},
        ))
        assert preview_resp["statusCode"] == 200
        assert json.loads(preview_resp["body"])["householdId"] == hh["id"]

        # Invite lookup uses the registry / legacy index (zero scans).
        scans_before = table.scan_calls
        found = repo.find_household_by_invite(hh["inviteCode"])
        assert found is not None
        assert found["id"] == hh["id"]
        assert table.scan_calls == scans_before

        # 3. Join household with Cognito sub-2 (blocks self-elevation to Admin)
        join_resp = lh.lambda_handler(
            _jwt_event(
                "POST",
                "/api/households/join",
                sub="cognito-sub-2",
                email="rohan@cognito.test",
                name="Rohan Sharma",
                body={"inviteCode": hh["inviteCode"], "role": "Admin"},
            )
        )
        assert join_resp["statusCode"] == 201
        joined = json.loads(join_resp["body"])
        assert joined["member"]["cognitoSub"] == "cognito-sub-2"
        assert joined["member"]["role"] == "Member"  # Admin elevation blocked

        # 4. Duplicate submissions are idempotent and do not create another membership.
        dup_resp = lh.lambda_handler(
            _jwt_event(
                "POST",
                "/api/households/join",
                sub="cognito-sub-2",
                email="rohan@cognito.test",
                name="Rohan Sharma",
                body={"inviteCode": hh["inviteCode"], "role": "Parent"},
            )
        )
        assert dup_resp["statusCode"] == 200
        assert json.loads(dup_resp["body"])["member"]["id"] == joined["member"]["id"]

        second_resp = lh.lambda_handler(_jwt_event(
            "POST", "/api/households/join", sub="cognito-sub-3",
            body={"inviteCode": hh["inviteCode"], "role": "Member"},
        ))
        assert second_resp["statusCode"] == 201
        assert json.loads(second_resp["body"])["household"]["id"] == hh["id"]
        assert len(repo.get_household_bundle(hh["id"])["members"]) == 3

        # 5. Single-membership auto-resolution without X-Household-Id header
        ws_resp = lh.lambda_handler(
            _jwt_event("GET", "/api/workspace", sub="cognito-sub-2", email="rohan@cognito.test")
        )
        assert ws_resp["statusCode"] == 200
        ws = json.loads(ws_resp["body"])
        assert ws["household"]["id"] == hh["id"]
        assert ws["currentMember"]["id"] == joined["member"]["id"]
        assert ws["currentMember"]["cognitoSub"] == "cognito-sub-2"

        invalid_preview = lh.lambda_handler(_jwt_event(
            "POST", "/api/households/invitations/preview", sub="cognito-sub-preview",
            body={"inviteCode": "NOT-A-REAL-CODE"},
        ))
        assert invalid_preview["statusCode"] == 404

        rotate_resp = lh.lambda_handler(_jwt_event(
            "POST", "/api/households/invitation-code/regenerate", sub="cognito-sub-1",
            headers={"Origin": "http://localhost:5173", "X-Household-Id": hh["id"]},
        ))
        assert rotate_resp["statusCode"] == 200
        rotated_household = json.loads(rotate_resp["body"])["household"]
        assert rotated_household["inviteCode"] != hh["inviteCode"]
        revoked_preview = lh.lambda_handler(_jwt_event(
            "POST", "/api/households/invitations/preview", sub="cognito-sub-preview",
            body={"inviteCode": hh["inviteCode"]},
        ))
        assert revoked_preview["statusCode"] == 404
    finally:
        lh._CONFIG, lh._REPO = old_cfg, old_repo


def test_aws_security_rejections_cross_household_and_cors():
    table = FakeDynamoTable()
    cfg = _aws_config(bedrock_enabled=False)
    repo, old_cfg, old_repo = _with_aws_lambda(cfg, table)
    try:
        # Health checks accurate capabilities & restricted CORS
        health_resp = lh.lambda_handler(
            {"httpMethod": "GET", "path": "/api/health", "headers": {"Origin": "http://localhost:5173"}}
        )
        assert health_resp["statusCode"] == 200
        assert health_resp["headers"]["Access-Control-Allow-Origin"] == "http://localhost:5173"
        assert health_resp["headers"]["Access-Control-Allow-Origin"] != "*"
        health_body = json.loads(health_resp["body"])
        assert health_body["mode"] == "aws"
        assert health_body["awsServices"]["dynamodb"] is True
        assert health_body["awsServices"]["bedrock"] is False

        # Unauthenticated request (even with X-Demo-User-Id header) rejected with 401
        no_jwt = lh.lambda_handler(
            {
                "httpMethod": "GET",
                "path": "/api/workspace",
                "headers": {"X-Demo-User-Id": "mem-adwaitha", "X-Household-Id": "hh-sharma"},
            }
        )
        assert no_jwt["statusCode"] == 401

        # Create Household A for sub-A and Household B for sub-B
        hh_a = json.loads(
            lh.lambda_handler(
                _jwt_event("POST", "/api/households", sub="sub-A", email="a@test", name="User A", body={"name": "Home A"})
            )["body"]
        )["household"]
        hh_b = json.loads(
            lh.lambda_handler(
                _jwt_event("POST", "/api/households", sub="sub-B", email="b@test", name="User B", body={"name": "Home B"})
            )["body"]
        )["household"]

        # Forged X-Household-Id rejected with 403
        forged = lh.lambda_handler(
            _jwt_event(
                "GET",
                "/api/workspace",
                sub="sub-A",
                headers={"Origin": "http://localhost:5173", "X-Household-Id": "hh-forged-999"},
            )
        )
        assert forged["statusCode"] == 403

        # Cross-household access attempt rejected with 403
        cross = lh.lambda_handler(
            _jwt_event(
                "GET",
                "/api/workspace",
                sub="sub-A",
                headers={"Origin": "http://localhost:5173", "X-Household-Id": hh_b["id"]},
            )
        )
        assert cross["statusCode"] == 403

        # Multi-household user must specify household ID
        lh.lambda_handler(
            _jwt_event(
                "POST",
                "/api/households/join",
                sub="sub-A",
                email="a@test",
                name="User A",
                body={"inviteCode": hh_b["inviteCode"]},
            )
        )
        ambiguous = lh.lambda_handler(_jwt_event("GET", "/api/workspace", sub="sub-A"))
        assert ambiguous["statusCode"] == 400

        # Selecting valid household A succeeds
        ok_a = lh.lambda_handler(
            _jwt_event(
                "GET",
                "/api/workspace",
                sub="sub-A",
                headers={"Origin": "http://localhost:5173", "X-Household-Id": hh_a["id"]},
            )
        )
        assert ok_a["statusCode"] == 200

        # Direct permission helper strictly rejects internal ID fallback in AWS mode
        try:
            require_household_member(
                [{"id": "mem-1", "householdId": "hh-1", "cognitoSub": "real-sub"}],
                "mem-1",
                "hh-1",
                aws_mode=True,
            )
            assert False, "Expected PermissionError"
        except PermissionError as err:
            assert err.status_code == 403
    finally:
        lh._CONFIG, lh._REPO = old_cfg, old_repo


def test_dynamodb_query_pagination_retrieves_all_pages():
    # Force tiny page_size=2 to ensure LastEvaluatedKey loop runs across multiple pages
    table = FakeDynamoTable(page_size=2)
    cfg = _aws_config()
    repo = HouseholdRepository(cfg, ddb_resource=FakeDynamoResource(table))

    repo.create_household(
        {"id": "hh-pag", "name": "Paginated Home", "inviteCode": "PAG-1111"},
        {"id": "mem-1", "householdId": "hh-pag", "cognitoSub": "sub-pag", "name": "Admin", "role": "Admin"},
    )
    for i in range(5):
        repo.put_entity(
            "tasks",
            {
                "id": f"tsk-{i}",
                "householdId": "hh-pag",
                "title": f"Task {i}",
                "confidence": 0.85,
            },
            "TASK",
        )

    bundle = repo.get_household_bundle("hh-pag")
    assert bundle["household"]["id"] == "hh-pag"
    assert len(bundle["members"]) == 1
    assert len(bundle["tasks"]) == 5
    # Verify Decimal -> float conversion preserves JSON serializability
    serialized = json.dumps(bundle)
    assert "Task 4" in serialized


def test_lambda_aws_500_hides_internal_exception_details():
    table = FakeDynamoTable()
    cfg = _aws_config()
    repo, old_cfg, old_repo = _with_aws_lambda(cfg, table)

    def boom(*args, **kwargs):
        raise RuntimeError("sensitive internal connection string leaked")

    repo.get_user_memberships = boom  # type: ignore
    try:
        resp = lh.lambda_handler(_jwt_event("GET", "/api/memberships", sub="sub-1"))
        assert resp["statusCode"] == 500
        body = json.loads(resp["body"])
        assert body == {"error": "Internal server error."}
        assert "sensitive" not in resp["body"]
    finally:
        lh._CONFIG, lh._REPO = old_cfg, old_repo


def test_create_household_duplicate_id_and_rollback_without_transactions():
    table = FakeDynamoTable()
    cfg = _aws_config()
    resource = FakeDynamoResource(table)

    # Ensure transact_write_items is not required or called
    def forbid_transact(*args, **kwargs):
        raise AssertionError("transact_write_items should not be called")

    resource.meta.client.transact_write_items = forbid_transact  # type: ignore
    repo = HouseholdRepository(cfg, ddb_resource=resource)

    # 1. Successful creation writes META + MEMBER with GSI1 and GSI2
    created = repo.create_household(
        {"id": "hh-dup", "name": "First Home", "inviteCode": "FIRST-11"},
        {
            "id": "mem-f1",
            "householdId": "hh-dup",
            "cognitoSub": "sub-f1",
            "name": "Founder",
            "role": "Admin",
        },
    )
    assert created["household"]["id"] == "hh-dup"
    assert ("HOUSEHOLD#hh-dup", "META") in table.items
    assert ("HOUSEHOLD#hh-dup", "MEMBER#mem-f1") in table.items
    assert table.items[("HOUSEHOLD#hh-dup", "META")]["GSI2PK"] == "INVITE#FIRST-11"
    assert table.items[("HOUSEHOLD#hh-dup", "MEMBER#mem-f1")]["GSI1PK"] == "USER#sub-f1"

    # 2. Duplicate household ID is rejected by conditional put_item and preserves original
    try:
        repo.create_household(
            {"id": "hh-dup", "name": "Overwrite Attempt", "inviteCode": "SECOND-22"},
            {
                "id": "mem-f2",
                "householdId": "hh-dup",
                "cognitoSub": "sub-f2",
                "name": "Attacker",
                "role": "Admin",
            },
        )
        assert False, "Expected duplicate household ID error"
    except RuntimeError as err:
        assert "ConditionalCheckFailedException" in str(err)
    assert table.items[("HOUSEHOLD#hh-dup", "META")]["name"] == "First Home"
    assert ("HOUSEHOLD#hh-dup", "MEMBER#mem-f2") not in table.items

    # 3. Rollback deletes META record if founder membership put_item fails
    orig_put_item = table.put_item

    def fail_on_member(Item: Dict[str, Any], ConditionExpression: Optional[str] = None):
        if Item.get("SK", "").startswith("MEMBER#"):
            raise RuntimeError("Simulated founder put_item failure")
        return orig_put_item(Item=Item, ConditionExpression=ConditionExpression)

    table.put_item = fail_on_member  # type: ignore
    try:
        repo.create_household(
            {"id": "hh-rollback", "name": "Rollback Home", "inviteCode": "ROLL-99"},
            {
                "id": "mem-rb",
                "householdId": "hh-rollback",
                "cognitoSub": "sub-rb",
                "name": "Founder",
                "role": "Admin",
            },
        )
        assert False, "Expected founder put_item failure"
    except RuntimeError as err:
        assert "Simulated founder put_item failure" in str(err)

    assert ("HOUSEHOLD#hh-rollback", "META") not in table.items
    assert ("HOUSEHOLD#hh-rollback", "MEMBER#mem-rb") not in table.items


def test_aws_personal_schedule_crud_ownership_and_coordination():
    table = FakeDynamoTable()
    cfg = _aws_config()
    _, old_cfg, old_repo = _with_aws_lambda(cfg, table)
    try:
        # 1. Admin creates household & joins second member
        hh_resp = json.loads(
            lh.lambda_handler(
                _jwt_event(
                    "POST",
                    "/api/households",
                    sub="sub-admin",
                    email="admin@gharwise.test",
                    name="Priya",
                    body={"name": "Kapoor Home"},
                )
            )["body"]
        )
        hh = hh_resp["household"]
        admin_member = hh_resp["member"]

        join_resp = json.loads(
            lh.lambda_handler(
                _jwt_event(
                    "POST",
                    "/api/households/join",
                    sub="sub-member",
                    email="vikram@gharwise.test",
                    name="Vikram",
                    body={"inviteCode": hh["inviteCode"], "role": "Member"},
                )
            )["body"]
        )
        second_member = join_resp["member"]

        # 2. Coordinator must NOT assign when availability is unknown
        coord_unknown = json.loads(
            lh.lambda_handler(
                _jwt_event(
                    "POST",
                    "/api/ai/coordinate",
                    sub="sub-admin",
                    body={
                        "instruction": "Who can pick up groceries at 5:30 PM?",
                        "referenceDate": "2026-12-21",
                    },
                )
            )["body"]
        )
        assert coord_unknown["intent"] == "availability_unknown"
        assert coord_unknown.get("recommendedMemberId") is None
        assert coord_unknown.get("proposedAction") is None

        # 3. Member 2 creates recurring College schedule + overnight shift + available slot
        create_busy = lh.lambda_handler(
            _jwt_event(
                "POST",
                "/api/schedules",
                sub="sub-member",
                body={
                    "title": "Evening College Lecture",
                    "category": "College",
                    "entryType": "busy",
                    "startTime": "16:00",
                    "endTime": "18:00",
                    "isRecurring": True,
                    "weekdays": ["mon", "wed"],
                    "startDate": "2026-12-21",
                    "endDate": "2027-01-31",
                    "visibility": "busy_only",
                },
            )
        )
        assert create_busy["statusCode"] == 201
        busy_sched = json.loads(create_busy["body"])["schedule"]
        assert busy_sched["memberId"] == second_member["id"]
        assert ("HOUSEHOLD#" + hh["id"], "SCHEDULE#" + busy_sched["id"]) in table.items

        create_avail = lh.lambda_handler(
            _jwt_event(
                "POST",
                "/api/schedules",
                sub="sub-member",
                body={
                    "title": "Available for family tasks",
                    "category": "Personal",
                    "entryType": "available",
                    "startTime": "18:30",
                    "endTime": "21:00",
                    "isRecurring": True,
                    "weekdays": ["mon", "wed"],
                    "startDate": "2026-12-21",
                },
            )
        )
        assert create_avail["statusCode"] == 201
        avail_sched = json.loads(create_avail["body"])["schedule"]

        # 4. Ownership checks: Admin cannot spoof memberId on POST, edit, or delete Member 2's schedule
        spoof_create = lh.lambda_handler(
            _jwt_event(
                "POST",
                "/api/schedules",
                sub="sub-admin",
                body={
                    "title": "Spoofed",
                    "category": "Other",
                    "date": "2026-12-21",
                    "startTime": "10:00",
                    "endTime": "11:00",
                    "memberId": second_member["id"],
                },
            )
        )
        assert spoof_create["statusCode"] == 403

        admin_edit_other = lh.lambda_handler(
            _jwt_event(
                "PATCH",
                f"/api/schedules/{busy_sched['id']}",
                sub="sub-admin",
                body={"title": "Tampered"},
            )
        )
        assert admin_edit_other["statusCode"] == 403

        admin_delete_other = lh.lambda_handler(
            _jwt_event("DELETE", f"/api/schedules/{busy_sched['id']}", sub="sub-admin")
        )
        assert admin_delete_other["statusCode"] == 403

        # 5. Household member CAN view redacted coordination visibility via workspace & /api/schedules
        ws_admin = json.loads(
            lh.lambda_handler(_jwt_event("GET", "/api/workspace", sub="sub-admin"))["body"]
        )
        shared_busy = next(
            s for s in ws_admin["personalSchedules"] if s["id"] == busy_sched["id"]
        )
        assert shared_busy["isRedacted"] is True
        assert "College Lecture" not in shared_busy["title"]

        # 6. Coordinator respects recurring busy (17:30 on Mon -> Vikram Busy -> cannot assign)
        coord_busy = json.loads(
            lh.lambda_handler(
                _jwt_event(
                    "POST",
                    "/api/ai/coordinate",
                    sub="sub-admin",
                    body={
                        "instruction": "Who can pick up parcel at 5:30 PM?",
                        "referenceDate": "2026-12-21",
                    },
                )
            )["body"]
        )
        assert coord_busy.get("recommendedMemberId") is None

        # 7. Coordinator assigns Vikram at 7:00 PM on Wed (explicitly available + no conflict)
        coord_ok = json.loads(
            lh.lambda_handler(
                _jwt_event(
                    "POST",
                    "/api/ai/coordinate",
                    sub="sub-admin",
                    body={
                        "instruction": "Who can pick up groceries at 7:00 PM?",
                        "referenceDate": "2026-12-23",
                    },
                )
            )["body"]
        )
        assert coord_ok["intent"] == "coordinate_assignment"
        assert coord_ok["recommendedMemberId"] == second_member["id"]

        # 8. Owner can edit & delete their own schedule entry
        owner_edit = lh.lambda_handler(
            _jwt_event(
                "PATCH",
                f"/api/schedules/{avail_sched['id']}",
                sub="sub-member",
                body={"endTime": "22:00"},
            )
        )
        assert owner_edit["statusCode"] == 200
        assert json.loads(owner_edit["body"])["schedule"]["endTime"] == "22:00"

        owner_del = lh.lambda_handler(
            _jwt_event("DELETE", f"/api/schedules/{avail_sched['id']}", sub="sub-member")
        )
        assert owner_del["statusCode"] == 200
        assert ("HOUSEHOLD#" + hh["id"], "SCHEDULE#" + avail_sched["id"]) not in table.items
        assert admin_member["id"] != second_member["id"]
    finally:
        lh._CONFIG, lh._REPO = old_cfg, old_repo


def test_aws_availability_overview_explicit_available_overlap_and_visibility():
    table = FakeDynamoTable()
    cfg = _aws_config()
    _, old_cfg, old_repo = _with_aws_lambda(cfg, table)
    try:
        hh_resp = json.loads(
            lh.lambda_handler(
                _jwt_event(
                    "POST",
                    "/api/households",
                    sub="sub-parent",
                    email="parent@gharwise.test",
                    name="Adwaitha",
                    body={"name": "Overview Home"},
                )
            )["body"]
        )
        hh = hh_resp["household"]
        parent = hh_resp["member"]

        child_resp = json.loads(
            lh.lambda_handler(
                _jwt_event(
                    "POST",
                    "/api/households/join",
                    sub="sub-child",
                    email="aarav@gharwise.test",
                    name="Aarav",
                    body={"inviteCode": hh["inviteCode"], "role": "Child"},
                )
            )["body"]
        )
        child = child_resp["member"]

        # Parent creates an explicit recurring available window (Mon/Wed 16:00-20:00)
        # AND an overlapping busy commitment (Mon 17:30-18:30), plus a private available window
        assert (
            lh.lambda_handler(
                _jwt_event(
                    "POST",
                    "/api/schedules",
                    sub="sub-parent",
                    body={
                        "title": "Evening Family Availability",
                        "category": "Personal",
                        "entryType": "available",
                        "startTime": "16:00",
                        "endTime": "20:00",
                        "isRecurring": True,
                        "weekdays": ["mon", "wed"],
                        "startDate": "2026-12-21",
                        "visibility": "full",
                    },
                )
            )["statusCode"]
            == 201
        )
        assert (
            lh.lambda_handler(
                _jwt_event(
                    "POST",
                    "/api/schedules",
                    sub="sub-parent",
                    body={
                        "title": "Client Call",
                        "category": "Work",
                        "entryType": "busy",
                        "date": "2026-12-21",
                        "startTime": "17:30",
                        "endTime": "18:30",
                        "isRecurring": False,
                        "visibility": "full",
                    },
                )
            )["statusCode"]
            == 201
        )
        assert (
            lh.lambda_handler(
                _jwt_event(
                    "POST",
                    "/api/schedules",
                    sub="sub-parent",
                    body={
                        "title": "Private Morning Slot",
                        "category": "Personal",
                        "entryType": "available",
                        "date": "2026-12-22",
                        "startTime": "09:00",
                        "endTime": "11:00",
                        "isRecurring": False,
                        "visibility": "private",
                    },
                )
            )["statusCode"]
            == 201
        )

        # Query Mon 16:15-17:15 (inside 16:00-20:00, before 17:30 busy) -> Parent is Available, Child is Unknown
        ok_win = lh.lambda_handler(
            _jwt_event(
                "GET",
                "/api/availability",
                sub="sub-child",
                query_params={
                    "date": "2026-12-21",
                    "startTime": "16:15",
                    "endTime": "17:15",
                },
            )
        )
        assert ok_win["statusCode"] == 200
        ok_data = json.loads(ok_win["body"])
        by_id = {m["memberId"]: m for m in ok_data["members"]}

        assert by_id[parent["id"]]["status"] == "Available"
        assert by_id[child["id"]]["status"] == "Unknown"

        # Parent's available window MUST remain visible even though it overlaps the 17:30-18:30 Client Call,
        # AND the conflict must be flagged separately!
        p_avail = by_id[parent["id"]]["availableWindows"]
        assert len(p_avail) == 1  # Private morning slot hidden from child viewer
        assert p_avail[0]["title"] == "Evening Family Availability"
        assert p_avail[0]["hasConflict"] is True
        assert p_avail[0]["overlappingConflicts"][0]["title"] == "Client Call"
        assert len(by_id[parent["id"]]["busyCommitments"]) == 1
        assert by_id[parent["id"]]["busyCommitments"][0]["title"] == "Client Call"

        # Query Mon 17:45-18:15 (overlaps Client Call) -> Parent is Busy, available window STILL returned
        busy_win = json.loads(
            lh.lambda_handler(
                _jwt_event(
                    "GET",
                    "/api/availability",
                    sub="sub-parent",
                    query_params={
                        "date": "2026-12-21",
                        "startTime": "17:45",
                        "endTime": "18:15",
                    },
                )
            )["body"]
        )
        parent_self = next(m for m in busy_win["members"] if m["memberId"] == parent["id"])
        assert parent_self["status"] == "Busy"
        assert len(parent_self["availableWindows"]) == 2  # Owner sees private slot too
        assert any(w["title"] == "Evening Family Availability" and w["hasConflict"] for w in parent_self["availableWindows"])

        # Query Tue 09:30-10:30 as Child -> Parent's private available slot is hidden -> Unknown
        priv_check_child = json.loads(
            lh.lambda_handler(
                _jwt_event(
                    "GET",
                    "/api/availability",
                    sub="sub-child",
                    query_params={
                        "date": "2026-12-22",
                        "startTime": "09:30",
                        "endTime": "10:30",
                    },
                )
            )["body"]
        )
        p_from_child = next(m for m in priv_check_child["members"] if m["memberId"] == parent["id"])
        assert p_from_child["status"] == "Unknown"
    finally:
        lh._CONFIG, lh._REPO = old_cfg, old_repo


def test_aws_grocery_crud_persistence_isolation_and_permissions():
    table = FakeDynamoTable()
    cfg = _aws_config()
    _, old_cfg, old_repo = _with_aws_lambda(cfg, table)
    try:
        # Unauthenticated request must fail with 401
        unauth = lh.lambda_handler({"httpMethod": "GET", "path": "/api/groceries"})
        assert unauth["statusCode"] == 401

        # Create Household A (sub-a1 + sub-a2) and Household B (sub-b1)
        hh_a = json.loads(
            lh.lambda_handler(
                _jwt_event(
                    "POST",
                    "/api/households",
                    sub="sub-a1",
                    email="a1@test.com",
                    name="Adwaitha",
                    body={"name": "Household A"},
                )
            )["body"]
        )
        hh_a_id = hh_a["household"]["id"]
        member_a1 = hh_a["member"]

        member_a2 = json.loads(
            lh.lambda_handler(
                _jwt_event(
                    "POST",
                    "/api/households/join",
                    sub="sub-a2",
                    email="a2@test.com",
                    name="Rohan",
                    body={"inviteCode": hh_a["household"]["inviteCode"], "role": "Member"},
                )
            )["body"]
        )["member"]

        hh_b = json.loads(
            lh.lambda_handler(
                _jwt_event(
                    "POST",
                    "/api/households",
                    sub="sub-b1",
                    email="b1@test.com",
                    name="Meera",
                    body={"name": "Household B"},
                )
            )["body"]
        )
        hh_b_id = hh_b["household"]["id"]
        member_b1 = hh_b["member"]

        # 1. Create grocery item with full metadata (unit, priority, assignedToId, notes)
        create_resp = lh.lambda_handler(
            _jwt_event(
                "POST",
                "/api/groceries",
                sub="sub-a1",
                body={
                    "name": "A2 Organic Milk",
                    "quantity": "2",
                    "unit": "L",
                    "category": "Dairy",
                    "priority": "High",
                    "assignedToId": member_a2["id"],
                    "notes": "Morning farm pack",
                    "recurring": True,
                },
            )
        )
        assert create_resp["statusCode"] == 201
        created_data = json.loads(create_resp["body"])
        item = created_data["grocery"]
        assert item["householdId"] == hh_a_id
        assert item["unit"] == "L"
        assert item["priority"] == "High"
        assert item["assignedToId"] == member_a2["id"]
        assert item["createdById"] == member_a1["id"]
        assert item["purchased"] is False
        # Verify DynamoDB single-table PK/SK
        ddb_row = table.items[(f"HOUSEHOLD#{hh_a_id}", f"GROCERY#{item['id']}")]
        assert ddb_row["name"] == "A2 Organic Milk"

        # Reject assigning grocery item to a member outside the household
        bad_assign = lh.lambda_handler(
            _jwt_event(
                "POST",
                "/api/groceries",
                sub="sub-a1",
                body={
                    "name": "Apples",
                    "quantity": "1",
                    "unit": "kg",
                    "category": "Produce",
                    "assignedToId": member_b1["id"],
                },
            )
        )
        assert bad_assign["statusCode"] == 400

        # 2. Shared household retrieval across members (persisted in DynamoDB) & filter queries
        list_a2 = lh.lambda_handler(
            _jwt_event(
                "GET",
                "/api/groceries",
                sub="sub-a2",
                query_params={"category": "Dairy", "assignedToId": member_a2["id"]},
            )
        )
        assert list_a2["statusCode"] == 200
        assert len(json.loads(list_a2["body"])["groceries"]) == 1

        # Workspace hydration also includes persisted DynamoDB groceries
        ws_a2 = json.loads(
            lh.lambda_handler(_jwt_event("GET", "/api/workspace", sub="sub-a2"))["body"]
        )
        assert any(g["id"] == item["id"] for g in ws_a2["groceries"])

        # 3. Edit & purchase status toggle
        patch_resp = lh.lambda_handler(
            _jwt_event(
                "PATCH",
                f"/api/groceries/{item['id']}",
                sub="sub-a2",
                body={"purchased": True, "quantity": "3", "priority": "Medium"},
            )
        )
        assert patch_resp["statusCode"] == 200
        patched = json.loads(patch_resp["body"])["grocery"]
        assert patched["purchased"] is True
        assert patched["quantity"] == "3"
        assert patched["priority"] == "Medium"
        assert table.items[(f"HOUSEHOLD#{hh_a_id}", f"GROCERY#{item['id']}")]["purchased"] is True

        # 4. Household isolation: Household B cannot read, edit, or delete Household A's grocery item
        cross_list = lh.lambda_handler(
            _jwt_event(
                "GET",
                "/api/groceries",
                sub="sub-b1",
                headers={"Origin": "http://localhost:5173", "X-Household-Id": hh_a_id},
            )
        )
        assert cross_list["statusCode"] == 403

        cross_patch = lh.lambda_handler(
            _jwt_event(
                "PATCH",
                f"/api/groceries/{item['id']}",
                sub="sub-b1",
                body={"purchased": False},
            )
        )
        assert cross_patch["statusCode"] == 404

        cross_del = lh.lambda_handler(
            _jwt_event("DELETE", f"/api/groceries/{item['id']}", sub="sub-b1")
        )
        assert cross_del["statusCode"] == 404
        assert (f"HOUSEHOLD#{hh_a_id}", f"GROCERY#{item['id']}") in table.items

        # 5. Permission enforcement: invalid/unprivileged role cannot modify groceries
        saved_role = table.items[(f"HOUSEHOLD#{hh_b_id}", f"MEMBER#{member_b1['id']}")]["role"]
        table.items[(f"HOUSEHOLD#{hh_b_id}", f"MEMBER#{member_b1['id']}")]["role"] = "Guest"
        denied_perm = lh.lambda_handler(
            _jwt_event(
                "POST",
                "/api/groceries",
                sub="sub-b1",
                body={"name": "Bread", "quantity": "1", "category": "Bakery"},
            )
        )
        assert denied_perm["statusCode"] == 403
        table.items[(f"HOUSEHOLD#{hh_b_id}", f"MEMBER#{member_b1['id']}")]["role"] = saved_role

        # 6. Delete grocery item & verify DynamoDB removal
        del_resp = lh.lambda_handler(
            _jwt_event("DELETE", f"/api/groceries/{item['id']}", sub="sub-a1")
        )
        assert del_resp["statusCode"] == 200
        assert (f"HOUSEHOLD#{hh_a_id}", f"GROCERY#{item['id']}") not in table.items
    finally:
        lh._CONFIG, lh._REPO = old_cfg, old_repo


class _FakeS3Client:
    def __init__(self):
        self.objects: Dict[tuple, Dict[str, Any]] = {}
        self.deleted: List[tuple] = []

    def generate_presigned_url(self, ClientMethod: str, Params: Dict[str, Any], ExpiresIn: int = 300):
        bucket = Params["Bucket"]
        key = Params["Key"]
        return f"https://{bucket}.s3.ap-south-1.amazonaws.com/{key}?X-Amz-Method={ClientMethod}"

    def head_object(self, Bucket: str, Key: str):
        obj = self.objects.get((Bucket, Key))
        if not obj:
            raise RuntimeError("404 NotFound: NoSuchKey")
        return {
            "ContentLength": len(obj["body"]),
            "ContentType": obj["contentType"],
            "ETag": '"etag-123"',
        }

    def get_object(self, Bucket: str, Key: str):
        import io

        obj = self.objects.get((Bucket, Key))
        if not obj:
            raise RuntimeError("404 NotFound: NoSuchKey")
        return {
            "Body": io.BytesIO(obj["body"]),
            "ContentLength": len(obj["body"]),
            "ContentType": obj["contentType"],
            "ETag": '"etag-123"',
        }

    def delete_object(self, Bucket: str, Key: str):
        self.deleted.append((Bucket, Key))
        self.objects.pop((Bucket, Key), None)
        return {}


def _build_test_pdf_bytes(lines: List[str]) -> bytes:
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


def test_aws_bills_s3_presigned_upload_local_ocr_dynamodb_and_isolation(monkeypatch):
    from backend import integrations as integ

    table = FakeDynamoTable()
    cfg = AppConfig(
        mode="aws",
        aws_region="ap-south-1",
        dynamodb_table="GharWise",
        s3_bucket="gharwise-bills-bucket",
        bedrock_model_id="",
        bedrock_enabled=False,
        cognito_user_pool_id="ap-south-1_zxqdawfRE",
        cognito_app_client_id="3rgo95qfve9pj16tdidqgb9e5i",
        eventbridge_bus="",
        sns_topic_arn="",
        frontend_url="http://localhost:5173",
        cors_allowed_origins="http://localhost:5173",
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
    fake_s3 = _FakeS3Client()
    monkeypatch.setattr(integ, "_get_s3_client", lambda _cfg, s3_client=None: fake_s3)

    _, old_cfg, old_repo = _with_aws_lambda(cfg, table)
    try:
        # Health reports s3 and billOcr active when S3_DOCUMENTS_BUCKET is configured, and textract disabled
        health = json.loads(lh.lambda_handler({"httpMethod": "GET", "path": "/api/health"})["body"])
        assert health["awsServices"]["s3"] is True
        assert health["awsServices"]["textract"] is False
        assert health["awsServices"]["billOcr"] is True

        # Household A (Parent/Admin) + Child + Household B
        hh_a = json.loads(
            lh.lambda_handler(
                _jwt_event("POST", "/api/households", sub="sub-p", email="p@test.com", name="Adwaitha", body={"name": "Sharma"})
            )["body"]
        )
        hh_a_id = hh_a["household"]["id"]
        lh.lambda_handler(
            _jwt_event(
                "POST",
                "/api/households/join",
                sub="sub-c",
                email="c@test.com",
                name="Aarav",
                body={"inviteCode": hh_a["household"]["inviteCode"], "role": "Child"},
            )
        )
        lh.lambda_handler(
            _jwt_event("POST", "/api/households", sub="sub-b", email="b@test.com", name="Meera", body={"name": "Patel"})
        )

        # Raw-text /api/bills/extract MUST NOT fall back to local demo extractor in AWS mode
        fallback_blocked = lh.lambda_handler(
            _jwt_event(
                "POST",
                "/api/bills/extract",
                sub="sub-p",
                body={"filename": "Sample.pdf", "rawText": "Tata Power ₹2890 Due 2026-12-28"},
            )
        )
        assert fallback_blocked["statusCode"] == 400

        # Child cannot access bills routes (RBAC)
        child_denied = lh.lambda_handler(_jwt_event("GET", "/api/bills", sub="sub-c"))
        assert child_denied["statusCode"] == 403

        # 1. Generate S3 presigned upload URL for Sample_Utility_Bill.pdf
        up_resp = lh.lambda_handler(
            _jwt_event(
                "POST",
                "/api/bills/upload-url",
                sub="sub-p",
                body={
                    "filename": "Sample_Utility_Bill.pdf",
                    "contentType": "application/pdf",
                    "fileSize": 102400,
                },
            )
        )
        assert up_resp["statusCode"] == 200
        up_data = json.loads(up_resp["body"])
        assert up_data["s3Key"].startswith(f"households/{hh_a_id}/bills/")
        assert "X-Amz-Method=put_object" in up_data["uploadUrl"]

        # 2. Calling /api/bills/process BEFORE S3 upload completes returns 404 (verifies S3 first)
        missing_obj = lh.lambda_handler(
            _jwt_event(
                "POST",
                "/api/bills/process",
                sub="sub-p",
                body={
                    "billId": up_data["billId"],
                    "s3Key": up_data["s3Key"],
                    "filename": "Sample_Utility_Bill.pdf",
                    "recurring": True,
                },
            )
        )
        assert missing_obj["statusCode"] == 404

        sample_pdf_bytes = _build_test_pdf_bytes(
            [
                "Tata Power Electricity Statement",
                "Bill Date: 2026-12-05",
                "Due Date: 2026-12-28",
                "Amount Due: Rs. 3,420.50",
            ]
        )

        # Simulate browser PUT upload of actual PDF to S3 presigned URL
        fake_s3.objects[("gharwise-bills-bucket", up_data["s3Key"])] = {
            "body": sample_pdf_bytes,
            "contentType": "application/pdf",
        }

        # 3. Process actual S3 PDF via open-source extractor & persist to DynamoDB (no Textract)
        proc_resp = lh.lambda_handler(
            _jwt_event(
                "POST",
                "/api/bills/process",
                sub="sub-p",
                body={
                    "billId": up_data["billId"],
                    "s3Key": up_data["s3Key"],
                    "filename": "Sample_Utility_Bill.pdf",
                    "recurring": True,
                },
            )
        )
        assert proc_resp["statusCode"] == 201
        proc_data = json.loads(proc_resp["body"])
        saved = proc_data["bill"]
        assert saved["s3Key"] == up_data["s3Key"]
        assert saved["extractionMethod"].startswith("Local OCR (PDF Text")
        assert saved["amount"] == 3420.5
        assert saved["dueDate"] == "2026-12-28"
        assert saved["billingDate"] == "2026-12-05"
        assert saved["provider"] == "Tata Power"
        assert saved["category"] == "Electricity"
        assert (f"HOUSEHOLD#{hh_a_id}", f"BILL#{saved['id']}") in table.items
        assert proc_data["breakdown"]["upcomingTotal"] == 3420.5

        # 4. Recurring bill deduplication: processing same recurring provider/month/amount updates rather than duplicating
        up2 = json.loads(
            lh.lambda_handler(
                _jwt_event(
                    "POST",
                    "/api/bills/upload-url",
                    sub="sub-p",
                    body={"filename": "tata-power-copy.pdf", "contentType": "application/pdf", "fileSize": 4096},
                )
            )["body"]
        )
        fake_s3.objects[("gharwise-bills-bucket", up2["s3Key"])] = {
            "body": sample_pdf_bytes,
            "contentType": "application/pdf",
        }
        dup_resp = lh.lambda_handler(
            _jwt_event(
                "POST",
                "/api/bills/process",
                sub="sub-p",
                body={
                    "billId": up2["billId"],
                    "s3Key": up2["s3Key"],
                    "filename": "tata-power-copy.pdf",
                    "recurring": True,
                },
            )
        )
        assert dup_resp["statusCode"] == 200
        dup_data = json.loads(dup_resp["body"])
        assert dup_data["duplicateMerged"] is True
        assert dup_data["bill"]["id"] == saved["id"]

        # 5. Household B cannot download, process Household A's S3 key, patch, or delete Household A's bill
        cross_s3 = lh.lambda_handler(
            _jwt_event(
                "POST",
                "/api/bills/process",
                sub="sub-b",
                body={"s3Key": up_data["s3Key"], "filename": "Sample_Utility_Bill.pdf"},
            )
        )
        assert cross_s3["statusCode"] == 403

        cross_dl = lh.lambda_handler(
            _jwt_event("GET", f"/api/bills/{saved['id']}/download-url", sub="sub-b")
        )
        assert cross_dl["statusCode"] == 404

        # 6. Household A can get download URL, mark Paid, list monthly breakdown, and delete (+ S3 cleanup)
        dl_ok = json.loads(
            lh.lambda_handler(
                _jwt_event("GET", f"/api/bills/{saved['id']}/download-url", sub="sub-p")
            )["body"]
        )
        assert "X-Amz-Method=get_object" in dl_ok["downloadUrl"]

        paid_ok = json.loads(
            lh.lambda_handler(
                _jwt_event("PATCH", f"/api/bills/{saved['id']}", sub="sub-p", body={"status": "Paid"})
            )["body"]
        )
        assert paid_ok["bill"]["status"] == "Paid"
        assert paid_ok["breakdown"]["paidTotal"] == 3420.5

        list_ok = json.loads(lh.lambda_handler(_jwt_event("GET", "/api/bills", sub="sub-p"))["body"])
        assert len(list_ok["bills"]) == 1
        assert list_ok["breakdown"]["months"][0]["month"] == "2026-12"

        del_ok = lh.lambda_handler(_jwt_event("DELETE", f"/api/bills/{saved['id']}", sub="sub-p"))
        assert del_ok["statusCode"] == 200
        assert (f"HOUSEHOLD#{hh_a_id}", f"BILL#{saved['id']}") not in table.items
        assert len(fake_s3.deleted) >= 1
    finally:
        lh._CONFIG, lh._REPO = old_cfg, old_repo


def test_s3_presigned_upload_and_download_use_regional_sigv4_virtual_endpoint(monkeypatch):
    from urllib.parse import parse_qs, urlparse
    from backend import integrations as integ
    from backend.config import load_config

    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "AKIAIOSFODNN7EXAMPLE")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY")
    monkeypatch.delenv("AWS_SESSION_TOKEN", raising=False)
    monkeypatch.setenv("GHARWISE_MODE", "aws")
    monkeypatch.setenv("AWS_REGION", "")
    monkeypatch.delenv("AWS_DEFAULT_REGION", raising=False)
    monkeypatch.setenv("DYNAMODB_TABLE_NAME", "GharWise")
    monkeypatch.setenv("S3_DOCUMENTS_BUCKET", "gharwise-bills-570636512450-ap-south-1-an")

    cfg = load_config()
    assert cfg.aws_region == "ap-south-1"

    client = integ._get_s3_client(cfg)
    assert client.meta.region_name == "ap-south-1"
    assert client.meta.endpoint_url == "https://s3.ap-south-1.amazonaws.com"
    assert client.meta.config.signature_version == "s3v4"
    assert (client.meta.config.s3 or {}).get("addressing_style") == "virtual"

    up = integ.create_bill_presigned_upload(
        household_id="hh-123",
        filename="Sample_Utility_Bill.pdf",
        content_type="application/pdf",
        config=cfg,
        file_size=4096,
        bill_id="bil-test123",
    )
    assert up["s3Key"] == "households/hh-123/bills/bil-test123/Sample_Utility_Bill.pdf"
    parsed_up = urlparse(up["uploadUrl"])
    assert parsed_up.scheme == "https"
    assert parsed_up.netloc == "gharwise-bills-570636512450-ap-south-1-an.s3.ap-south-1.amazonaws.com"
    assert parsed_up.path == "/households/hh-123/bills/bil-test123/Sample_Utility_Bill.pdf"
    qs_up = parse_qs(parsed_up.query)
    assert qs_up["X-Amz-Algorithm"] == ["AWS4-HMAC-SHA256"]
    assert "ap-south-1/s3/aws4_request" in qs_up["X-Amz-Credential"][0]
    assert "content-type" in qs_up["X-Amz-SignedHeaders"][0]

    # Verify download URL uses the exact same regional SigV4 client configuration
    monkeypatch.setattr(
        client,
        "head_object",
        lambda Bucket, Key: {
            "ContentLength": 4096,
            "ContentType": "application/pdf",
            "ETag": '"etag-1"',
        },
    )
    dl = integ.create_bill_presigned_download(
        household_id="hh-123",
        s3_key=up["s3Key"],
        config=cfg,
        s3_client=client,
    )
    parsed_dl = urlparse(dl["downloadUrl"])
    assert parsed_dl.scheme == "https"
    assert parsed_dl.netloc == "gharwise-bills-570636512450-ap-south-1-an.s3.ap-south-1.amazonaws.com"
    assert parsed_dl.path == "/households/hh-123/bills/bil-test123/Sample_Utility_Bill.pdf"
    qs_dl = parse_qs(parsed_dl.query)
    assert qs_dl["X-Amz-Algorithm"] == ["AWS4-HMAC-SHA256"]
    assert "ap-south-1/s3/aws4_request" in qs_dl["X-Amz-Credential"][0]


def test_aws_bills_tesseract_image_and_scanned_pdf_ocr_no_demo_fallback(monkeypatch):
    import io
    import pytest
    from PIL import Image
    from backend import integrations as integ

    cfg = AppConfig(
        mode="aws",
        aws_region="ap-south-1",
        dynamodb_table="GharWise",
        s3_bucket="gharwise-bills-bucket",
        bedrock_model_id="",
        bedrock_enabled=False,
        cognito_user_pool_id="ap-south-1_zxqdawfRE",
        cognito_app_client_id="3rgo95qfve9pj16tdidqgb9e5i",
        eventbridge_bus="",
        sns_topic_arn="",
        frontend_url="http://localhost:5173",
        cors_allowed_origins="http://localhost:5173",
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

    fake_s3 = _FakeS3Client()
    buf = io.BytesIO()
    Image.new("RGB", (120, 40), color=(255, 255, 255)).save(buf, format="PNG")
    png_bytes = buf.getvalue()

    img_key = "households/hh-1/bills/bil-img1/adani-bill.png"
    fake_s3.objects[("gharwise-bills-bucket", img_key)] = {
        "body": png_bytes,
        "contentType": "image/png",
    }

    # 1. Representative OCR output from a scanned Adani Electricity image bill
    ocr_result = integ.extract_bill_from_s3_ocr(
        household_id="hh-1",
        s3_key=img_key,
        filename="adani-bill.png",
        config=cfg,
        s3_client=fake_s3,
        ocr_runner=lambda _img: (
            "Adani Electricity Mumbai Ltd\n"
            "Tax Invoice\n"
            "Invoice Date: 03 Dec 2026\n"
            "Last Date of Payment: 22 Dec 2026\n"
            "Total Amount Payable: INR 2,145.75\n"
        ),
    )
    assert ocr_result["provider"] == "Adani Electricity"
    assert ocr_result["billType"] == "Electricity"
    assert ocr_result["amount"] == 2145.75
    assert ocr_result["billingDate"] == "2026-12-03"
    assert ocr_result["dueDate"] == "2026-12-22"
    assert ocr_result["extractionMethod"] == "Local OCR (Tesseract OCR (Image))"

    # 2. Scanned PDF (zero embedded text) falls back to PDF image rendering + Tesseract OCR
    scanned_pdf_key = "households/hh-1/bills/bil-scan1/jiofiber-scan.pdf"
    fake_s3.objects[("gharwise-bills-bucket", scanned_pdf_key)] = {
        "body": b"%PDF-1.4\n%scanned-image-only\n%%EOF\n",
        "contentType": "application/pdf",
    }
    monkeypatch.setattr(
        integ,
        "_extract_pdf_images_for_ocr",
        lambda _b: [Image.new("RGB", (100, 40), color=(255, 255, 255))],
    )
    scanned_result = integ.extract_bill_from_s3_ocr(
        household_id="hh-1",
        s3_key=scanned_pdf_key,
        filename="jiofiber-scan.pdf",
        config=cfg,
        s3_client=fake_s3,
        ocr_runner=lambda _img: (
            "JioFiber Home Broadband\n"
            "Statement Date: 2026-12-01\n"
            "Due Date: 2026-12-20\n"
            "Amount Due: Rs. 1,179.00\n"
        ),
    )
    assert scanned_result["provider"] == "JioFiber"
    assert scanned_result["billType"] == "Internet"
    assert scanned_result["amount"] == 1179.0
    assert scanned_result["billingDate"] == "2026-12-01"
    assert scanned_result["dueDate"] == "2026-12-20"
    assert scanned_result["extractionMethod"] == "Local OCR (Tesseract OCR (Scanned PDF))"

    # 3. Missing amount in actual uploaded PDF raises explicit 422 (never fabricates demo text/amount)
    no_amt_key = "households/hh-1/bills/bil-noamt/notice.pdf"
    fake_s3.objects[("gharwise-bills-bucket", no_amt_key)] = {
        "body": _build_test_pdf_bytes(["Tata Power Notice", "Scheduled Maintenance Only"]),
        "contentType": "application/pdf",
    }
    with pytest.raises(integ.BillIntegrationError) as exc_422:
        integ.extract_bill_from_s3_ocr(
            household_id="hh-1",
            s3_key=no_amt_key,
            filename="notice.pdf",
            config=cfg,
            s3_client=fake_s3,
        )
    assert exc_422.value.status_code == 422

    # 4. Missing Tesseract binary in runtime raises explicit 503 (never falls back to demo text)
    monkeypatch.setattr(integ, "_resolve_tesseract_cmd", lambda: None)
    with pytest.raises(integ.BillIntegrationError) as exc_503:
        integ.extract_bill_from_s3_ocr(
            household_id="hh-1",
            s3_key=img_key,
            filename="adani-bill.png",
            config=cfg,
            s3_client=fake_s3,
        )
    assert exc_503.value.status_code in (503, 422)


def test_aws_event_task_patch_suggestion_persistence_and_coordinate_privacy():
    table = FakeDynamoTable()
    cfg = _aws_config(bedrock_enabled=False)
    repo, old_cfg, old_repo = _with_aws_lambda(cfg, table)
    try:
        # Household: Admin founder + Member + Child
        hh_resp = json.loads(
            lh.lambda_handler(
                _jwt_event(
                    "POST",
                    "/api/households",
                    sub="sub-admin",
                    email="admin@gharwise.test",
                    name="Priya",
                    body={"name": "Sharma Home"},
                )
            )["body"]
        )
        hh = hh_resp["household"]
        admin = hh_resp["member"]

        member = json.loads(
            lh.lambda_handler(
                _jwt_event(
                    "POST",
                    "/api/households/join",
                    sub="sub-member",
                    email="vikram@gharwise.test",
                    name="Vikram",
                    body={"inviteCode": hh["inviteCode"], "role": "Member"},
                )
            )["body"]
        )["member"]

        child = json.loads(
            lh.lambda_handler(
                _jwt_event(
                    "POST",
                    "/api/households/join",
                    sub="sub-child",
                    email="child@gharwise.test",
                    name="Child",
                    body={"inviteCode": hh["inviteCode"], "role": "Child"},
                )
            )["body"]
        )["member"]
        assert child["role"] == "Member"
        child_promoted = lh.lambda_handler(_jwt_event(
            "PATCH", f"/api/members/{child['id']}", sub="sub-admin", body={"role": "Child"},
        ))
        assert child_promoted["statusCode"] == 200
        child = json.loads(child_promoted["body"])["member"]

        # --- Events PATCH ---
        event = json.loads(
            lh.lambda_handler(
                _jwt_event(
                    "POST",
                    "/api/events",
                    sub="sub-admin",
                    body={
                        "title": "Parent-Teacher Meeting",
                        "date": "2026-12-21",
                        "startTime": "10:00",
                        "endTime": "11:00",
                        "memberId": admin["id"],
                        "category": "Appointment",
                    },
                )
            )["body"]
        )["event"]

        # Admin reschedules event -> 200
        patch_ok = lh.lambda_handler(
            _jwt_event(
                "PATCH",
                f"/api/events/{event['id']}",
                sub="sub-admin",
                body={"startTime": "14:00", "endTime": "15:00", "location": "School"},
            )
        )
        assert patch_ok["statusCode"] == 200
        patched_event = json.loads(patch_ok["body"])["event"]
        assert patched_event["startTime"] == "14:00"
        assert patched_event["location"] == "School"

        # Member (not owner, no edit_any_event) -> 403
        denied = lh.lambda_handler(
            _jwt_event(
                "PATCH",
                f"/api/events/{event['id']}",
                sub="sub-member",
                body={"title": "Hijacked"},
            )
        )
        assert denied["statusCode"] == 403

        # Child -> 403
        child_denied = lh.lambda_handler(
            _jwt_event(
                "PATCH",
                f"/api/events/{event['id']}",
                sub="sub-child",
                body={"title": "Hijacked"},
            )
        )
        assert child_denied["statusCode"] == 403

        # Member cannot reassign even on own event
        own_ev = json.loads(
            lh.lambda_handler(
                _jwt_event(
                    "POST",
                    "/api/events",
                    sub="sub-member",
                    body={
                        "title": "Vikram Errand",
                        "date": "2026-12-22",
                        "startTime": "09:00",
                        "endTime": "10:00",
                    },
                )
            )["body"]
        )["event"]
        reassign_denied = lh.lambda_handler(
            _jwt_event(
                "PATCH",
                f"/api/events/{own_ev['id']}",
                sub="sub-member",
                body={"assignedToId": admin["id"]},
            )
        )
        assert reassign_denied["statusCode"] == 403

        # Admin CAN reassign ownership fields
        reassign_ok = lh.lambda_handler(
            _jwt_event(
                "PATCH",
                f"/api/events/{event['id']}",
                sub="sub-admin",
                body={"assignedToId": member["id"], "status": "Needs Driver"},
            )
        )
        assert reassign_ok["statusCode"] == 200
        assert json.loads(reassign_ok["body"])["event"]["assignedToId"] == member["id"]

        # Conflict rejection: admin has another event 16:00-17:00 same day
        lh.lambda_handler(
            _jwt_event(
                "POST",
                "/api/events",
                sub="sub-admin",
                body={
                    "title": "Doctor Appointment",
                    "date": "2026-12-21",
                    "startTime": "16:00",
                    "endTime": "17:00",
                    "memberId": admin["id"],
                },
            )
        )
        conflict_resp = lh.lambda_handler(
            _jwt_event(
                "PATCH",
                f"/api/events/{event['id']}",
                sub="sub-admin",
                body={
                    "memberId": admin["id"],
                    "date": "2026-12-21",
                    "startTime": "16:30",
                    "endTime": "17:30",
                },
            )
        )
        assert conflict_resp["statusCode"] == 409
        conflict_body = json.loads(conflict_resp["body"])
        assert conflict_body["conflicts"]

        # Invalid payload -> 400
        bad_resp = lh.lambda_handler(
            _jwt_event(
                "PATCH",
                f"/api/events/{event['id']}",
                sub="sub-admin",
                body={"visibility": "everyone"},
            )
        )
        assert bad_resp["statusCode"] == 400

        # --- Tasks PATCH ---
        task = json.loads(
            lh.lambda_handler(
                _jwt_event(
                    "POST",
                    "/api/tasks",
                    sub="sub-admin",
                    body={
                        "title": "Buy groceries",
                        "assignedToId": member["id"],
                        "dueDate": "2026-12-25",
                        "priority": "High",
                    },
                )
            )["body"]
        )["task"]

        # Assignee (Member) can mark Completed
        done_resp = lh.lambda_handler(
            _jwt_event(
                "PATCH",
                f"/api/tasks/{task['id']}",
                sub="sub-member",
                body={"status": "Completed"},
            )
        )
        assert done_resp["statusCode"] == 200
        assert json.loads(done_resp["body"])["task"]["status"] == "Completed"
        refreshed_task = next(t for t in repo.get_household_bundle(hh["id"])["tasks"] if t["id"] == task["id"])
        assert refreshed_task["status"] == "Completed"
        workspace_refresh = lh.lambda_handler(_jwt_event("GET", "/api/workspace", sub="sub-member"))
        refreshed_workspace_tasks = json.loads(workspace_refresh["body"])["tasks"]
        assert next(t for t in refreshed_workspace_tasks if t["id"] == task["id"])["status"] == "Completed"

        # Assignee cannot reassign -> 403
        reassign_task_denied = lh.lambda_handler(
            _jwt_event(
                "PATCH",
                f"/api/tasks/{task['id']}",
                sub="sub-member",
                body={"assignedToId": admin["id"]},
            )
        )
        assert reassign_task_denied["statusCode"] == 403

        # Unrelated Child cannot modify -> 403
        child_task_denied = lh.lambda_handler(
            _jwt_event(
                "PATCH",
                f"/api/tasks/{task['id']}",
                sub="sub-child",
                body={"status": "Pending"},
            )
        )
        assert child_task_denied["statusCode"] == 403

        # Admin (assign_any_task) CAN reassign
        task_reassign = lh.lambda_handler(
            _jwt_event(
                "PATCH",
                f"/api/tasks/{task['id']}",
                sub="sub-admin",
                body={"assignedToId": child["id"]},
            )
        )
        assert task_reassign["statusCode"] == 200
        assert json.loads(task_reassign["body"])["task"]["assignedToId"] == child["id"]

        # --- Task DELETE is household-scoped and enforces task RBAC ---
        deletable_task = json.loads(lh.lambda_handler(
            _jwt_event("POST", "/api/tasks", sub="sub-admin", body={
                "title": "Delete permission check", "assignedToId": admin["id"],
                "dueDate": "2026-12-25", "priority": "Medium",
            })
        )["body"])["task"]
        child_delete_denied = lh.lambda_handler(_jwt_event(
            "DELETE", f"/api/tasks/{deletable_task['id']}", sub="sub-child"
        ))
        assert child_delete_denied["statusCode"] == 403
        assert any(t["id"] == deletable_task["id"] for t in repo.get_household_bundle(hh["id"])["tasks"])

        child_assigned_task = json.loads(lh.lambda_handler(
            _jwt_event("POST", "/api/tasks", sub="sub-admin", body={
                "title": "Child assigned task", "assignedToId": child["id"],
                "dueDate": "2026-12-25", "priority": "Medium",
            })
        )["body"])["task"]
        assigned_child_delete_denied = lh.lambda_handler(_jwt_event(
            "DELETE", f"/api/tasks/{child_assigned_task['id']}", sub="sub-child"
        ))
        assert assigned_child_delete_denied["statusCode"] == 403
        assert any(t["id"] == child_assigned_task["id"] for t in repo.get_household_bundle(hh["id"])["tasks"])

        member_delete_denied = lh.lambda_handler(_jwt_event(
            "DELETE", f"/api/tasks/{deletable_task['id']}", sub="sub-member"
        ))
        assert member_delete_denied["statusCode"] == 403

        admin_delete = lh.lambda_handler(_jwt_event(
            "DELETE", f"/api/tasks/{deletable_task['id']}", sub="sub-admin"
        ))
        assert admin_delete["statusCode"] == 200
        assert json.loads(admin_delete["body"])["deleted"] is True
        assert not any(t["id"] == deletable_task["id"] for t in repo.get_household_bundle(hh["id"])["tasks"])
        missing_delete = lh.lambda_handler(_jwt_event(
            "DELETE", f"/api/tasks/{deletable_task['id']}", sub="sub-admin"
        ))
        assert missing_delete["statusCode"] == 404

        # --- Suggestion confirm persists relatedEventId ---
        driver_event = {
            "id": "evt-driver-1",
            "householdId": hh["id"],
            "title": "School Pickup",
            "memberId": admin["id"],
            "assignedToId": None,
            "date": "2026-12-23",
            "startTime": "15:00",
            "endTime": "15:30",
            "category": "Family",
            "recurrence": "none",
            "reminderMinutes": 15,
            "visibility": "full",
            "status": "Needs Driver",
        }
        repo.put_entity("events", driver_event, "EVENT")
        suggestion = {
            "id": "sug-1",
            "householdId": hh["id"],
            "title": "Drive School Pickup",
            "summary": "Need a driver",
            "recommendedMemberId": member["id"],
            "relatedEventId": "evt-driver-1",
            "date": "2026-12-23",
            "startTime": "15:00",
            "endTime": "15:30",
            "status": "pending",
            "reasoning": ["test"],
            "createdAt": "2026-12-20T00:00:00Z",
        }
        repo.put_entity("suggestions", suggestion, "SUGGESTION")

        confirm_resp = lh.lambda_handler(
            _jwt_event(
                "POST",
                "/api/suggestions/confirm",
                sub="sub-admin",
                body={"suggestionId": "sug-1", "decision": "accept"},
            )
        )
        assert confirm_resp["statusCode"] == 200
        confirm_body = json.loads(confirm_resp["body"])
        assert confirm_body["updatedEvent"]["assignedToId"] == member["id"]
        assert confirm_body["updatedEvent"]["status"] == "Confirmed"

        persisted = repo.get_household_bundle(hh["id"])
        stored_event = next(e for e in persisted["events"] if e["id"] == "evt-driver-1")
        assert stored_event["assignedToId"] == member["id"]
        assert stored_event["status"] == "Confirmed"

        suggestion2 = {**suggestion, "id": "sug-2", "status": "pending"}
        repo.put_entity("suggestions", suggestion2, "SUGGESTION")
        denied_reassign = lh.lambda_handler(
            _jwt_event(
                "POST",
                "/api/suggestions/confirm",
                sub="sub-member",
                body={"suggestionId": "sug-2", "decision": "modify", "assignedToId": admin["id"]},
            )
        )
        assert denied_reassign["statusCode"] == 403
        pending_again = next(s for s in repo.get_household_bundle(hh["id"])["suggestions"] if s["id"] == "sug-2")
        assert pending_again["status"] == "pending"

        # --- Coordinate privacy: private 'available' schedule must not leak ---
        priv_resp = lh.lambda_handler(
            _jwt_event(
                "POST",
                "/api/schedules",
                sub="sub-member",
                body={
                    "title": "Secret Available Window",
                    "category": "Personal",
                    "entryType": "available",
                    "date": "2026-12-24",
                    "startTime": "19:00",
                    "endTime": "21:00",
                    "visibility": "private",
                },
            )
        )
        assert priv_resp["statusCode"] == 201

        coord_private = json.loads(
            lh.lambda_handler(
                _jwt_event(
                    "POST",
                    "/api/ai/coordinate",
                    sub="sub-admin",
                    body={
                        "instruction": "Who can pick up groceries at 7:00 PM?",
                        "referenceDate": "2026-12-24",
                    },
                )
            )["body"]
        )
        # Private availability is invisible to Admin -> nobody has confirmed availability
        assert coord_private.get("recommendedMemberId") != member["id"]
        assert coord_private["intent"] == "availability_unknown"
        assert "Secret Available Window" not in json.dumps(coord_private)

        # Control: member flips visibility to 'full' -> now recommendable
        sched_id = json.loads(priv_resp["body"])["schedule"]["id"]
        lh.lambda_handler(
            _jwt_event(
                "PATCH",
                f"/api/schedules/{sched_id}",
                sub="sub-member",
                body={"visibility": "full"},
            )
        )
        coord_public = json.loads(
            lh.lambda_handler(
                _jwt_event(
                    "POST",
                    "/api/ai/coordinate",
                    sub="sub-admin",
                    body={
                        "instruction": "Who can pick up groceries at 7:00 PM?",
                        "referenceDate": "2026-12-24",
                    },
                )
            )["body"]
        )
        assert coord_public["intent"] == "coordinate_assignment"
        assert coord_public["recommendedMemberId"] == member["id"]
    finally:
        lh._CONFIG, lh._REPO = old_cfg, old_repo


def test_aws_ai_suggestions_scan_persistence_idempotency_and_rbac():
    table = FakeDynamoTable()
    cfg = _aws_config(bedrock_enabled=False)
    repo, old_cfg, old_repo = _with_aws_lambda(cfg, table)
    try:
        hh_resp = json.loads(
            lh.lambda_handler(
                _jwt_event(
                    "POST",
                    "/api/households",
                    sub="sub-admin",
                    email="admin@gharwise.test",
                    name="Priya",
                    body={"name": "Scan Home"},
                )
            )["body"]
        )
        hh = hh_resp["household"]
        admin = hh_resp["member"]
        member = json.loads(
            lh.lambda_handler(
                _jwt_event(
                    "POST",
                    "/api/households/join",
                    sub="sub-member",
                    email="vikram@gharwise.test",
                    name="Vikram",
                    body={"inviteCode": hh["inviteCode"], "role": "Member"},
                )
            )["body"]
        )["member"]

        # Seed: Needs Driver event tomorrow + member declares availability covering it
        tomorrow = "2026-12-21"
        repo.put_entity(
            "events",
            {
                "id": "evt-scan-1",
                "householdId": hh["id"],
                "title": "Society Function Pickup",
                "memberId": admin["id"],
                "assignedToId": None,
                "date": tomorrow,
                "startTime": "17:00",
                "endTime": "17:30",
                "category": "Family",
                "recurrence": "none",
                "reminderMinutes": 15,
                "visibility": "full",
                "status": "Needs Driver",
            },
            "EVENT",
        )
        lh.lambda_handler(
            _jwt_event(
                "POST",
                "/api/schedules",
                sub="sub-member",
                body={
                    "title": "Free evening",
                    "category": "Personal",
                    "entryType": "available",
                    "date": tomorrow,
                    "startTime": "16:00",
                    "endTime": "19:00",
                    "visibility": "full",
                },
            )
        )

        # First scan creates a persisted suggestion
        scan1 = lh.lambda_handler(
            _jwt_event(
                "POST",
                "/api/ai/suggestions/scan",
                sub="sub-admin",
                body={"referenceDate": "2026-12-20", "horizonDays": 14},
            )
        )
        assert scan1["statusCode"] == 200
        scan1_body = json.loads(scan1["body"])
        assert scan1_body["created"] >= 1
        sug = next(s for s in scan1_body["suggestions"] if s["kind"] == "event_assignee")
        assert sug["relatedEventId"] == "evt-scan-1"
        assert sug["recommendedMemberId"] == member["id"]
        assert sug["status"] == "pending"
        assert sug["dedupeKey"].startswith("event_assignee:")

        # Persisted in DynamoDB as SUGGESTION entity
        persisted = repo.get_household_bundle(hh["id"])
        stored = next(s for s in persisted["suggestions"] if s["id"] == sug["id"])
        assert stored["dedupeKey"] == sug["dedupeKey"]

        # Second scan is idempotent - no duplicates
        scan2 = lh.lambda_handler(
            _jwt_event(
                "POST",
                "/api/ai/suggestions/scan",
                sub="sub-admin",
                body={"referenceDate": "2026-12-20"},
            )
        )
        assert json.loads(scan2["body"])["created"] == 0

        # Member role also holds use_ai_coordinator -> scan allowed
        scan_member = lh.lambda_handler(
            _jwt_event(
                "POST",
                "/api/ai/suggestions/scan",
                sub="sub-member",
                body={"referenceDate": "2026-12-20"},
            )
        )
        assert scan_member["statusCode"] == 200
        assert json.loads(scan_member["body"])["created"] == 0

        # Unauthenticated -> 401
        no_jwt = lh.lambda_handler(
            {"httpMethod": "POST", "path": "/api/ai/suggestions/scan", "headers": {}}
        )
        assert no_jwt["statusCode"] == 401
    finally:
        lh._CONFIG, lh._REPO = old_cfg, old_repo


def test_aws_family_profile_preferences_privacy_and_notification_persistence():
    table = FakeDynamoTable()
    cfg = _aws_config()
    repo, old_cfg, old_repo = _with_aws_lambda(cfg, table)
    try:
        created = json.loads(lh.lambda_handler(_jwt_event(
            "POST", "/api/households", sub="family-admin", name="Admin",
            body={"name": "Family API Home"},
        ))["body"])
        household = created["household"]
        admin = created["member"]
        joined = json.loads(lh.lambda_handler(_jwt_event(
            "POST", "/api/households/join", sub="family-member", name="Member",
            body={"inviteCode": household["inviteCode"], "role": "Admin"},
        ))["body"])
        member = joined["member"]
        assert member["role"] == "Member"

        last_admin = lh.lambda_handler(_jwt_event(
            "PATCH", f"/api/members/{admin['id']}", sub="family-admin", body={"role": "Parent"},
        ))
        assert last_admin["statusCode"] == 409
        invalid_role = lh.lambda_handler(_jwt_event(
            "PATCH", f"/api/members/{member['id']}", sub="family-admin", body={"role": "Owner"},
        ))
        assert invalid_role["statusCode"] == 400
        unauthorized_role = lh.lambda_handler(_jwt_event(
            "PATCH", f"/api/members/{admin['id']}", sub="family-member", body={"role": "Admin"},
        ))
        assert unauthorized_role["statusCode"] == 403

        visibility = lh.lambda_handler(_jwt_event(
            "PATCH", f"/api/members/{member['id']}", sub="family-member",
            body={"scheduleVisibility": "private"},
        ))
        assert visibility["statusCode"] == 200
        other_visibility = lh.lambda_handler(_jwt_event(
            "PATCH", f"/api/members/{admin['id']}", sub="family-member",
            body={"scheduleVisibility": "private"},
        ))
        assert other_visibility["statusCode"] == 403

        profile = lh.lambda_handler(_jwt_event(
            "PATCH", "/api/profile", sub="family-member", body={"displayName": "New Name"},
        ))
        assert profile["statusCode"] == 200
        invalid_profile = lh.lambda_handler(_jwt_event(
            "PATCH", "/api/profile", sub="family-member", body={"displayName": " "},
        ))
        assert invalid_profile["statusCode"] == 400
        prefs = {"dateFormat": "YYYY-MM-DD", "timeFormat": "24h", "notifications": {"reminders": False}}
        saved_preferences = lh.lambda_handler(_jwt_event(
            "PATCH", "/api/profile/preferences", sub="family-member", body={"preferences": prefs},
        ))
        assert saved_preferences["statusCode"] == 200
        assert json.loads(saved_preferences["body"])["member"]["preferences"]["timeFormat"] == "24h"

        notification = {"id": "not-family", "householdId": household["id"], "title": "Hello", "message": "Test", "type": "task", "read": False, "channel": "in-app", "createdAt": "now"}
        repo.put_entity("notifications", notification, "NOTIFICATION")
        marked = lh.lambda_handler(_jwt_event("POST", "/api/notifications/read", sub="family-member"))
        assert marked["statusCode"] == 200
        stored = repo.get_entity("notifications", household["id"], "not-family", "NOTIFICATION")
        assert stored["readBy"] == [member["id"]]

        changed_role = lh.lambda_handler(_jwt_event(
            "PATCH", f"/api/members/{member['id']}", sub="family-admin", body={"role": "Child"},
        ))
        assert changed_role["statusCode"] == 200
        child_task = lh.lambda_handler(_jwt_event(
            "POST", "/api/tasks", sub="family-member",
            body={"title": "Should be denied", "assignedToId": member["id"]},
        ))
        assert child_task["statusCode"] == 403
    finally:
        lh._CONFIG, lh._REPO = old_cfg, old_repo


def test_aws_tara_memory_and_conversation_endpoints_enforce_owner_and_household_scope():
    table = FakeDynamoTable()
    cfg = _aws_config()
    repo, old_cfg, old_repo = _with_aws_lambda(cfg, table)
    try:
        created = json.loads(lh.lambda_handler(_jwt_event(
            "POST", "/api/households", sub="tara-admin", name="Tara Admin",
            body={"name": "Tara Test Home"},
        ))["body"])
        household = created["household"]
        admin = created["member"]
        joined = json.loads(lh.lambda_handler(_jwt_event(
            "POST", "/api/households/join", sub="tara-member", name="Tara Member",
            body={"inviteCode": household["inviteCode"], "role": "Member"},
        ))["body"])
        member = joined["member"]

        personal = lh.lambda_handler(_jwt_event(
            "POST", "/api/tara/memories", sub="tara-admin",
            body={"scope": "personal", "content": "I prefer tea in the morning"},
            headers={"Origin": "http://localhost:5173", "X-Household-Id": household["id"]},
        ))
        assert personal["statusCode"] == 200
        personal_id = json.loads(personal["body"])["memory"]["id"]
        shared = lh.lambda_handler(_jwt_event(
            "POST", "/api/tara/memories", sub="tara-admin",
            body={"scope": "household", "content": "Sunday morning grocery run"},
            headers={"Origin": "http://localhost:5173", "X-Household-Id": household["id"]},
        ))
        assert shared["statusCode"] == 200
        shared_id = json.loads(shared["body"])["memory"]["id"]

        member_memories = json.loads(lh.lambda_handler(_jwt_event(
            "GET", "/api/tara/memories", sub="tara-member",
            headers={"Origin": "http://localhost:5173", "X-Household-Id": household["id"]},
        ))["body"])
        assert member_memories["personal"] == []
        assert [item["id"] for item in member_memories["household"]] == [shared_id]
        assert "userKey" not in member_memories["household"][0]

        denied_shared_delete = lh.lambda_handler(_jwt_event(
            "DELETE", f"/api/tara/memories/{shared_id}", sub="tara-member",
            headers={"Origin": "http://localhost:5173", "X-Household-Id": household["id"]},
        ))
        assert denied_shared_delete["statusCode"] == 403
        denied_personal_delete = lh.lambda_handler(_jwt_event(
            "DELETE", f"/api/tara/memories/{personal_id}", sub="tara-member",
            headers={"Origin": "http://localhost:5173", "X-Household-Id": household["id"]},
        ))
        assert denied_personal_delete["statusCode"] == 404

        response = lh.lambda_handler(_jwt_event(
            "POST", "/api/ai/coordinate", sub="tara-admin",
            body={"instruction": "What should I focus on today?", "idempotencyKey": "tara-request-1"},
            headers={"Origin": "http://localhost:5173", "X-Household-Id": household["id"]},
        ))
        assert response["statusCode"] == 200
        result = json.loads(response["body"])
        assert result["conversationId"]
        listed = json.loads(lh.lambda_handler(_jwt_event(
            "GET", "/api/tara/conversations", sub="tara-admin",
            headers={"Origin": "http://localhost:5173", "X-Household-Id": household["id"]},
        ))["body"])
        assert listed["total"] == 1
        assert "userKey" not in listed["conversations"][0]
        turns = json.loads(lh.lambda_handler(_jwt_event(
            "GET", f"/api/tara/conversations/{result['conversationId']}/turns", sub="tara-admin",
            headers={"Origin": "http://localhost:5173", "X-Household-Id": household["id"]},
        ))["body"])
        assert turns["total"] == 1
        assert turns["turns"][0]["userMessage"] == "What should I focus on today?"
        assert "userKey" not in turns["turns"][0]

        cross_owner_read = lh.lambda_handler(_jwt_event(
            "GET", f"/api/tara/conversations/{result['conversationId']}/turns", sub="tara-member",
            headers={"Origin": "http://localhost:5173", "X-Household-Id": household["id"]},
        ))
        assert cross_owner_read["statusCode"] == 404
        assert member["role"] == "Member"

        confirmed_action = lh.lambda_handler(_jwt_event(
            "POST", "/api/tara/actions/confirm", sub="tara-admin",
            body={"action": {"type": "create_task", "title": "Prepare birthday list", "assignedToId": admin["id"], "dueDate": "2026-12-27"}, "decision": "confirm", "idempotencyKey": "action-one"},
            headers={"Origin": "http://localhost:5173", "X-Household-Id": household["id"]},
        ))
        assert confirmed_action["statusCode"] == 200
        created_action = json.loads(confirmed_action["body"])
        assert created_action["applied"] is True
        assert created_action["createdTask"]["title"] == "Prepare birthday list"
        duplicate_action = lh.lambda_handler(_jwt_event(
            "POST", "/api/tara/actions/confirm", sub="tara-admin",
            body={"action": {"type": "create_task", "title": "Prepare birthday list", "assignedToId": admin["id"], "dueDate": "2026-12-27"}, "decision": "confirm", "idempotencyKey": "action-one"},
            headers={"Origin": "http://localhost:5173", "X-Household-Id": household["id"]},
        ))
        assert json.loads(duplicate_action["body"])["createdTask"]["id"] == created_action["createdTask"]["id"]
        unauthorized_assignment = lh.lambda_handler(_jwt_event(
            "POST", "/api/tara/actions/confirm", sub="tara-member",
            body={"action": {"type": "create_task", "title": "Private task", "assignedToId": admin["id"]}, "decision": "confirm", "idempotencyKey": "action-two"},
            headers={"Origin": "http://localhost:5173", "X-Household-Id": household["id"]},
        ))
        assert unauthorized_assignment["statusCode"] == 403
    finally:
        lh._CONFIG, lh._REPO = old_cfg, old_repo


def test_aws_tara_nickname_persistence_isolation_and_cross_household_sync():
    table = FakeDynamoTable()
    cfg = _aws_config()
    repo, old_cfg, old_repo = _with_aws_lambda(cfg, table)
    try:
        created = json.loads(lh.lambda_handler(_jwt_event(
            "POST", "/api/households", sub="sub-admin", email="admin@test.dev", name="Adwaitha Sivaraj",
            body={"name": "Sivaraj Home"},
        ))["body"])
        hh = created["household"]
        admin = created["member"]

        joined = json.loads(lh.lambda_handler(_jwt_event(
            "POST", "/api/households/join", sub="sub-buddy", email="rohan@test.dev", name="Rohan Sivaraj",
            body={"inviteCode": hh["inviteCode"]},
        ))["body"])
        buddy = joined["member"]

        # Admin sets their own Tara nickname
        res_admin = lh.lambda_handler(_jwt_event(
            "PATCH", "/api/profile/preferences", sub="sub-admin",
            body={"preferences": {
                "dateFormat": "DD/MM/YYYY",
                "timeFormat": "12h",
                "notifications": {"taskAssignments": True, "calendarUpdates": True, "reminders": True},
                "preferredNickname": "Addy",
                "taraIntroDone": True,
            }},
        ))
        assert res_admin["statusCode"] == 200
        admin_updated = json.loads(res_admin["body"])["member"]
        assert admin_updated["preferences"]["preferredNickname"] == "Addy"
        assert admin_updated["preferences"]["taraIntroDone"] is True
        # Real identity fields remain untouched
        assert admin_updated["name"] == "Adwaitha Sivaraj"
        assert admin_updated["displayName"] == "Adwaitha Sivaraj"
        assert admin_updated["email"] == "admin@test.dev"
        assert admin_updated["cognitoSub"] == "sub-admin"

        # Buddy signs in on a fresh workspace load: must NOT receive Admin's nickname
        buddy_ws = json.loads(lh.lambda_handler(_jwt_event("GET", "/api/workspace", sub="sub-buddy"))["body"])
        assert buddy_ws["currentMember"]["id"] == buddy["id"]
        assert not (buddy_ws["currentMember"].get("preferences") or {}).get("preferredNickname")

        # Buddy sets their own nickname
        res_buddy = lh.lambda_handler(_jwt_event(
            "PATCH", "/api/profile/preferences", sub="sub-buddy",
            body={"preferences": {"preferredNickname": "Ro", "taraIntroDone": True}},
        ))
        assert res_buddy["statusCode"] == 200
        buddy_updated = json.loads(res_buddy["body"])["member"]
        assert buddy_updated["preferences"]["preferredNickname"] == "Ro"
        assert buddy_updated["name"] == "Rohan Sivaraj"
        assert buddy_updated["email"] == "rohan@test.dev"

        # Admin's nickname remains intact (zero cross-user leakage)
        admin_ws = json.loads(lh.lambda_handler(_jwt_event("GET", "/api/workspace", sub="sub-admin"))["body"])
        assert admin_ws["currentMember"]["preferences"]["preferredNickname"] == "Addy"

        # Updating date/time preferences without re-sending preferredNickname preserves it
        res_keep = lh.lambda_handler(_jwt_event(
            "PATCH", "/api/profile/preferences", sub="sub-buddy",
            body={"preferences": {"dateFormat": "YYYY-MM-DD", "timeFormat": "24h", "notifications": {"taskAssignments": True, "calendarUpdates": True, "reminders": False}}},
        ))
        assert res_keep["statusCode"] == 200
        kept_member = json.loads(res_keep["body"])["member"]
        assert kept_member["preferences"]["preferredNickname"] == "Ro"
        assert kept_member["preferences"]["taraIntroDone"] is True

        # Reject overly long nickname (>40 chars)
        too_long = lh.lambda_handler(_jwt_event(
            "PATCH", "/api/profile/preferences", sub="sub-buddy",
            body={"preferences": {"preferredNickname": "x" * 41}},
        ))
        assert too_long["statusCode"] == 400

        # Buddy creates a second household -> personal nickname inherits onto new membership
        hh2 = json.loads(lh.lambda_handler(_jwt_event(
            "POST", "/api/households", sub="sub-buddy", email="rohan@test.dev", name="Rohan Sivaraj",
            body={"name": "Weekend Cabin"},
        ))["body"])
        assert hh2["member"]["preferences"]["preferredNickname"] == "Ro"

        # Clearing Buddy's nickname in household 1 syncs across Buddy's memberships but never Admin's
        cleared = lh.lambda_handler(_jwt_event(
            "PATCH", "/api/profile/preferences", sub="sub-buddy",
            headers={"Origin": "http://localhost:5173", "X-Household-Id": hh["id"]},
            body={"preferences": {"preferredNickname": ""}},
        ))
        assert cleared["statusCode"] == 200
        assert "preferredNickname" not in json.loads(cleared["body"])["member"]["preferences"]
        buddy_ws2 = json.loads(lh.lambda_handler(
            _jwt_event(
                "GET", "/api/workspace", sub="sub-buddy",
                headers={"Origin": "http://localhost:5173", "X-Household-Id": hh2["household"]["id"]},
            )
        )["body"])
        assert "preferredNickname" not in buddy_ws2["currentMember"]["preferences"]
        admin_ws_after = json.loads(lh.lambda_handler(
            _jwt_event(
                "GET", "/api/workspace", sub="sub-admin",
                headers={"Origin": "http://localhost:5173", "X-Household-Id": hh["id"]},
            )
        )["body"])
        assert admin_ws_after["currentMember"]["preferences"]["preferredNickname"] == "Addy"
        assert admin_ws_after["currentMember"]["id"] == admin["id"]
    finally:
        lh._CONFIG, lh._REPO = old_cfg, old_repo
