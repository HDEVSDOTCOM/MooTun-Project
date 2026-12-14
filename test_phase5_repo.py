from datetime import datetime, time, timezone
from hashlib import sha256

import pytest

from category_style import DEFAULT_STYLE, HUE_KEYS, ICON_KEYS
from models import PendingAction, PendingTransaction
from repository import (
    DELETE_ALL_TARGET_SENTINEL,
    DeleteOutcome,
    RestoreOutcome,
    UserCategoryValidationError,
    add_transaction,
    category_totals,
    create_export_token,
    create_pending_action,
    create_pending_transaction,
    create_user_category,
    delete_transaction_with_undo,
    delete_user_category,
    execute_delete_all,
    fetch_export_transactions,
    get_user_category,
    get_user_data_summary,
    list_user_categories,
    load_category_lexicon,
    load_lexicon,
    monthly_summary,
    remember_keyword,
    restore_deleted_transaction,
    update_user_category,
)
from taxonomy import categories, fallback_category
from test_repository import db_session  # noqa: F401

OWNER, OTHER = "U-owner", "U-other"
NOW = datetime(2026, 9, 23, 3, tzinfo=timezone.utc)
DAY = NOW.date()
STYLE = {"icon": "coffee", "hue": "violet"}


def create(db, *, owner=OWNER, kind="expense", name="โรงคั่ว", keywords=None):
    return create_user_category(
        owner, transaction_type=kind, name=name, keywords=[] if keywords is None else keywords,
        session=db, **STYLE,
    )


def test_style_catalog_covers_taxonomy_and_has_unique_icons():
    assert set(DEFAULT_STYLE) == set(categories("expense")) | set(categories("income"))
    assert len(ICON_KEYS) == len(set(ICON_KEYS)) == 26
    assert all(icon in ICON_KEYS and hue in HUE_KEYS for icon, hue in DEFAULT_STYLE.values())


def test_create_normalizes_fields_and_orders_categories(db_session):
    db = db_session
    first = create(db, name="  Cafe\u0301   House  ", keywords=["  Café\tLATTE ", "มัทฉะ"])
    second = create(db, kind="income")
    assert (first.name, first.keywords, first.icon, first.hue) == (
        "Café   House", ["café latte", "มัทฉะ"], "coffee", "violet",
    )
    assert first.created_at is not None
    assert [first.id, second.id] == [item.id for item in list_user_categories(OWNER, session=db)]
    assert first.sort < second.sort
    with pytest.raises(UserCategoryValidationError) as err:
        create(db, name="CAFÉ House")
    assert err.value.field == "name"
    assert load_category_lexicon(OWNER, session=db) == {
        "café latte": ("expense", first.name), "มัทฉะ": ("expense", first.name),
    }
    assert load_category_lexicon(OTHER, session=db) == {}


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"name": "  "}, "name"), ({"name": "x" * 41}, "name"),
        ({"name": " เงินเดือน "}, "name"), ({"name": "อาหาร"}, "name"),
        ({"transaction_type": "transfer"}, "transaction_type"),
        ({"icon": "unknown"}, "icon"), ({"hue": "unknown"}, "hue"),
        ({"keywords": ["white  tea", " WHITE TEA "]}, "keywords"),
        ({"keywords": ["x" * 41]}, "keywords"),
        ({"keywords": [f"item {i}" for i in range(21)]}, "keywords"),
        ({"keywords": ["  "]}, "keywords"), ({"keywords": "tea"}, "keywords"),
        ({"keywords": ["จ่าย"]}, "keywords"), ({"keywords": ["ลบข้อมูลทั้งหมด"]}, "keywords"),
        ({"keywords": ["๑,๒๓๔.๐๐"]}, "keywords"), ({"keywords": ["42"]}, "keywords"),
    ],
)
def test_invalid_category_fields(db_session, overrides, field):
    fields = dict(name="โรงคั่ว", transaction_type="expense", keywords=[], **STYLE)
    with pytest.raises(UserCategoryValidationError) as err:
        create_user_category(OWNER, **(fields | overrides), session=db_session)
    assert err.value.field == field
    assert list_user_categories(OWNER, session=db_session) == []


def test_keyword_clashes_are_scoped_by_owner_and_type(db_session):
    db = db_session
    first = create(db, name="โรงคั่ว", keywords=["Oat Latte"])
    second = create(db, name="ร้านชา", keywords=["Matcha"])
    with pytest.raises(UserCategoryValidationError) as err:
        create(db, name="ร้านใหม่", keywords=["  OAT  latte "])
    assert err.value.field == "keywords"
    with pytest.raises(UserCategoryValidationError) as err:
        update_user_category(OWNER, second.id, name=second.name, keywords=["oat latte"], session=db, **STYLE)
    assert err.value.field == "keywords"
    create(db, owner=OTHER, name=first.name, keywords=["oat latte"])
    income = create(db, kind="income", name=first.name, keywords=["oat latte"])
    assert load_category_lexicon(OWNER, session=db) == {"matcha": ("expense", second.name)}
    assert load_category_lexicon(OWNER, transaction_type="income", session=db) == {
        "oat latte": ("income", income.name),
    }
    assert load_category_lexicon(OTHER, session=db) == {"oat latte": ("expense", first.name)}


