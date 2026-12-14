"""Account vocabulary shared by the ledger and Thai rules parser."""

import unicodedata
from enum import Enum

MAIN_ACCOUNT_NAME = "บัญชีหลัก"
ACCOUNT_KINDS = ("cash", "savings", "debt", "other")
TRANSFER_CATEGORY = "โอน"


class AccountOmitted(Enum):
    VALUE = "omitted"


ACCOUNT_OMITTED = AccountOmitted.VALUE
AccountSelection = int | None | AccountOmitted


def account_name_key(name: str) -> str:
    return "".join(unicodedata.normalize("NFC", name).casefold().split())
