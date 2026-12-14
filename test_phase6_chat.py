from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from ai_parser import build_payload, category_lists
from parser import AccountCommandError, CommandKind, TransactionCommand, parse_command
from repository import account_balances, save_account
from test_chat_cards_webhook import _card_texts, _last, _only_tx, _post, bot, postback, text  # noqa: F401


@pytest.mark.parametrize("message,kind,source,destination", [
    ("ได้เงิน 200 เข้าเงินเก็บ", CommandKind.INCOME, 4, None),
    ("ข้าว 50 จากบัตรเครดิต", CommandKind.EXPENSE, 5, None),
    ("โอน 500 จากบัญชีหลักไปเงินเก็บ", CommandKind.TRANSFER, None, 4),
    ("ย้ายเงิน 500 FOOD MONEY ไป บัญชีหลัก", CommandKind.TRANSFER, 6, None),
    ("กาแฟ 50", CommandKind.EXPENSE, None, None),
])
def test_account_grammar_matches_owner_names(message, kind, source, destination):
    parsed = parse_command(message, accounts={None: "บัญชีหลัก", 4: "เงิน เก็บ", 5: "บัตรเครดิต", 6: "FoodMoney"})
    assert isinstance(parsed, TransactionCommand)
    assert (parsed.kind, parsed.account_id, parsed.to_account_id) == (kind, source, destination)


@pytest.mark.parametrize("text_value", [
    "ข้าว 50 จากบัตรเดบิต", "โอน 500 จากบัญชีหลักไปบัญชีหลัก",
    "โอน -500 จากบัญชีหลักไปบัตรเครดิต", "โอน 1,000,000,000 จากบัญชีหลักไปบัตรเครดิต",
    "โอน 1,00 จากบัญชีหลักไปบัตรเครดิต", "โอน 100+200 จากบัญชีหลักไปบัตรเครดิต",
])
def test_ambiguous_and_invalid_account_commands_do_not_produce_a_transaction(text_value):
    result = parse_command(text_value, accounts={None: "บัญชีหลัก", 2: "บัตรเครดิต"})
    assert isinstance(result, AccountCommandError)
    if text_value.startswith("โอน"):
        assert not result.choices


def test_webhook_account_prompt_transfer_and_undo_are_owner_scoped(bot):
    client, engine, line = bot
    with Session(engine) as session:
        savings = save_account("U-a", session=session, name="เงินเก็บ", kind="savings",
                               icon="other", hue="teal", opening_balance_satang=0)
        savings_id = savings.id
        save_account("U-b", session=session, name="ส่วนตัว", kind="cash", icon="other",
                     hue="blue", opening_balance_satang=99_000)
        session.commit()
    assert _post(client, text("unknown", "ได้เงิน 200 เข้าส่วนตัว")).status_code == 200
    prompt = _last(line)
    picks = [item["action"] for item in prompt["quickReply"]["items"]]
    assert {pick["label"] for pick in picks} == {"บัญชีหลัก", "เงินเก็บ"}
    assert _only_tx(engine) == []
    corrected = next(pick["text"] for pick in picks if pick["label"] == "เงินเก็บ")
    assert _post(client, text("corrected", corrected)).status_code == 200
    receipt = _last(line)
    assert "บัญชี · เงินเก็บ" in _card_texts(receipt["contents"])

    transfer = text("transfer", "โอน 500 จากบัญชีหลักไปเงินเก็บ")
    assert _post(client, transfer, transfer).status_code == 200
    tx, = [item for item in _only_tx(engine) if item.transaction_type == "transfer"]
    assert (tx.account_id, tx.to_account_id, tx.amount) == (None, savings_id, Decimal("500"))
    assert "บัญชี · บัญชีหลัก → เงินเก็บ" in _card_texts(_last(line)["contents"])
    assert _post(client, text("balances", "ยอดบัญชี")).status_code == 200
    standalone = _last(line)["contents"]
    assert _post(client, text("dashboard", "สรุป")).status_code == 200
    assert _last(line)["contents"]["contents"][1] == standalone

    assert _post(client, text("edit", "แก้ 450")).status_code == 200
    assert _post(client, postback("delete", f"a=del&t={tx.id}")).status_code == 200
    assert _post(client, text("undo", "เลิกทำ")).status_code == 200
    with Session(engine) as session:
        assert {row.name: row.balance_satang for row in account_balances("U-a", session=session)} == {
            "บัญชีหลัก": -45_000, "เงินเก็บ": 65_000,
        }


def test_unknown_account_in_batch_retries_the_whole_batch(bot):
    client, engine, line = bot
    assert _post(client, text("batch", "ชาไทย 45\nข้าว 50 จากชื่อผิด")).status_code == 200
    assert _only_tx(engine) == []
    corrected, = _last(line)["quickReply"]["items"]
    assert corrected["action"]["text"] == "ชาไทย 45\nข้าว 50 จากบัญชีหลัก"
    assert _post(client, text("batch-fixed", corrected["action"]["text"])).status_code == 200
    assert len(_only_tx(engine)) == 2


def test_ai_context_supplies_account_names_as_data():
    payload = build_payload("ข้อความตัวอย่าง 70", "2026-12-14", category_lists(), account_names=("บัญชีหลัก", "เงินเก็บ"))
    assert '["บัญชีหลัก", "เงินเก็บ"]' in payload["messages"][0]["content"]
    assert "เงินเก็บ" not in payload["system"]
