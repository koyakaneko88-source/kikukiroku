/**
 * きくきろく：星とメモの保存先（Google Apps Script）
 * スプレッドシートの「拡張機能 → Apps Script」に、この内容を丸ごと貼り付けて使います。
 */
const SHEET_NAME = 'メモ';

function sheet_() {
  const ss = SpreadsheetApp.getActive();
  let sh = ss.getSheetByName(SHEET_NAME);
  if (!sh) {
    sh = ss.insertSheet(SHEET_NAME);
    sh.appendRow(['asin', '題名', '星', 'メモ', '更新日時']);
    sh.setFrozenRows(1);
  }
  return sh;
}

function json_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}

// 全部の星とメモを返す
function doGet() {
  const values = sheet_().getDataRange().getValues();
  const out = {};
  for (let i = 1; i < values.length; i++) {
    const [asin, , stars, memo, updated] = values[i];
    if (asin) out[asin] = { stars: Number(stars) || 0, memo: String(memo || ''), updated: updated };
  }
  return json_(out);
}

// 1冊分の星とメモを保存する（同じ本は上書き）
function doPost(e) {
  const lock = LockService.getScriptLock();
  lock.waitLock(10000);
  try {
    const d = JSON.parse(e.postData.contents);
    if (!d.asin) return json_({ ok: false, error: 'asin がありません' });
    const sh = sheet_();
    const row = [String(d.asin), String(d.title || ''), Math.max(0, Math.min(5, Number(d.stars) || 0)),
                 String(d.memo || '').slice(0, 1000), new Date()];
    const asins = sh.getRange(1, 1, sh.getLastRow(), 1).getValues().map(r => r[0]);
    const i = asins.indexOf(row[0]);
    if (i >= 1) sh.getRange(i + 1, 1, 1, 5).setValues([row]);
    else sh.appendRow(row);
    return json_({ ok: true });
  } catch (err) {
    return json_({ ok: false, error: String(err) });
  } finally {
    lock.releaseLock();
  }
}