def test_limit_is_total_across_types_and_per_owner(db_session):
    db = db_session
    for i in range(30):
        create(db, kind="expense" if i % 2 else "income", name=f"ร้าน {i}")
    with pytest.raises(UserCategoryValidationError, match="30"):
        create(db, name="ร้านที่ 31")
    assert len(list_user_categories(OWNER, session=db)) == 30
    assert create(db, owner=OTHER).id is not None


def test_category_lookup_and_mutations_are_owner_scoped(db_session):
    db = db_session
    row = create(db)
    for not_found in (row.id, row.id + 100, 0, 10**30):
        assert get_user_category(OTHER, not_found, session=db) is None
        assert update_user_category(OTHER, not_found, name="ชื่อใหม่", keywords=[], session=db, **STYLE) is None
        assert delete_user_category(OTHER, not_found, session=db) is None
    assert get_user_category(OWNER, row.id, session=db).name == "โรงคั่ว"


@pytest.mark.parametrize("kind", ["expense", "income"])
def test_rename_and_remove_cascade_without_changing_money_or_occ(db_session, kind):
    db = db_session
    fallback = fallback_category(kind)
    other_kind = "income" if kind == "expense" else "expense"
    row = create(db, kind=kind, keywords=["ลาเต้"])
    old = row.name
    other_owner = create(db, owner=OTHER, kind=kind, name=old, keywords=["ลาเต้"])
    same_name_other_type = create(db, kind=other_kind, name=old)
    active = add_transaction(OWNER, kind, "19.99", old, occurred_on=DAY, session=db)
    deleted = add_transaction(OWNER, kind, "12.34", old, occurred_on=DAY, occurred_time=time(9), session=db)
    deleted_id = deleted.id
    untouched_type = add_transaction(OWNER, other_kind, "5", old, occurred_on=DAY, session=db)
    untouched_owner = add_transaction(OTHER, kind, "5", old, occurred_on=DAY, session=db)
    add_transaction(OWNER, kind, "2", fallback, occurred_on=DAY, session=db)
    remember_keyword(OWNER, "flat white", kind, old, now=NOW, session=db)
    remember_keyword(OWNER, "matcha", other_kind, old, now=NOW, session=db)
    remember_keyword(OTHER, "flat white", kind, old, now=NOW, session=db)
    assert create_pending_transaction(
        OWNER, transaction_type=kind, amount="19.01", category=old, description="ลาเต้",
        occurred_on=DAY, now=NOW, session=db,
    )
    draft = db.get(PendingTransaction, OWNER)
    assert delete_transaction_with_undo(OWNER, deleted_id, now=NOW, session=db).outcome is DeleteOutcome.DELETED
    action = db.get(PendingAction, OWNER)
    draft_state = (draft.draft_id, draft.version, draft.amount_satang)
    action_state = (action.action_id, action.version, action.snapshot_amount_satang)
    before = monthly_summary(OWNER, DAY.year, DAY.month, session=db)
    token = create_export_token(OWNER, now=NOW, session=db)
    token_hash = sha256(token.encode()).hexdigest()

    changed = update_user_category(OWNER, row.id, name="กาแฟพิเศษ", keywords=["แฟลตไวท์"], session=db, **STYLE)
    new = changed.name
    assert changed.id == row.id
    assert active.category == draft.category == action.snapshot_category == new
    assert (active.id, new) in {
        (item.id, item.category) for item in fetch_export_transactions(token_hash, now=NOW, session=db)
    }
    assert load_lexicon(OWNER, session=db)["flat white"] == (kind, new)
    assert load_category_lexicon(OWNER, session=db) == {"แฟลตไวท์": (kind, new)}
    assert category_totals(OWNER, DAY.year, DAY.month, kind, session=db) == [
        {"category": new, "satang": 1999, "transaction_count": 1},
        {"category": fallback, "satang": 200, "transaction_count": 1},
    ]
    assert monthly_summary(OWNER, DAY.year, DAY.month, session=db) == before

    result = delete_user_category(OWNER, row.id, session=db)
    assert (result.moved, result.moved_to) == (1, fallback)
    assert get_user_category(OWNER, row.id, session=db) is None
    assert active.category == draft.category == action.snapshot_category == fallback
    assert active.amount_satang == 1999
    assert (draft.draft_id, draft.version, draft.amount_satang) == draft_state
    assert (action.action_id, action.version, action.snapshot_amount_satang) == action_state
    assert (untouched_type.category, untouched_owner.category) == (old, old)
    assert get_user_category(OWNER, same_name_other_type.id, session=db).name == old
    assert get_user_category(OTHER, other_owner.id, session=db).name == old
    assert load_lexicon(OWNER, session=db) == {"matcha": (other_kind, old)}
    assert load_lexicon(OTHER, session=db) == {"flat white": (kind, old), "ลาเต้": (kind, old)}
    assert load_category_lexicon(OWNER, session=db) == {}
    assert category_totals(OWNER, DAY.year, DAY.month, kind, session=db) == [
        {"category": fallback, "satang": 2199, "transaction_count": 2},
    ]
    assert monthly_summary(OWNER, DAY.year, DAY.month, session=db) == before

    restored = restore_deleted_transaction(
        OWNER, action_state[1], expected_action_id=action_state[0], now=NOW, session=db,
    )
    assert restored.outcome is RestoreOutcome.RESTORED
    item = restored.transaction
    assert (item.id, item.category, item.amount_satang, item.occurred_time) == (deleted_id, fallback, 1234, time(9))


