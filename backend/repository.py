"""DynamoDB single-table repository with transparent local demo store fallback."""

import json
import os
import threading
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional

_INTERNAL_DDB_KEYS = {"PK", "SK", "GSI1PK", "GSI1SK", "GSI2PK", "GSI2SK"}


class DuplicateMembershipError(Exception):
    """Raised when a Cognito user attempts to join a household they already belong to."""


def _to_ddb_value(value: Any) -> Any:
    if isinstance(value, bool):
        return value
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {k: _to_ddb_value(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [_to_ddb_value(v) for v in value]
    return value


def _from_ddb_value(value: Any) -> Any:
    if isinstance(value, Decimal):
        return int(value) if value == int(value) else float(value)
    if isinstance(value, dict):
        return {k: _from_ddb_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_from_ddb_value(v) for v in value]
    return value


def _strip_ddb_keys(item: Dict[str, Any]) -> Dict[str, Any]:
    cleaned = _from_ddb_value(item)
    return {k: v for k, v in cleaned.items() if k not in _INTERNAL_DDB_KEYS}


def _today_iso(offset_days: int = 0) -> str:
    return (datetime.now() + timedelta(days=offset_days)).strftime("%Y-%m-%d")


def build_seed_data() -> Dict[str, Any]:
    yesterday = _today_iso(-1)
    today = _today_iso(0)
    tomorrow = _today_iso(1)
    weekend = _today_iso(3)
    next_week = _today_iso(5)

    return {
        "households": [
            {
                "id": "hh-sharma",
                "name": "Sharma Family",
                "inviteCode": "SHARMA-2026",
                "createdAt": "2026-01-15T09:00:00Z",
                "timezone": "Asia/Kolkata",
                "currency": "INR",
            },
            {
                "id": "hh-patel",
                "name": "Patel Residence",
                "inviteCode": "PATEL-8842",
                "createdAt": "2026-03-02T10:00:00Z",
                "timezone": "Asia/Kolkata",
                "currency": "INR",
            },
        ],
        "members": [
            {
                "id": "mem-adwaitha",
                "householdId": "hh-sharma",
                "name": "Adwaitha",
                "displayName": "Mom (Adwaitha)",
                "email": "adwaitha@sharmafamily.demo",
                "role": "Admin",
                "color": "#7C6BA8",
                "avatarBg": "#F1ECF8",
                "scheduleVisibility": "full",
                "statusNote": "Work till 8:00 PM",
                "phone": "+91-98200-11001",
            },
            {
                "id": "mem-rohan",
                "householdId": "hh-sharma",
                "name": "Dad",
                "displayName": "Dad (Rohan)",
                "email": "rohan@sharmafamily.demo",
                "role": "Parent",
                "color": "#236B45",
                "avatarBg": "#E6F2EA",
                "scheduleVisibility": "full",
                "statusNote": "Free from 5:00 PM",
                "phone": "+91-98200-11002",
            },
            {
                "id": "mem-aarav",
                "householdId": "hh-sharma",
                "name": "Aarav",
                "displayName": "Aarav",
                "email": "aarav@sharmafamily.demo",
                "role": "Child",
                "color": "#4A8BB8",
                "avatarBg": "#E4F0F9",
                "scheduleVisibility": "full",
                "statusNote": "Swimming at 5:30 PM",
                "phone": "",
            },
            {
                "id": "mem-anya",
                "householdId": "hh-sharma",
                "name": "Anya",
                "displayName": "Anya",
                "email": "anya@sharmafamily.demo",
                "role": "Child",
                "color": "#D97B48",
                "avatarBg": "#FCECE2",
                "scheduleVisibility": "full",
                "statusNote": "Art class at 4:00 PM",
                "phone": "",
            },
            {
                "id": "mem-patel-meera",
                "householdId": "hh-patel",
                "name": "Meera",
                "displayName": "Meera Patel",
                "email": "meera@patel.demo",
                "role": "Admin",
                "color": "#236B45",
                "avatarBg": "#E6F2EA",
                "scheduleVisibility": "full",
                "statusNote": "Available after 4:00 PM",
                "phone": "+91-98111-22001",
            },
        ],
        "events": [
            {
                "id": "evt-1",
                "householdId": "hh-sharma",
                "title": "Mom — Work & Client Review",
                "memberId": "mem-adwaitha",
                "assignedToId": "mem-adwaitha",
                "date": today,
                "startTime": "09:00",
                "endTime": "20:00",
                "category": "Work",
                "location": "BKC Office / Remote",
                "recurrence": "weekdays",
                "reminderMinutes": 30,
                "visibility": "full",
                "status": "Confirmed",
            },
            {
                "id": "evt-2",
                "householdId": "hh-sharma",
                "title": "Dad — Office Hours",
                "memberId": "mem-rohan",
                "assignedToId": "mem-rohan",
                "date": today,
                "startTime": "09:00",
                "endTime": "17:00",
                "category": "Work",
                "location": "Lower Parel Hub",
                "recurrence": "weekdays",
                "reminderMinutes": 15,
                "visibility": "full",
                "status": "Confirmed",
            },
            {
                "id": "evt-3",
                "householdId": "hh-sharma",
                "title": "Anya — Art Class",
                "memberId": "mem-anya",
                "assignedToId": "mem-anya",
                "date": today,
                "startTime": "16:00",
                "endTime": "17:00",
                "category": "Class",
                "location": "Studio Kala, Bandra",
                "recurrence": "weekly",
                "reminderMinutes": 20,
                "visibility": "full",
                "status": "Confirmed",
            },
            {
                "id": "evt-4",
                "householdId": "hh-sharma",
                "title": "Aarav — Swimming Class",
                "memberId": "mem-aarav",
                "assignedToId": None,
                "date": today,
                "startTime": "17:30",
                "endTime": "18:30",
                "category": "Class",
                "location": "Otters Aquatic Centre",
                "recurrence": "weekly",
                "reminderMinutes": 30,
                "visibility": "full",
                "status": "Needs Driver",
            },
            {
                "id": "evt-5",
                "householdId": "hh-sharma",
                "title": "Family Dinner",
                "memberId": "mem-adwaitha",
                "assignedToId": "mem-rohan",
                "date": today,
                "startTime": "20:15",
                "endTime": "21:15",
                "category": "Family",
                "location": "Home Dining",
                "recurrence": "none",
                "reminderMinutes": 15,
                "visibility": "full",
                "status": "Scheduled",
            },
            {
                "id": "evt-6",
                "householdId": "hh-sharma",
                "title": "Aarav — Dental Checkup",
                "memberId": "mem-aarav",
                "assignedToId": "mem-adwaitha",
                "date": tomorrow,
                "startTime": "10:30",
                "endTime": "11:30",
                "category": "Appointment",
                "location": "SmileCare Clinic",
                "recurrence": "none",
                "reminderMinutes": 60,
                "visibility": "full",
                "status": "Confirmed",
            },
            {
                "id": "evt-7",
                "householdId": "hh-sharma",
                "title": "Lohri Family Gathering",
                "memberId": "mem-adwaitha",
                "assignedToId": "mem-adwaitha",
                "date": weekend,
                "startTime": "18:00",
                "endTime": "22:00",
                "category": "Festival",
                "location": "Sharma Residence Terrace",
                "recurrence": "none",
                "reminderMinutes": 120,
                "visibility": "full",
                "status": "Planning",
            },
            {
                "id": "evt-patel-1",
                "householdId": "hh-patel",
                "title": "Meera — Weekly Groceries",
                "memberId": "mem-patel-meera",
                "assignedToId": "mem-patel-meera",
                "date": today,
                "startTime": "17:00",
                "endTime": "18:00",
                "category": "Errand",
                "location": "Nature's Basket",
                "recurrence": "weekly",
                "reminderMinutes": 15,
                "visibility": "full",
                "status": "Confirmed",
            },
        ],
        "tasks": [
            {
                "id": "tsk-1",
                "householdId": "hh-sharma",
                "title": "Buy sweets for Lohri gathering",
                "assignedToId": "mem-adwaitha",
                "createdById": "mem-adwaitha",
                "dueDate": today,
                "priority": "Medium",
                "category": "Festival",
                "status": "Pending",
                "accepted": True,
            },
            {
                "id": "tsk-2",
                "householdId": "hh-sharma",
                "title": "Pay electricity bill",
                "assignedToId": "mem-rohan",
                "createdById": "mem-adwaitha",
                "dueDate": today,
                "priority": "High",
                "category": "Bills",
                "status": "Completed",
                "accepted": True,
            },
            {
                "id": "tsk-3",
                "householdId": "hh-sharma",
                "title": "Order weekly groceries",
                "assignedToId": "mem-adwaitha",
                "createdById": "mem-rohan",
                "dueDate": tomorrow,
                "priority": "Medium",
                "category": "Groceries",
                "status": "Pending",
                "accepted": True,
            },
            {
                "id": "tsk-4",
                "householdId": "hh-sharma",
                "title": "Pack swimming bag & goggles",
                "assignedToId": "mem-aarav",
                "createdById": "mem-adwaitha",
                "dueDate": today,
                "priority": "High",
                "category": "Kids",
                "status": "Pending",
                "accepted": False,
            },
        ],
        "suggestions": [
            {
                "id": "sug-1",
                "householdId": "hh-sharma",
                "title": "Dad can drop & pick up Aarav for swimming at 5:30 PM",
                "summary": "Dad can drop Aarav at swimming class today at 5:30 PM since Mom is in a meeting until 8:00 PM.",
                "recommendedMemberId": "mem-rohan",
                "beneficiaryMemberId": "mem-aarav",
                "relatedEventId": "evt-4",
                "date": today,
                "startTime": "17:15",
                "endTime": "18:45",
                "status": "pending",
                "reasoning": [
                    "Mom (Adwaitha) has 'Work & Client Review' until 8:00 PM.",
                    "Dad (Rohan) finishes office hours at 5:00 PM and has a clear window from 5:00 PM to 8:15 PM (includes 15m travel buffer).",
                    "Aarav's swimming class starts at 5:30 PM at Otters Aquatic Centre and currently has no assigned driver.",
                    "Confirmation required before assigning Dad to this responsibility.",
                ],
                "createdAt": "2026-12-17T11:30:00Z",
            }
        ],
        "groceries": [
            {"id": "grc-1", "householdId": "hh-sharma", "name": "A2 Cow Milk", "quantity": "2 Litres", "category": "Dairy", "notes": "Morning delivery", "purchased": False, "recurring": True, "addedById": "mem-adwaitha"},
            {"id": "grc-2", "householdId": "hh-sharma", "name": "Fresh Apples & Bananas", "quantity": "1.5 kg", "category": "Produce", "notes": "For kids' tiffin", "purchased": False, "recurring": True, "addedById": "mem-rohan"},
            {"id": "grc-3", "householdId": "hh-sharma", "name": "Tilgul & Rewari Sweets", "quantity": "2 boxes", "category": "Festive", "notes": "For Lohri guests", "purchased": False, "recurring": False, "addedById": "mem-adwaitha"},
            {"id": "grc-4", "householdId": "hh-sharma", "name": "Whole Wheat Atta", "quantity": "5 kg", "category": "Pantry", "notes": "", "purchased": True, "recurring": True, "addedById": "mem-rohan"},
        ],
        "bills": [
            {"id": "bil-1", "householdId": "hh-sharma", "title": "Tata Power Electricity Bill", "category": "Electricity", "amount": 3480, "dueDate": next_week, "status": "Upcoming", "recurring": True, "s3Key": "demo/hh-sharma/electricity-dec.pdf", "extractionMethod": "Demo Sample (Local OCR ready)"},
            {"id": "bil-2", "householdId": "hh-sharma", "title": "JioFiber Home Broadband", "category": "Internet", "amount": 1179, "dueDate": tomorrow, "status": "Upcoming", "recurring": True, "s3Key": "demo/hh-sharma/broadband-dec.pdf", "extractionMethod": "Demo Sample (Local OCR ready)"},
            {"id": "bil-3", "householdId": "hh-sharma", "title": "Mahanagar Piped Gas", "category": "Utilities", "amount": 940, "dueDate": today, "status": "Paid", "recurring": True, "s3Key": "demo/hh-sharma/gas-nov.pdf", "extractionMethod": "Demo Sample (Local OCR ready)"},
        ],
        "festivePlans": [
            {
                "id": "fst-1",
                "householdId": "hh-sharma",
                "title": "Lohri Family Gathering",
                "occasion": "Festival",
                "date": weekend,
                "guests": 15,
                "budget": 12000,
                "checklist": [
                    {"id": "fc-1", "title": "Buy sweets & dry fruits", "assigneeId": "mem-adwaitha", "completed": True, "dueDate": today},
                    {"id": "fc-2", "title": "Buy festive groceries", "assigneeId": "mem-rohan", "completed": False, "dueDate": tomorrow},
                    {"id": "fc-3", "title": "Clean guest terrace & seating", "assigneeId": "mem-rohan", "completed": False, "dueDate": weekend},
                    {"id": "fc-4", "title": "Prepare marigold & lantern decor", "assigneeId": "mem-anya", "completed": False, "dueDate": weekend},
                ],
            }
        ],
        "notifications": [
            {"id": "not-1", "householdId": "hh-sharma", "title": "AI Coordinator Suggestion", "message": "Dad is available from 5:00 PM to take Aarav to swimming at 5:30 PM.", "type": "ai", "read": False, "channel": "In-App + SNS", "createdAt": "10 mins ago"},
            {"id": "not-2", "householdId": "hh-sharma", "title": "Bill Reminder (EventBridge)", "message": "JioFiber Home Broadband (₹1,179) is due tomorrow.", "type": "bill", "read": False, "channel": "EventBridge -> SNS", "createdAt": "1 hour ago"},
        ],
        "integrations": [
            {"id": "int-gmail", "householdId": "hh-sharma", "provider": "Gmail", "connectionState": "disconnected", "status": "Disconnected", "accountLabel": "Not connected", "scope": "https://www.googleapis.com/auth/gmail.readonly", "enabled": False},
            {"id": "int-wa", "householdId": "hh-sharma", "provider": "WhatsApp Business", "connectionState": "disconnected", "status": "Disconnected", "accountLabel": "Not configured", "scope": "Forwarded messages via WhatsApp Cloud API", "enabled": False},
        ],
        "reviewQueue": [],
        "personalSchedules": [
            {
                "id": "sched-mom-work",
                "householdId": "hh-sharma",
                "memberId": "mem-adwaitha",
                "title": "Work & Client Sprint",
                "category": "Work",
                "entryType": "busy",
                "date": yesterday,
                "startTime": "09:00",
                "endTime": "20:00",
                "isRecurring": True,
                "weekdays": ["mon", "tue", "wed", "thu", "fri"],
                "startDate": yesterday,
                "endDate": None,
                "visibility": "full",
            },
            {
                "id": "sched-mom-free",
                "householdId": "hh-sharma",
                "memberId": "mem-adwaitha",
                "title": "Available for family & errands",
                "category": "Personal",
                "entryType": "available",
                "date": yesterday,
                "startTime": "20:00",
                "endTime": "22:00",
                "isRecurring": True,
                "weekdays": ["mon", "tue", "wed", "thu", "fri"],
                "startDate": yesterday,
                "endDate": None,
                "visibility": "full",
            },
            {
                "id": "sched-dad-work",
                "householdId": "hh-sharma",
                "memberId": "mem-rohan",
                "title": "Office Shift — Lower Parel",
                "category": "Work",
                "entryType": "busy",
                "date": yesterday,
                "startTime": "09:00",
                "endTime": "17:00",
                "isRecurring": True,
                "weekdays": ["mon", "tue", "wed", "thu", "fri"],
                "startDate": yesterday,
                "endDate": None,
                "visibility": "full",
            },
            {
                "id": "sched-dad-free",
                "householdId": "hh-sharma",
                "memberId": "mem-rohan",
                "title": "Declared Available for Pickups & Errands",
                "category": "Personal",
                "entryType": "available",
                "date": yesterday,
                "startTime": "17:00",
                "endTime": "21:00",
                "isRecurring": True,
                "weekdays": ["mon", "tue", "wed", "thu", "fri", "sat"],
                "startDate": yesterday,
                "endDate": None,
                "visibility": "full",
            },
            {
                "id": "sched-aarav-school",
                "householdId": "hh-sharma",
                "memberId": "mem-aarav",
                "title": "School & Tuition Classes",
                "category": "Classes",
                "entryType": "busy",
                "date": yesterday,
                "startTime": "08:00",
                "endTime": "15:30",
                "isRecurring": True,
                "weekdays": ["mon", "tue", "wed", "thu", "fri"],
                "startDate": yesterday,
                "endDate": None,
                "visibility": "full",
            },
            {
                "id": "sched-meera-free",
                "householdId": "hh-patel",
                "memberId": "mem-patel-meera",
                "title": "Available for household errands",
                "category": "Personal",
                "entryType": "available",
                "date": yesterday,
                "startTime": "16:00",
                "endTime": "20:00",
                "isRecurring": True,
                "weekdays": ["mon", "tue", "wed", "thu", "fri", "sat"],
                "startDate": yesterday,
                "endDate": None,
                "visibility": "full",
            },
        ],
        "userMemories": [],
        "householdMemories": [],
        "conversations": [],
        "conversationMessages": [],
        "idempotencyRecords": [],
    }


class HouseholdRepository:
    """Abstracts DynamoDB single-table persistence vs local JSON/in-memory fallback."""

    def __init__(
        self,
        config: Any,
        ddb_resource: Any = None,
        ddb_client: Any = None,
    ):
        self.config = config
        self._lock = threading.Lock()
        self._ddb_resource = ddb_resource
        self._ddb_client = ddb_client
        self._local_path = os.path.join(
            os.path.dirname(__file__), ".demo_store.json"
        )
        self._data: Dict[str, Any] = (
            {} if self.config.is_aws_enabled else self._load_local()
        )

    def _get_table(self):
        if self._ddb_resource is None:
            import boto3  # type: ignore

            self._ddb_resource = boto3.resource("dynamodb", region_name=self.config.aws_region)
        return self._ddb_resource.Table(self.config.dynamodb_table)

    def _get_client(self):
        if self._ddb_client is not None:
            return self._ddb_client
        if self._ddb_resource is not None and getattr(self._ddb_resource, "meta", None):
            client = getattr(self._ddb_resource.meta, "client", None)
            if client is not None:
                self._ddb_client = client
                return self._ddb_client
        import boto3  # type: ignore

        self._ddb_client = boto3.client("dynamodb", region_name=self.config.aws_region)
        return self._ddb_client

    def _query_all(self, **kwargs: Any) -> List[Dict[str, Any]]:
        table = self._get_table()
        items: List[Dict[str, Any]] = []
        last_key = None
        while True:
            params = dict(kwargs)
            if last_key is not None:
                params["ExclusiveStartKey"] = last_key
            resp = table.query(**params)
            items.extend(resp.get("Items", []))
            last_key = resp.get("LastEvaluatedKey")
            if not last_key:
                break
        return items

    def _scan_all(self, **kwargs: Any) -> List[Dict[str, Any]]:
        table = self._get_table()
        items: List[Dict[str, Any]] = []
        last_key = None
        while True:
            params = dict(kwargs)
            if last_key is not None:
                params["ExclusiveStartKey"] = last_key
            resp = table.scan(**params)
            items.extend(resp.get("Items", []))
            last_key = resp.get("LastEvaluatedKey")
            if not last_key:
                break
        return items

    @staticmethod
    def _build_ddb_item(entity: Dict[str, Any], sk_prefix: str) -> Dict[str, Any]:
        item = _to_ddb_value(dict(entity))
        household_id = entity["householdId"] if sk_prefix != "META" else entity["id"]
        item["PK"] = f"HOUSEHOLD#{household_id}"
        item["SK"] = "META" if sk_prefix == "META" else f"{sk_prefix}#{entity['id']}"

        if sk_prefix == "MEMBER" and entity.get("cognitoSub"):
            item["GSI1PK"] = f"USER#{entity['cognitoSub']}"
            item["GSI1SK"] = f"HOUSEHOLD#{household_id}"

        if sk_prefix == "META" and entity.get("inviteCode"):
            item["GSI2PK"] = f"INVITE#{entity['inviteCode'].strip().upper()}"
            item["GSI2SK"] = f"HOUSEHOLD#{household_id}"

        return item

    def _load_local(self) -> Dict[str, Any]:
        if os.path.exists(self._local_path):
            try:
                with open(self._local_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return build_seed_data()

    def _save_local(self) -> None:
        try:
            with open(self._local_path, "w", encoding="utf-8") as f:
                json.dump(self._data, f, indent=2)
        except Exception:
            pass

    def get_household_bundle(self, household_id: str) -> Dict[str, Any]:
        if self.config.is_aws_enabled:
            return self._get_dynamodb_bundle(household_id)
        with self._lock:
            return {
                "household": next(
                    (h for h in self._data["households"] if h["id"] == household_id),
                    None,
                ),
                "households": self._data["households"],
                "members": [m for m in self._data["members"] if m["householdId"] == household_id],
                "events": [e for e in self._data["events"] if e["householdId"] == household_id],
                "tasks": [t for t in self._data["tasks"] if t["householdId"] == household_id],
                "suggestions": [s for s in self._data["suggestions"] if s["householdId"] == household_id],
                "groceries": [g for g in self._data["groceries"] if g["householdId"] == household_id],
                "bills": [b for b in self._data["bills"] if b["householdId"] == household_id],
                "festivePlans": [f for f in self._data["festivePlans"] if f["householdId"] == household_id],
                "notifications": [n for n in self._data.get("notifications", []) if n["householdId"] == household_id],
                "integrations": [i for i in self._data.get("integrations", []) if i["householdId"] == household_id],
                "reviewQueue": [r for r in self._data.get("reviewQueue", []) if r["householdId"] == household_id],
                "personalSchedules": [
                    s for s in self._data.get("personalSchedules", []) if s["householdId"] == household_id
                ],
            }

    def _get_dynamodb_bundle(self, household_id: str) -> Dict[str, Any]:
        from boto3.dynamodb.conditions import Key  # type: ignore

        items = self._query_all(
            KeyConditionExpression=Key("PK").eq(f"HOUSEHOLD#{household_id}")
        )
        bundle: Dict[str, Any] = {
            "household": None,
            "households": [],
            "members": [],
            "events": [],
            "tasks": [],
            "suggestions": [],
            "groceries": [],
            "bills": [],
            "festivePlans": [],
            "notifications": [],
            "integrations": [],
            "reviewQueue": [],
            "personalSchedules": [],
        }
        entity_map = {
            "MEMBER": "members",
            "EVENT": "events",
            "TASK": "tasks",
            "SUGGESTION": "suggestions",
            "GROCERY": "groceries",
            "BILL": "bills",
            "FESTIVE": "festivePlans",
            "NOTIFICATION": "notifications",
            "INTEGRATION": "integrations",
            "REVIEW": "reviewQueue",
            "SCHEDULE": "personalSchedules",
        }
        for raw_item in items:
            sk = raw_item.get("SK", "")
            clean = _strip_ddb_keys(raw_item)
            if sk == "META":
                bundle["household"] = clean
                bundle["households"] = [clean]
            else:
                prefix = sk.split("#", 1)[0]
                key = entity_map.get(prefix)
                if key:
                    bundle[key].append(clean)
        return bundle

    def get_user_memberships(self, cognito_sub: str) -> List[Dict[str, Any]]:
        if not cognito_sub:
            return []
        if self.config.is_aws_enabled:
            from boto3.dynamodb.conditions import Key  # type: ignore

            items = self._query_all(
                IndexName="GSI1",
                KeyConditionExpression=Key("GSI1PK").eq(f"USER#{cognito_sub}"),
            )
            return [_strip_ddb_keys(i) for i in items]

        with self._lock:
            return [
                dict(m)
                for m in self._data.get("members", [])
                if m.get("cognitoSub") == cognito_sub or m.get("id") == cognito_sub
            ]

    def get_household_member_by_sub(
        self, household_id: str, cognito_sub: str
    ) -> Optional[Dict[str, Any]]:
        if not cognito_sub:
            return None
        if self.config.is_aws_enabled:
            from boto3.dynamodb.conditions import Key  # type: ignore

            items = self._query_all(
                KeyConditionExpression=Key("PK").eq(f"HOUSEHOLD#{household_id}"),
                ConsistentRead=True,
            )
            member = next(
                (item for item in items if item.get("SK", "").startswith("MEMBER#") and item.get("cognitoSub") == cognito_sub),
                None,
            )
            return _strip_ddb_keys(member) if member else None

        with self._lock:
            return next(
                (
                    dict(m)
                    for m in self._data.get("members", [])
                    if m.get("householdId") == household_id
                    and (m.get("cognitoSub") == cognito_sub or m.get("id") == cognito_sub)
                ),
                None,
            )

    def put_entity(self, collection: str, entity: Dict[str, Any], sk_prefix: str) -> Dict[str, Any]:
        if self.config.is_aws_enabled:
            table = self._get_table()
            item = self._build_ddb_item(entity, sk_prefix)
            table.put_item(Item=item)
            return entity

        with self._lock:
            items = self._data.setdefault(collection, [])
            idx = next((i for i, x in enumerate(items) if x["id"] == entity["id"]), None)
            if idx is not None:
                items[idx] = entity
            else:
                items.append(entity)
            self._save_local()
            return entity

    def get_entity(
        self, collection: str, household_id: str, entity_id: str, sk_prefix: str
    ) -> Optional[Dict[str, Any]]:
        if self.config.is_aws_enabled:
            table = self._get_table()
            resp = table.get_item(
                Key={"PK": f"HOUSEHOLD#{household_id}", "SK": f"{sk_prefix}#{entity_id}"}
            )
            raw = resp.get("Item")
            return _strip_ddb_keys(raw) if raw else None

        with self._lock:
            return next(
                (
                    dict(x)
                    for x in self._data.get(collection, [])
                    if x.get("id") == entity_id and x.get("householdId") == household_id
                ),
                None,
            )

    def delete_entity(
        self, collection: str, household_id: str, entity_id: str, sk_prefix: str
    ) -> bool:
        if self.config.is_aws_enabled:
            table = self._get_table()
            table.delete_item(
                Key={"PK": f"HOUSEHOLD#{household_id}", "SK": f"{sk_prefix}#{entity_id}"}
            )
            return True

        with self._lock:
            items = self._data.get(collection, [])
            remaining = [
                x
                for x in items
                if not (x.get("id") == entity_id and x.get("householdId") == household_id)
            ]
            deleted = len(remaining) != len(items)
            if deleted:
                self._data[collection] = remaining
                self._save_local()
            return deleted

    def find_household_by_invite(self, invite_code: str) -> Optional[Dict[str, Any]]:
        code = invite_code.strip().upper()
        if not code:
            return None
        if self.config.is_aws_enabled:
            from boto3.dynamodb.conditions import Key  # type: ignore
            table = self._get_table()
            registry = table.get_item(Key={"PK": f"INVITE#{code}", "SK": "CODE"}).get("Item")
            household_id = None
            if registry:
                clean_registry = _strip_ddb_keys(registry)
                if clean_registry.get("status") != "active":
                    return None
                expires_at = clean_registry.get("expiresAt")
                if expires_at:
                    try:
                        expiry = datetime.fromisoformat(str(expires_at).replace("Z", "+00:00"))
                        if expiry.tzinfo is None:
                            expiry = expiry.replace(tzinfo=timezone.utc)
                        if expiry <= datetime.now(timezone.utc):
                            return None
                    except (TypeError, ValueError):
                        return None
                household_id = clean_registry.get("householdId")
            else:
                items = self._query_all(
                    IndexName="GSI2",
                    KeyConditionExpression=Key("GSI2PK").eq(f"INVITE#{code}"),
                )
                candidate_ids = {item.get("id") for item in items if item.get("id")}
                if len(candidate_ids) != 1:
                    return None
                household_id = next(iter(candidate_ids))
            if not household_id:
                return None
            latest = table.get_item(Key={"PK": f"HOUSEHOLD#{household_id}", "SK": "META"}).get("Item")
            if not latest:
                return None
            household = _strip_ddb_keys(latest)
            if str(household.get("inviteCode", "")).upper() != code:
                return None
            expires_at = household.get("inviteCodeExpiresAt")
            if expires_at:
                try:
                    expiry = datetime.fromisoformat(str(expires_at).replace("Z", "+00:00"))
                    if expiry.tzinfo is None:
                        expiry = expiry.replace(tzinfo=timezone.utc)
                    if expiry <= datetime.now(timezone.utc):
                        return None
                except (TypeError, ValueError):
                    return None
            return household

        with self._lock:
            household = next(
                (h for h in self._data["households"] if h["inviteCode"].upper() == code),
                None,
            )
            if not household:
                return None
            expires_at = household.get("inviteCodeExpiresAt")
            if expires_at:
                try:
                    expiry = datetime.fromisoformat(str(expires_at).replace("Z", "+00:00"))
                    if expiry.tzinfo is None:
                        expiry = expiry.replace(tzinfo=timezone.utc)
                    if expiry <= datetime.now(timezone.utc):
                        return None
                except (TypeError, ValueError):
                    return None
            return dict(household)

    def regenerate_household_invite(
        self, household_id: str, invite_code: str, expires_at: str
    ) -> Dict[str, Any]:
        if self.config.is_aws_enabled:
            raw = self._get_table().get_item(
                Key={"PK": f"HOUSEHOLD#{household_id}", "SK": "META"}
            ).get("Item")
            household = _strip_ddb_keys(raw) if raw else None
        else:
            with self._lock:
                item = next((h for h in self._data.get("households", []) if h.get("id") == household_id), None)
                household = dict(item) if item else None
        if not household:
            raise KeyError("Household not found.")
        old_code = str(household.get("inviteCode", "")).upper()
        new_code = invite_code.strip().upper()
        updated = {
            **household,
            "inviteCode": new_code,
            "inviteCodeExpiresAt": expires_at,
            "inviteCodeStatus": "active",
        }
        if self.config.is_aws_enabled:
            table = self._get_table()
            new_key = {"PK": f"INVITE#{new_code}", "SK": "CODE"}
            table.put_item(
                Item=_to_ddb_value({
                    **new_key,
                    "householdId": household_id,
                    "status": "active",
                    "expiresAt": expires_at,
                }),
                ConditionExpression="attribute_not_exists(PK) AND attribute_not_exists(SK)",
            )
            table.put_item(Item=self._build_ddb_item(updated, "META"))
            if old_code:
                table.put_item(Item=_to_ddb_value({
                    "PK": f"INVITE#{old_code}",
                    "SK": "CODE",
                    "householdId": household_id,
                    "status": "revoked",
                    "revokedAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                }))
            return updated
        with self._lock:
            for item in self._data.get("households", []):
                if item.get("id") == household_id:
                    item.update(updated)
                    self._save_local()
                    return dict(item)
        raise KeyError("Household not found.")

    def create_household(self, household: Dict[str, Any], founder: Dict[str, Any]) -> Dict[str, Any]:
        if self.config.is_aws_enabled:
            table = self._get_table()
            hh_item = self._build_ddb_item(household, "META")
            founder_item = self._build_ddb_item(founder, "MEMBER")
            invite_key = {"PK": f"INVITE#{str(household['inviteCode']).upper()}", "SK": "CODE"}
            invite_registered = False

            table.put_item(
                Item=hh_item,
                ConditionExpression="attribute_not_exists(PK) AND attribute_not_exists(SK)",
            )

            try:
                table.put_item(
                    Item=_to_ddb_value({
                        **invite_key,
                        "householdId": household["id"],
                        "status": "active",
                        "expiresAt": household.get("inviteCodeExpiresAt"),
                    }),
                    ConditionExpression="attribute_not_exists(PK) AND attribute_not_exists(SK)",
                )
                invite_registered = True
                cognito_sub = founder.get("cognitoSub")
                if cognito_sub and self.get_household_member_by_sub(household["id"], cognito_sub):
                    raise DuplicateMembershipError(
                        "User is already a member of this household."
                    )

                table.put_item(
                    Item=founder_item,
                    ConditionExpression="attribute_not_exists(PK) AND attribute_not_exists(SK)",
                )
            except Exception:
                try:
                    table.delete_item(
                        Key={"PK": hh_item["PK"], "SK": hh_item["SK"]}
                    )
                except Exception:
                    pass
                if invite_registered:
                    try:
                        table.delete_item(Key=invite_key)
                    except Exception:
                        pass
                raise

            return {"household": household, "member": founder}

        with self._lock:
            self._data["households"].append(household)
            self._data["members"].append(founder)
            self._save_local()
            return {"household": household, "member": founder}

    def join_household_member(
        self, household_id: str, member: Dict[str, Any]
    ) -> Dict[str, Any]:
        cognito_sub = member.get("cognitoSub")
        if cognito_sub:
            existing = self.get_household_member_by_sub(household_id, cognito_sub)
            if existing:
                return existing
        if self.config.is_aws_enabled:
            table = self._get_table()
            item = self._build_ddb_item(member, "MEMBER")
            try:
                table.put_item(
                    Item=item,
                    ConditionExpression="attribute_not_exists(PK) AND attribute_not_exists(SK)",
                )
            except Exception:
                existing = self.get_entity("members", household_id, member["id"], "MEMBER")
                if existing and existing.get("cognitoSub") == cognito_sub:
                    return existing
                raise
            return member
        with self._lock:
            existing = next(
                (m for m in self._data.get("members", []) if m.get("householdId") == household_id and m.get("cognitoSub") == cognito_sub),
                None,
            )
            if existing:
                return dict(existing)
            self._data.setdefault("members", []).append(member)
            self._save_local()
            return member

    def list_all_members(self) -> List[Dict[str, Any]]:
        if self.config.is_aws_enabled:
            from boto3.dynamodb.conditions import Attr  # type: ignore

            items = self._scan_all(
                FilterExpression=Attr("SK").begins_with("MEMBER#")
            )
            return [_strip_ddb_keys(i) for i in items]

        with self._lock:
            return list(self._data.get("members", []))

    def record_unverified_whatsapp_sender(
        self, sender_phone: str, message_id: str, timestamp: str
    ) -> None:
        if self.config.is_aws_enabled:
            table = self._get_table()
            table.put_item(
                Item=_to_ddb_value(
                    {
                        "PK": "UNVERIFIED_WHATSAPP",
                        "SK": f"MSG#{message_id}",
                        "senderPhone": sender_phone,
                        "messageId": message_id,
                        "timestamp": timestamp,
                    }
                )
            )
            return

        with self._lock:
            items = self._data.setdefault("unverifiedWhatsappSenders", [])
            items.append(
                {
                    "senderPhone": sender_phone,
                    "messageId": message_id,
                    "timestamp": timestamp,
                }
            )
            self._save_local()

    # ------------------------------------------------------------------
    # Tara 4.0: User memories, household memories, conversations, idempotency
    # ------------------------------------------------------------------

    def list_user_memories(self, user_key: str) -> List[Dict[str, Any]]:
        if not user_key:
            return []
        if self.config.is_aws_enabled:
            from boto3.dynamodb.conditions import Key  # type: ignore

            items = self._query_all(
                KeyConditionExpression=Key("PK").eq(f"USER#{user_key}")
            )
            return [
                _strip_ddb_keys(i)
                for i in items
                if str(i.get("SK", "")).startswith("UMEM#")
            ]
        with self._lock:
            return [
                dict(m)
                for m in self._data.get("userMemories", [])
                if m.get("userKey") == user_key
            ]

    def get_user_memory(self, user_key: str, memory_id: str) -> Optional[Dict[str, Any]]:
        if not user_key or not memory_id:
            return None
        if self.config.is_aws_enabled:
            raw = self._get_table().get_item(
                Key={"PK": f"USER#{user_key}", "SK": f"UMEM#{memory_id}"}
            ).get("Item")
            return _strip_ddb_keys(raw) if raw else None
        with self._lock:
            return next(
                (
                    dict(m)
                    for m in self._data.get("userMemories", [])
                    if m.get("id") == memory_id and m.get("userKey") == user_key
                ),
                None,
            )

    def put_user_memory(self, user_key: str, memory: Dict[str, Any]) -> Dict[str, Any]:
        record = {**memory, "userKey": user_key, "scope": "personal"}
        if self.config.is_aws_enabled:
            item = _to_ddb_value(dict(record))
            item["PK"] = f"USER#{user_key}"
            item["SK"] = f"UMEM#{record['id']}"
            self._get_table().put_item(Item=item)
            return record
        with self._lock:
            items = self._data.setdefault("userMemories", [])
            idx = next(
                (
                    i
                    for i, x in enumerate(items)
                    if x.get("id") == record["id"] and x.get("userKey") == user_key
                ),
                None,
            )
            if idx is not None:
                items[idx] = record
            else:
                items.append(record)
            self._save_local()
            return record

    def delete_user_memory(self, user_key: str, memory_id: str) -> bool:
        if not user_key or not memory_id:
            return False
        if self.config.is_aws_enabled:
            existing = self.get_user_memory(user_key, memory_id)
            if not existing:
                return False
            self._get_table().delete_item(
                Key={"PK": f"USER#{user_key}", "SK": f"UMEM#{memory_id}"}
            )
            return True
        with self._lock:
            items = self._data.get("userMemories", [])
            remaining = [
                x
                for x in items
                if not (x.get("id") == memory_id and x.get("userKey") == user_key)
            ]
            deleted = len(remaining) != len(items)
            if deleted:
                self._data["userMemories"] = remaining
                self._save_local()
            return deleted

    def list_household_memories(self, household_id: str) -> List[Dict[str, Any]]:
        if not household_id:
            return []
        if self.config.is_aws_enabled:
            from boto3.dynamodb.conditions import Key  # type: ignore

            items = self._query_all(
                KeyConditionExpression=Key("PK").eq(f"HOUSEHOLD#{household_id}")
            )
            return [
                _strip_ddb_keys(i)
                for i in items
                if str(i.get("SK", "")).startswith("HHMEM#")
            ]
        with self._lock:
            return [
                dict(m)
                for m in self._data.get("householdMemories", [])
                if m.get("householdId") == household_id
            ]

    def get_household_memory(
        self, household_id: str, memory_id: str
    ) -> Optional[Dict[str, Any]]:
        return self.get_entity("householdMemories", household_id, memory_id, "HHMEM")

    def put_household_memory(
        self, household_id: str, memory: Dict[str, Any]
    ) -> Dict[str, Any]:
        record = {**memory, "householdId": household_id, "scope": "household"}
        return self.put_entity("householdMemories", record, "HHMEM")

    def delete_household_memory(self, household_id: str, memory_id: str) -> bool:
        return self.delete_entity("householdMemories", household_id, memory_id, "HHMEM")

    def list_conversations(
        self,
        user_key: str,
        household_id: Optional[str] = None,
        limit: int = 20,
        offset: int = 0,
    ) -> Dict[str, Any]:
        if not user_key:
            return {"conversations": [], "total": 0, "nextOffset": None}
        if self.config.is_aws_enabled:
            from boto3.dynamodb.conditions import Key  # type: ignore

            items = self._query_all(
                KeyConditionExpression=Key("PK").eq(f"USER#{user_key}")
            )
            prefix = f"CONV#{household_id}#" if household_id else "CONV#"
            rows = [
                _strip_ddb_keys(i)
                for i in items
                if str(i.get("SK", "")).startswith(prefix)
            ]
        else:
            with self._lock:
                rows = [
                    dict(c)
                    for c in self._data.get("conversations", [])
                    if c.get("userKey") == user_key
                    and (household_id is None or c.get("householdId") == household_id)
                ]
        rows.sort(key=lambda c: str(c.get("updatedAt") or ""), reverse=True)
        total = len(rows)
        safe_limit = max(1, min(50, int(limit or 20)))
        safe_offset = max(0, int(offset or 0))
        page = rows[safe_offset : safe_offset + safe_limit]
        next_offset = safe_offset + safe_limit if safe_offset + safe_limit < total else None
        return {"conversations": page, "total": total, "nextOffset": next_offset}

    def get_conversation(
        self, user_key: str, household_id: str, conversation_id: str
    ) -> Optional[Dict[str, Any]]:
        if not user_key or not household_id or not conversation_id:
            return None
        if self.config.is_aws_enabled:
            raw = self._get_table().get_item(
                Key={
                    "PK": f"USER#{user_key}",
                    "SK": f"CONV#{household_id}#{conversation_id}",
                }
            ).get("Item")
            if not raw:
                return None
            clean = _strip_ddb_keys(raw)
            if clean.get("userKey") != user_key or clean.get("householdId") != household_id:
                return None
            return clean
        with self._lock:
            return next(
                (
                    dict(c)
                    for c in self._data.get("conversations", [])
                    if c.get("id") == conversation_id
                    and c.get("userKey") == user_key
                    and c.get("householdId") == household_id
                ),
                None,
            )

    def put_conversation(self, conversation: Dict[str, Any]) -> Dict[str, Any]:
        user_key = conversation["userKey"]
        household_id = conversation["householdId"]
        conv_id = conversation["id"]
        if self.config.is_aws_enabled:
            item = _to_ddb_value(dict(conversation))
            item["PK"] = f"USER#{user_key}"
            item["SK"] = f"CONV#{household_id}#{conv_id}"
            self._get_table().put_item(Item=item)
            return conversation
        with self._lock:
            items = self._data.setdefault("conversations", [])
            idx = next(
                (
                    i
                    for i, x in enumerate(items)
                    if x.get("id") == conv_id
                    and x.get("userKey") == user_key
                    and x.get("householdId") == household_id
                ),
                None,
            )
            if idx is not None:
                items[idx] = conversation
            else:
                items.append(conversation)
            self._save_local()
            return conversation

    def list_conversation_turns(
        self,
        user_key: str,
        household_id: str,
        conversation_id: str,
        limit: int = 50,
        offset: int = 0,
    ) -> Dict[str, Any]:
        if not user_key or not household_id or not conversation_id:
            return {"turns": [], "total": 0, "nextOffset": None}
        if self.config.is_aws_enabled:
            from boto3.dynamodb.conditions import Key  # type: ignore

            items = self._query_all(
                KeyConditionExpression=Key("PK").eq(
                    f"CONV#{household_id}#{conversation_id}"
                )
            )
            rows = [
                _strip_ddb_keys(i)
                for i in items
                if str(i.get("SK", "")).startswith("MSG#")
                and i.get("userKey") == user_key
                and i.get("householdId") == household_id
            ]
        else:
            with self._lock:
                rows = [
                    dict(t)
                    for t in self._data.get("conversationMessages", [])
                    if t.get("conversationId") == conversation_id
                    and t.get("userKey") == user_key
                    and t.get("householdId") == household_id
                ]
        rows.sort(key=lambda t: str(t.get("createdAt") or ""))
        total = len(rows)
        safe_limit = max(1, min(100, int(limit or 50)))
        safe_offset = max(0, int(offset or 0))
        page = rows[safe_offset : safe_offset + safe_limit]
        next_offset = safe_offset + safe_limit if safe_offset + safe_limit < total else None
        return {"turns": page, "total": total, "nextOffset": next_offset}

    def put_conversation_turn(self, turn: Dict[str, Any]) -> Dict[str, Any]:
        household_id = turn["householdId"]
        conv_id = turn["conversationId"]
        turn_id = turn["id"]
        created_at = str(turn.get("createdAt") or "")
        if self.config.is_aws_enabled:
            item = _to_ddb_value(dict(turn))
            item["PK"] = f"CONV#{household_id}#{conv_id}"
            item["SK"] = f"MSG#{created_at}#{turn_id}"
            self._get_table().put_item(Item=item)
            return turn
        with self._lock:
            items = self._data.setdefault("conversationMessages", [])
            idx = next((i for i, x in enumerate(items) if x.get("id") == turn_id), None)
            if idx is not None:
                items[idx] = turn
            else:
                items.append(turn)
            self._save_local()
            return turn

    def delete_conversation(
        self, user_key: str, household_id: str, conversation_id: str
    ) -> bool:
        conv = self.get_conversation(user_key, household_id, conversation_id)
        if not conv:
            return False
        if self.config.is_aws_enabled:
            from boto3.dynamodb.conditions import Key  # type: ignore

            table = self._get_table()
            msg_items = self._query_all(
                KeyConditionExpression=Key("PK").eq(
                    f"CONV#{household_id}#{conversation_id}"
                )
            )
            for msg in msg_items:
                if msg.get("userKey") == user_key:
                    table.delete_item(Key={"PK": msg["PK"], "SK": msg["SK"]})
            table.delete_item(
                Key={
                    "PK": f"USER#{user_key}",
                    "SK": f"CONV#{household_id}#{conversation_id}",
                }
            )
            return True
        with self._lock:
            convs = self._data.get("conversations", [])
            self._data["conversations"] = [
                c
                for c in convs
                if not (
                    c.get("id") == conversation_id
                    and c.get("userKey") == user_key
                    and c.get("householdId") == household_id
                )
            ]
            msgs = self._data.get("conversationMessages", [])
            self._data["conversationMessages"] = [
                m
                for m in msgs
                if not (
                    m.get("conversationId") == conversation_id
                    and m.get("userKey") == user_key
                    and m.get("householdId") == household_id
                )
            ]
            self._save_local()
            return True

    def clear_user_conversations(
        self, user_key: str, household_id: Optional[str] = None
    ) -> int:
        count = 0
        # Always delete the first page because deleting rows changes offset pagination.
        while True:
            listed = self.list_conversations(user_key, household_id=household_id, limit=50, offset=0)
            page = listed["conversations"]
            if not page:
                break
            deleted_on_page = 0
            for conv in page:
                if self.delete_conversation(user_key, conv["householdId"], conv["id"]):
                    count += 1
                    deleted_on_page += 1
            if not deleted_on_page:
                break
        return count

    def get_idempotency_record(
        self, user_key: str, household_id: str, idempotency_key: str
    ) -> Optional[Dict[str, Any]]:
        if not user_key or not household_id or not idempotency_key:
            return None
        if self.config.is_aws_enabled:
            raw = self._get_table().get_item(
                Key={
                    "PK": f"IDEMP#{user_key}#{household_id}",
                    "SK": f"REQ#{idempotency_key}",
                }
            ).get("Item")
            if not raw:
                return None
            record = _strip_ddb_keys(raw)
            if record.get("expiresAt") and str(record["expiresAt"]) <= datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"):
                self._get_table().delete_item(Key={"PK": f"IDEMP#{user_key}#{household_id}", "SK": f"REQ#{idempotency_key}"})
                return None
            return record
        with self._lock:
            record = next(
                (
                    dict(r)
                    for r in self._data.get("idempotencyRecords", [])
                    if r.get("userKey") == user_key
                    and r.get("householdId") == household_id
                    and r.get("idempotencyKey") == idempotency_key
                ),
                None,
            )
            if record and record.get("expiresAt") and str(record["expiresAt"]) <= datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"):
                self._data["idempotencyRecords"] = [
                    item for item in self._data.get("idempotencyRecords", [])
                    if not (item.get("userKey") == user_key and item.get("householdId") == household_id and item.get("idempotencyKey") == idempotency_key)
                ]
                self._save_local()
                return None
            return record

    def put_idempotency_record(
        self,
        user_key: str,
        household_id: str,
        idempotency_key: str,
        response_payload: Dict[str, Any],
    ) -> Dict[str, Any]:
        record = {
            "id": idempotency_key,
            "userKey": user_key,
            "householdId": household_id,
            "idempotencyKey": idempotency_key,
            "response": response_payload,
            "createdAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "expiresAt": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat().replace("+00:00", "Z"),
        }
        if self.config.is_aws_enabled:
            item = _to_ddb_value(dict(record))
            item["PK"] = f"IDEMP#{user_key}#{household_id}"
            item["SK"] = f"REQ#{idempotency_key}"
            self._get_table().put_item(Item=item)
            return record
        with self._lock:
            records = self._data.setdefault("idempotencyRecords", [])
            records.append(record)
            if len(records) > 200:
                self._data["idempotencyRecords"] = records[-200:]
            self._save_local()
            return record
