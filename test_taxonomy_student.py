"""Student/Thai-campus vocabulary and boundary cases for the taxonomy."""

from datetime import date
from decimal import Decimal

import pytest

from parser import (
    CommandKind,
    IncompleteCommand,
    TransactionCommand,
    UnresolvedCommand,
    parse_command,
)
from taxonomy import classify_item, has_supported_item_prefix

TODAY = date(2026, 9, 14)


def assert_expense(text: str, amount: str, category: str) -> TransactionCommand:
    command = parse_command(text, now=TODAY)
    assert isinstance(command, TransactionCommand), (text, command)
    assert command.kind is CommandKind.EXPENSE, (text, command)
    assert command.amount == Decimal(amount), (text, command)
    assert command.category == category, (text, command)
    return command


def assert_income(text: str, amount: str, category: str) -> TransactionCommand:
    command = parse_command(text, now=TODAY)
    assert isinstance(command, TransactionCommand), (text, command)
    assert command.kind is CommandKind.INCOME, (text, command)
    assert command.amount == Decimal(amount), (text, command)
    assert command.category == category, (text, command)
    return command


@pytest.mark.parametrize(
    "text",
    ["ชา 40", "ชาไทย 25", "ชานม 30", "ชานมไข่มุก 45", "ชาเขียว 40", "ชามะนาว 35"],
)
def test_tea_and_tea_compounds_are_food(text):
    command = assert_expense(text, text.rsplit(" ", 1)[1], "อาหาร")
    assert command.description in text


@pytest.mark.parametrize("word", ["วิชา", "ประชา", "ชาติ", "ชาวบ้าน"])
def test_cha_inside_or_as_a_non_food_word_is_never_food(word):
    assert classify_item(word) is None
    assert not has_supported_item_prefix(f"{word} 500")
    command = parse_command(f"{word} 50", now=TODAY)
    assert isinstance(command, IncompleteCommand)
    assert command.transaction_type is None


@pytest.mark.parametrize("text", ["รับชาติ 500", "รับชาวบ้าน 500", "เสียชาตินี้ 500"])
def test_boundary_sensitive_verbs_stay_unresolved_before_non_food_cha(text):
    command = parse_command(text, now=TODAY)
    assert isinstance(command, UnresolvedCommand), (text, command)


@pytest.mark.parametrize(
    "text",
    [
        "กะเพรา 50",
        "กระเพรา 50",
        "ส้มตำ 40",
        "ไก่ทอด 35",
        "หมูปิ้ง 10",
        "ลูกชิ้น 20",
        "มาม่า 18",
        "บะหมี่ 45",
        "โจ๊ก 30",
        "ข้าวเหนียว 15",
        "ขนมปัง 25",
        "เค้ก 60",
        "ไอศกรีม 30",
        "ไอติม 15",
        "บิงซู 89",
        "น้ำปั่น 35",
        "โกโก้ 40",
        "มัทฉะ 55",
        "อาหารตามสั่ง 60",
        "ข้าวกล่อง 45",
    ],
)
def test_student_food_vocabulary_is_food(text):
    assert_expense(text, text.rsplit(" ", 1)[1], "อาหาร")


@pytest.mark.parametrize(
    "text",
    [
        "แกร็บ 85",
        "grab 85",
        "Bolt 60",
        "วิน 30",
        "นั่งวิน 25",
        "วินมอเตอร์ไซค์ 30",
        "รถตู้ 25",
        "รถสองแถว 20",
        "เรือ 20",
        "ค่าเดินทาง 50",
    ],
)
def test_student_transport_vocabulary_is_transport(text):
    assert_expense(text, text.rsplit(" ", 1)[1], "เดินทาง")


@pytest.mark.parametrize("word", ["วินัย", "วิตามิน"])
def test_win_only_matches_as_a_whole_word(word):
    assert classify_item(word) is None
    command = parse_command(f"{word} 50", now=TODAY)
    assert isinstance(command, IncompleteCommand)
    assert command.transaction_type is None
    assert isinstance(parse_command(f"รับ{word} 50", now=TODAY), UnresolvedCommand)


