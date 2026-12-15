"""The exported columns, shared by the CSV file and the Google Sheets export."""

from __future__ import annotations

from datetime import timezone
from decimal import Decimal
from typing import Final
from zoneinfo import ZoneInfo

from models import Transaction

BANGKOK = ZoneInfo("Asia/Bangkok")
EXPORT_HEADER: Final = (
    "วันที่", "ประเภท", "หมวดหมู่", "รายการ", "จำนวนเงิน", "บันทึกเมื่อ", "เวลาเกิดรายการ", "บัญชี", "บัญชีปลายทาง",
)
TYPE_LABELS: Final = {"income": "รายรับ", "expense": "รายจ่าย", "transfer": "โอน"}


def export_row(item: Transaction) -> tuple[str | Decimal, ...]:
    created_at = item.created_at
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    return (
        item.occurred_on.isoformat(),
        TYPE_LABELS[item.transaction_type],
        item.category,
        item.description or "",
        item.amount,
        created_at.astimezone(BANGKOK).isoformat(),
        item.occurred_time.isoformat(timespec="minutes") if item.occurred_time else "",
        item.export_account_name or "",
        item.export_to_account_name or "",
    )
