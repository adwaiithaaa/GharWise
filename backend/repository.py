"""DynamoDB single-table repository with transparent local demo store fallback."""

import json
import os
import threading
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional


def _today_iso(offset_days: int = 0) -> str:
    return (datetime.now() + timedelta(days=offset_days)).strftime("%Y-%m-%d")


def build_seed_data() -> Dict[str, Any]:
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
            {"id": "bil-1", "householdId": "hh-sharma", "title": "Tata Power Electricity Bill", "category": "Electricity", "amount": 3480, "dueDate": next_week, "status": "Upcoming", "recurring": True, "s3Key": "demo/hh-sharma/electricity-dec.pdf", "extractionMethod": "Demo Sample (Textract ready)"},
            {"id": "bil-2", "householdId": "hh-sharma", "title": "JioFiber Home Broadband", "category": "Internet", "amount": 1179, "dueDate": tomorrow, "status": "Upcoming", "recurring": True, "s3Key": "demo/hh-sharma/broadband-dec.pdf", "extractionMethod": "Demo Sample (Textract ready)"},
            {"id": "bil-3", "householdId": "hh-sharma", "title": "Mahanagar Piped Gas", "category": "Utilities", "amount": 940, "dueDate": today, "status": "Paid", "recurring": True, "s3Key": "demo/hh-sharma/gas-nov.pdf", "extractionMethod": "Demo Sample (Textract ready)"},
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
    }


class HouseholdRepository:
    """Abstracts DynamoDB vs local JSON/in-memory persistence."""

    def __init__(self, config: Any):
        self.config = config
        self._lock = threading.Lock()
        self._local_path = os.path.join(
            os.path.dirname(__file__), ".demo_store.json"
        )
        self._data: Dict[str, Any] = self._load_local()

    def _load_local(self) -> Dict[str, Any]:
        if os.path.exists(self._local_path):
            try:
                with open(self._local_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        data = build_seed_data()
        return data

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
                "notifications": [n for n in self._data["notifications"] if n["householdId"] == household_id],
                "integrations": [i for i in self._data["integrations"] if i["householdId"] == household_id],
                "reviewQueue": [r for r in self._data["reviewQueue"] if r["householdId"] == household_id],
            }

    def _get_dynamodb_bundle(self, household_id: str) -> Dict[str, Any]:
        import boto3  # type: ignore
        from boto3.dynamodb.conditions import Key  # type: ignore

        ddb = boto3.resource("dynamodb", region_name=self.config.aws_region)
        table = ddb.Table(self.config.dynamodb_table)
        resp = table.query(KeyConditionExpression=Key("PK").eq(f"HOUSEHOLD#{household_id}"))
        items = resp.get("Items", [])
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
        }
        for item in items:
            sk = item.get("SK", "")
            if sk == "META":
                bundle["household"] = item
                bundle["households"] = [item]
            else:
                prefix = sk.split("#", 1)[0]
                key = entity_map.get(prefix)
                if key:
                    bundle[key].append(item)
        return bundle

    def put_entity(self, collection: str, entity: Dict[str, Any], sk_prefix: str) -> Dict[str, Any]:
        if self.config.is_aws_enabled:
            import boto3  # type: ignore

            ddb = boto3.resource("dynamodb", region_name=self.config.aws_region)
            table = ddb.Table(self.config.dynamodb_table)
            item = dict(entity)
            item["PK"] = f"HOUSEHOLD#{entity['householdId']}"
            item["SK"] = f"{sk_prefix}#{entity['id']}"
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

    def find_household_by_invite(self, invite_code: str) -> Optional[Dict[str, Any]]:
        code = invite_code.strip().upper()
        with self._lock:
            return next(
                (h for h in self._data["households"] if h["inviteCode"].upper() == code),
                None,
            )

    def create_household(self, household: Dict[str, Any], founder: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock:
            self._data["households"].append(household)
            self._data["members"].append(founder)
            self._save_local()
            return {"household": household, "member": founder}

    def list_all_members(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._data.get("members", []))

    def record_unverified_whatsapp_sender(
        self, sender_phone: str, message_id: str, timestamp: str
    ) -> None:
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
