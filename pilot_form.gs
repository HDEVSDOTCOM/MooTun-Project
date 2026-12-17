/**
 * Builds the MooTun pilot survey (PILOT_TEST.md, "แบบประเมินหลังใช้") in your own Google account.
 *
 * 1. Open https://script.google.com, create a new project and paste this whole file over Code.gs.
 * 2. Choose createPilotForm and press Run, then allow access to Forms and Sheets.
 * 3. The execution log shows three links: the form to share, the form to edit and the answers.
 *
 * Each run makes another form, so run it once per round. No name, email or LINE ID is asked.
 */

const CONSENT_YES = "ยินยอม";
const CONSENT_NO = "ไม่ยินยอม";
const ROLES = ["นักเรียน", "ครู", "อื่นๆ"];

// Same wording as PILOT_TEST.md: test_pilot_form.py compares the two.
const RATINGS = [
  "ฉันเริ่มใช้งานบอตได้โดยไม่ต้องมีคนช่วย",
  "การจดรายการผ่าน LINE ทำได้รวดเร็ว",
  "บอตเข้าใจจำนวนเงิน ประเภท และหมวดหมู่ได้ถูกต้อง",
  "ข้อความตอบกลับและวิธีแก้ข้อผิดพลาดเข้าใจง่าย",
  "หน้าสรุปช่วยให้ฉันเห็นภาพการใช้เงินของตนเอง",
  "ฉันรู้สึกว่าข้อมูลของฉันได้รับการดูแลอย่างเหมาะสม",
  "ฉันต้องการใช้บอตนี้ต่อหลังจบการทดลอง",
];
const OPEN_QUESTIONS = [
  "ฟีเจอร์ใดมีประโยชน์ที่สุด เพราะอะไร",
  "ขั้นตอนไหนทำให้สับสนหรือเสียเวลามากที่สุด",
  "มีข้อความใดที่บอตเข้าใจผิด กรุณาเขียนตัวอย่างโดยใช้ตัวเลขสมมติ",
  "หากเพิ่มได้หนึ่งฟีเจอร์ คุณอยากได้อะไร",
];

const INTRO = [
  "แบบประเมินนี้ใช้ปรับปรุงหมูตุ๋น บอตจดรายรับรายจ่ายบน LINE และใช้สรุปผลในพอร์ตโฟลิโอของผู้พัฒนา ใช้เวลาประมาณ 3 นาที",
  "",
  "• ไม่ถามชื่อ อีเมล หรือบัญชี LINE กรุณาอย่าพิมพ์ชื่อหรือยอดเงินจริงในคำตอบ",
  "• รายงานผลเป็นภาพรวมเท่านั้น คำตอบไม่มีผลต่อการเรียนหรือการทำงาน",
  "• หยุดตอบได้ทุกเมื่อก่อนกดส่ง เมื่อส่งแล้วจะลบเฉพาะคำตอบของคุณไม่ได้ เพราะระบบไม่ทราบว่าคำตอบใดเป็นของใคร",
].join("\n");

function createPilotForm() {
  const title = "แบบประเมินการทดลองใช้หมูตุ๋น";
  const form = FormApp.create(title, true);
  form
    .setDescription(INTRO)
    .setCollectEmail(false)
    .setLimitOneResponsePerUser(false) // A limit would make everyone sign in to Google.
    .setPublishingSummary(false) // Respondents must not see each other's answers.
    .setShowLinkToRespondAgain(false)
    .setProgressBar(true)
    .setConfirmationMessage("ส่งแบบประเมินเรียบร้อยแล้ว ขอบคุณที่ร่วมทดลองใช้หมูตุ๋น");

  // Alone on the first page: the choice decides whether the questions are shown at all.
  const consent = form.addMultipleChoiceItem();
  consent
    .setTitle("ยินยอมให้ใช้คำตอบตามรายละเอียดข้างต้นหรือไม่")
    .setChoices([
      consent.createChoice(CONSENT_YES, FormApp.PageNavigationType.CONTINUE),
      consent.createChoice(CONSENT_NO, FormApp.PageNavigationType.SUBMIT),
    ])
    .setRequired(true);

  form.addPageBreakItem().setTitle("ให้คะแนนการใช้งาน").setHelpText("1 = ไม่เห็นด้วยเลย และ 5 = เห็นด้วยมาก");
  form.addMultipleChoiceItem().setTitle("คุณคือ").setChoiceValues(ROLES).setRequired(true);
  RATINGS.forEach((question) => {
    form.addScaleItem()
      .setTitle(question)
      .setBounds(1, 5)
      .setLabels("ไม่เห็นด้วยเลย", "เห็นด้วยมาก")
      .setRequired(true);
  });

  form.addPageBreakItem()
    .setTitle("ความคิดเห็นเพิ่มเติม")
    .setHelpText("ตอบเฉพาะข้อที่ต้องการ กรุณาอย่าพิมพ์ชื่อหรือยอดเงินจริง");
  OPEN_QUESTIONS.forEach((question) => form.addParagraphTextItem().setTitle(question));

  const sheet = SpreadsheetApp.create(title + " (คำตอบ)");
  form.setDestination(FormApp.DestinationType.SPREADSHEET, sheet.getId());

  Logger.log("ลิงก์สำหรับส่งให้ผู้ทดลอง: " + form.getPublishedUrl());
  Logger.log("ลิงก์แก้ไขฟอร์ม: " + form.getEditUrl());
  Logger.log("ลิงก์ดูคำตอบ: " + sheet.getUrl());
}