@pytest.mark.parametrize(
    "text",
    [
        "ค่าชีท 50",
        "ชีทเรียน 80",
        "ปริ้นงาน 20",
        "ปริ้นเอกสาร 30",
        "ถ่ายเอกสาร 15",
        "เครื่องเขียน 60",
        "ปากกา 25",
        "สมุด 20",
        "คอร์สเรียน 500",
    ],
)
def test_student_education_vocabulary_is_education(text):
    assert_expense(text, text.rsplit(" ", 1)[1], "การศึกษา")


@pytest.mark.parametrize(
    "text",
    [
        "เซเว่น 50",
        "7-11 50",
        "7/11 50",
        "ของใช้ส่วนตัว 120",
        "สบู่ 35",
        "ยาสีฟัน 45",
        "ซักผ้า 30",
        "ค่าซักผ้า 30",
    ],
)
def test_student_shopping_vocabulary_is_shopping(text):
    assert_expense(text, text.rsplit(" ", 1)[1], "ชอปปิง")


def test_seven_eleven_is_not_rejected_as_multiple_amounts():
    command = assert_expense("7-11 50", "50", "ชอปปิง")
    assert command.description == "เซเว่น"


@pytest.mark.parametrize(
    ("text", "expected_date", "category"),
    [
        ("7/11/2026 ข้าว 50", date(2026, 11, 7), "อาหาร"),
        ("7-11-2026 ข้าว 50", date(2026, 11, 7), "อาหาร"),
        ("7/11/2569 เซเว่น 50", date(2026, 11, 7), "ชอปปิง"),
        ("7/11/2026 7-11 50", date(2026, 11, 7), "ชอปปิง"),
    ],
)
def test_seven_eleven_alias_does_not_corrupt_november_seventh_dates(
    text, expected_date, category
):
    command = assert_expense(text, "50", category)
    assert command.transaction_date == expected_date


@pytest.mark.parametrize(
    "text",
    [
        "ค่าส่ง 40",
        "ค่าธรรมเนียม 20",
        "เน็ตมือถือ 300",
        "เติมเงินมือถือ 100",
    ],
)
def test_student_bill_vocabulary_is_bills(text):
    assert_expense(text, text.rsplit(" ", 1)[1], "บิลและบริการ")


@pytest.mark.parametrize(
    "text",
    [
        "ได้ค่าขนม 500",
        "แม่โอนให้ 500",
        "พ่อโอนให้ 500",
        "ผู้ปกครองโอนให้ 500",
        "ทุนการศึกษา 1000",
        "เงินรางวัล 200",
    ],
)
def test_student_income_contexts_are_income(text):
    assert_income(text, text.rsplit(" ", 1)[1], "เงินได้รับ")


@pytest.mark.parametrize("text", ["ค่าขนม 500", "ค่าขนม"])
def test_bare_allowance_word_is_never_income(text):
    command = parse_command(text, now=TODAY)
    assert not (
        isinstance(command, TransactionCommand) and command.kind is CommandKind.INCOME
    ), (text, command)


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("ไม่ได้ซื้อชานม 40", "ปฏิเสธ"),
        ("จะซื้อชาไทย 25", "ยังไม่เกิดขึ้น"),
        ("ไม่ได้จ่ายค่าเดินทาง 50", "ปฏิเสธ"),
        ("จะจ่ายค่าชีท 100", "ยังไม่เกิดขึ้น"),
        ("ไม่ได้ซื้อเซเว่น 50", "ปฏิเสธ"),
        ("ชานม 30 40", "มากกว่าหนึ่งค่า"),
    ],
)
def test_new_vocabulary_keeps_the_existing_safety_guards(text, reason):
    command = parse_command(text, now=TODAY)
    assert isinstance(command, UnresolvedCommand), (text, command)
    assert reason in command.reason


