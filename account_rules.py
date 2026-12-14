"""Account vocabulary shared by the ledger and Thai rules parser."""

import unicodedata

MAIN_ACCOUNT_NAME = "บัญชีหลัก"
ACCOUNT_KINDS = ("cash", "savings", "debt", "other")
TRANSFER_CATEGORY = "โอน"


def account_name_key(name: str) -> str:
    return "".join(unicodedata.normalize("NFC", name).casefold().split())