def _totals(db, kind):
    return {
        item["category"]: (item["satang"], item["transaction_count"])
        for item in category_totals(OWNER, DAY.year, DAY.month, kind, session=db)
    }


def test_category_totals_are_conserved_across_rename_and_delete(db_session):
    db = db_session
    coffee = create(db, name="กาแฟ")
    snacks = create(db, name="ขนม")
    for amount, category in (("45.50", "กาแฟ"), ("60", "กาแฟ"), ("12.25", "ขนม"), ("100", "อาหาร")):
        add_transaction(OWNER, "expense", amount, category, occurred_on=DAY, session=db)
    before = _totals(db, "expense")
    grand_total = sum(satang for satang, _ in before.values())
    assert before["กาแฟ"] == (10550, 2)

    update_user_category(OWNER, coffee.id, name="คาเฟ่", keywords=[], session=db, **STYLE)
    renamed = _totals(db, "expense")
    assert renamed["คาเฟ่"] == before["กาแฟ"] and "กาแฟ" not in renamed
    assert sum(satang for satang, _ in renamed.values()) == grand_total

    assert delete_user_category(OWNER, snacks.id, session=db).moved == 1
    after = _totals(db, "expense")
    assert "ขนม" not in after and after[fallback_category("expense")] == (1225, 1)
    assert sum(satang for satang, _ in after.values()) == grand_total
    assert after["อาหาร"] == before["อาหาร"]


def test_undo_snapshot_alone_follows_rename_then_restores_with_new_name(db_session):
    db = db_session
    row = create(db, kind="income", name="ติวเตอร์")
    tx = add_transaction(OWNER, "income", "350", row.name, occurred_on=DAY, session=db)
    tx_id = tx.id
    assert delete_transaction_with_undo(OWNER, tx_id, now=NOW, session=db).outcome is DeleteOutcome.DELETED
    action = db.get(PendingAction, OWNER)
    state = (action.action_id, action.version, action.snapshot_amount_satang)
    assert db.get(PendingTransaction, OWNER) is None

    update_user_category(OWNER, row.id, name="สอนพิเศษ", keywords=[], session=db, **STYLE)
    assert action.snapshot_category == "สอนพิเศษ"
    assert (action.action_id, action.version, action.snapshot_amount_satang) == state

    restored = restore_deleted_transaction(OWNER, state[1], expected_action_id=state[0], now=NOW, session=db)
    assert restored.outcome is RestoreOutcome.RESTORED
    assert (restored.transaction.id, restored.transaction.category) == (tx_id, "สอนพิเศษ")
    assert restored.transaction.amount_satang == 35000


def test_delete_all_wipes_even_an_owner_with_only_custom_categories(db_session):
    db = db_session
    owner_id = create(db, keywords=["แฟลตไวท์"]).id
    other_row = create(db, owner=OTHER, keywords=["แฟลตไวท์"])
    before = get_user_data_summary(OWNER, now=NOW, session=db)
    assert before.transaction_count == 0 and not before.has_keywords
    assert before.has_categories and before.has_any_data
    assert create_pending_action(
        OWNER, action_type="confirm_delete_all", target_transaction_id=DELETE_ALL_TARGET_SENTINEL,
        now=NOW, session=db,
    )
    action = db.get(PendingAction, OWNER)
    execute_delete_all(OWNER, action.version, expected_action_id=action.action_id, now=NOW, session=db)
    db.expire_all()  # Delete All intentionally bypasses ORM synchronization.
    assert get_user_category(OWNER, owner_id, session=db) is None
    assert get_user_category(OTHER, other_row.id, session=db) is other_row
    assert not get_user_data_summary(OWNER, now=NOW, session=db).has_any_data
