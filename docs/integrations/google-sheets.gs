/**
 * LeadForge → Google Sheets (free, no OAuth app needed).
 *
 * 1. Open your Google Sheet → Extensions → Apps Script, paste this file, save.
 * 2. Change SHARED_KEY below to a long random text.
 * 3. Deploy → New deployment → type "Web app" → Execute as: Me, Who has access: Anyone → Deploy.
 *    The first time, Google asks you to authorize it: Review permissions → your account → Advanced →
 *    "Go to … (unsafe)" → Allow (it is your own script, writing only to this sheet).
 * 4. Check it: open the web app URL in a private/incognito window. It must say "LeadForge sheet is live".
 *    "Access denied" means "Who has access" is not Anyone (or the change was not deployed).
 * 5. Add ?key=<your SHARED_KEY> to the URL and paste it in LeadForge → Integrations → Google Sheets.
 * After editing this script, deploy again: Deploy → Manage deployments → edit → Version: New version.
 *
 * Every send appends one row per lead to the "Leads" tab (created on first use). Rows with an id that is
 * already in the sheet are skipped, so sending the same search twice does not duplicate rows.
 */
const SHARED_KEY = 'change-me-to-a-long-random-text';
const COLUMNS = ['id', 'name', 'category', 'phone', 'phone_verdict', 'email', 'email_verdict', 'whatsapp', 'website', 'address',
  'rating', 'score', 'tier', 'status', 'facebook', 'instagram', 'linkedin', 'sources', 'lat', 'lng', 'icebreaker'];

// Lets you (and LeadForge) check the deployment is public. Shows nothing from the sheet.
function doGet() {
  return json_({ ok: true, message: 'LeadForge sheet is live' });
}

function doPost(e) {
  if (!e || !e.parameter || e.parameter.key !== SHARED_KEY) {
    return json_({ ok: false, error: 'bad key' });
  }
  const payload = JSON.parse(e.postData.contents);
  const sheet = sheet_();
  const lastRow = sheet.getLastRow();
  const seen = new Set(lastRow > 1 ? sheet.getRange(2, 1, lastRow - 1, 1).getValues().map((r) => String(r[0])) : []);
  const rows = (payload.leads || [])
    .filter((l) => !seen.has(String(l.id)))
    .map((l) => COLUMNS.map((c) => (Array.isArray(l[c]) ? l[c].join(', ') : l[c] == null ? '' : l[c])));
  if (rows.length) sheet.getRange(sheet.getLastRow() + 1, 1, rows.length, COLUMNS.length).setValues(rows);
  return json_({ ok: true, added: rows.length });
}

function sheet_() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let sh = ss.getSheetByName('Leads');
  if (!sh) {
    sh = ss.insertSheet('Leads');
    sh.appendRow(COLUMNS);
    sh.setFrozenRows(1);
  }
  return sh;
}

function json_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}