@pytest.mark.parametrize(
    "text",
    [
        "ค่าส่วนกลาง 200",
        "ค่าตัดผม 150",
        "ค่ายางรถ 500",
        "ค่าคอมพิวเตอร์ 900",
        "ค่าบัตรคอนโด 100",
        "150 ค่าตัดผม",
        "วันนี้ ค่าตัดผม 150 บาท",
    ],
)
def test_unknown_fee_phrase_is_an_uncategorized_expense(text):
    amount = "".join(character for character in text if character.isdigit())
    command = assert_expense(text, amount, "อื่นๆ")
    assert command.inference_rule == "expense.fee_prefix"
    assert command.description.startswith("ค่า")


@pytest.mark.parametrize(
    ("text", "category"),
    [
        ("ค่าข้าว 50", "อาหาร"),
        ("ค่าชานม 40", "อาหาร"),
        ("ค่าวิน 20", "เดินทาง"),
        ("ค่าแท็กซี่ 90", "เดินทาง"),
        ("ค่าหอ 3000", "ที่พัก"),
        ("ค่ายา 80", "สุขภาพ"),
        ("ค่าเรียนพิเศษ 500", "การศึกษา"),
        ("ค่าข้าวเมื่อคืน 60", "อาหาร"),
    ],
)
def test_fee_phrase_keeps_the_category_of_a_known_item(text, category):
    command = assert_expense(text, text.rsplit(" ", 1)[1], category)
    assert command.inference_rule != "expense.fee_prefix"


@pytest.mark.parametrize(
    "description",
    [
        # Not money spent.
        "ค่าเฉลี่ย",
        "ค่าเงิน",
        "ค่านิยม",
        "ค่าความดัน",
        "ค่าน้ำตาล",
        "ค่าฝุ่น",
        # May just as well have been received.
        "ค่าจ้าง",
        "ค่าแรง",
        "ค่าคอมมิชชั่น",
        "ค่าตอบแทน",
        "ค่าสอน",
        "ค่าสอนพิเศษ",
        "ค่าทิป",
        "ค่าขายของ",
        "ค่าขนมจากแม่",
        "ค่าขนมแม่ให้",
        "ค่าขนมพ่อโอนให้",
        "ค่าข้าวเพื่อนคืน",
        "ค่ามัดจำได้คืน",
        # Doubtful wording or not the word ค่า at all.
        "ค่าตัดผมยังค้าง",
        "ค่าตัดผมเท่าไหร่",
        "ค่ายอาสา",
        "ค่าาา",
        "ค่า",
    ],
)
def test_doubtful_fee_phrase_is_asked_instead_of_guessed(description):
    command = parse_command(f"{description} 50", now=TODAY)
    assert command == IncompleteCommand(
        None, Decimal("50"), None, TODAY, description, None
    )


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("ไม่ได้จ่ายค่าตัดผม 150", "ปฏิเสธ"),
        ("จะจ่ายค่าส่วนกลาง 200", "ยังไม่เกิดขึ้น"),
        ("ค่าตัดผมพรุ่งนี้ 150", "ยังไม่เกิดขึ้น"),
        ("ค่าตัดผม 150 200", "มากกว่าหนึ่งค่า"),
        ("ค่าตัดผม -150", "มากกว่า 0"),
    ],
)
def test_fee_rule_keeps_the_existing_safety_guards(text, reason):
    command = parse_command(text, now=TODAY)
    assert isinstance(command, UnresolvedCommand), (text, command)
    assert reason in command.reason


def test_fee_phrase_without_an_amount_does_not_open_a_draft():
    assert isinstance(parse_command("ค่าตัดผม", now=TODAY), UnresolvedCommand)


def test_explicit_income_wins_over_the_fee_rule():
    assert_income("รับค่าตัดผม 150", "150", "รายรับอื่นๆ")


def test_new_vocabulary_does_not_add_categories():
    from taxonomy import categories

    assert categories("expense")[-1] == "อื่นๆ"
    assert categories("income")[-1] == "รายรับอื่นๆ"
    assert "อาหาร" in categories("expense")
    assert "เดินทาง" in categories("expense")
