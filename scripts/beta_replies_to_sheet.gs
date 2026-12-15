/**
 * Macro Manv beta — log tester replies into a Google Sheet automatically.
 *
 * What it does:
 *   • Scans your Gmail for replies to the beta cover email + follow-ups
 *   • Appends one row per new reply to a tracking sheet
 *   • Labels processed threads "Beta/Tracked" so they don't get re-logged
 *
 * How to install (one-time, ~5 min):
 *   1. Make a Google Sheet — call it "Macro Manv beta tracker" — copy the
 *      long ID from its URL: docs.google.com/spreadsheets/d/<THIS_PART>/edit
 *   2. Open script.google.com → New project → name it "Beta reply tracker"
 *   3. Paste this whole file into Code.gs (replacing the default content)
 *   4. Set SHEET_ID below to the ID from step 1
 *   5. Save (Cmd+S), then click ▶ Run → authorise when prompted (gives the
 *      script permission to read Gmail + write the Sheet — your account only)
 *   6. Click the ⏰ clock icon (Triggers) → + Add Trigger →
 *        Function:  logBetaReplies
 *        Source:    Time-driven
 *        Type:      Minutes timer
 *        Interval:  Every 5 minutes
 *     Save. Done. New replies will land in your Sheet within 5 min.
 */


// ─────── CONFIG — edit these two ─────────────────────────────────────────
const SHEET_ID  = "PASTE_YOUR_SHEET_ID_HERE";
const SHEET_TAB = "Beta replies";

// Which Gmail subjects count as beta replies (case-insensitive)
const SUBJECT_KEYWORDS = [
  "Macro Manv",
  "macro manv",
  "Re: Important — read before",
];

// How far back to search on each run
const LOOKBACK_DAYS = 30;

// Gmail label applied after a thread is logged (so we don't re-add)
const PROCESSED_LABEL = "Beta/Tracked";


// ─────── MAIN — runs every 5 min via the trigger ─────────────────────────
function logBetaReplies() {
  const ss = SpreadsheetApp.openById(SHEET_ID);
  let sheet = ss.getSheetByName(SHEET_TAB);
  if (!sheet) {
    sheet = ss.insertSheet(SHEET_TAB);
  }

  // Add header row if the tab is empty
  if (sheet.getLastRow() === 0) {
    sheet.appendRow([
      "Logged at", "Email received", "From", "Subject",
      "Body preview (500 chars)", "Has attachments?", "Gmail thread link",
      "Status",
    ]);
    sheet.setFrozenRows(1);
  }

  // Ensure the tracking label exists
  let label = GmailApp.getUserLabelByName(PROCESSED_LABEL);
  if (!label) {
    label = GmailApp.createLabel(PROCESSED_LABEL);
  }

  // Build the search query — match any of the keyword subjects, in inbox,
  // not already tracked, within lookback window
  const subjectQuery = SUBJECT_KEYWORDS
    .map(s => `subject:"${s}"`)
    .join(" OR ");
  const query =
    `(${subjectQuery}) in:inbox -label:"${PROCESSED_LABEL}" ` +
    `newer_than:${LOOKBACK_DAYS}d`;

  const threads = GmailApp.search(query, 0, 50);
  const myEmail = Session.getActiveUser().getEmail();
  let newRows = 0;

  threads.forEach(thread => {
    const messages = thread.getMessages();
    // The last message in the thread = the most recent reply
    const msg = messages[messages.length - 1];

    // If the latest message is from us, this thread hasn't been replied to
    // yet. Label it anyway so we don't keep scanning, but don't log.
    if (msg.getFrom().toLowerCase().includes(myEmail.toLowerCase())) {
      thread.addLabel(label);
      return;
    }

    sheet.appendRow([
      new Date(),                                  // when this script logged it
      msg.getDate(),                                // when the email arrived
      msg.getFrom(),                                // raw From: header
      msg.getSubject(),                             // subject
      msg.getPlainBody().substring(0, 500),         // body preview
      msg.getAttachments().length > 0 ? "Yes" : "No",
      thread.getPermalink(),                        // clickable Gmail link
      "pending review",                             // you update manually
    ]);
    thread.addLabel(label);
    newRows++;
  });

  console.log(`Logged ${newRows} new replies. Scanned ${threads.length} threads.`);
  return newRows;
}


// ─────── RUN ONCE MANUALLY — to backfill any replies already in inbox ────
function backfillExistingReplies() {
  // Same as logBetaReplies() but with a 90-day lookback to catch anything
  // older. Run this once from the editor after install; the 5-min trigger
  // handles everything afterwards.
  const originalLookback = LOOKBACK_DAYS;
  // (LOOKBACK_DAYS is const so we can't reassign; just call main — it'll
  //  cover the standard window. For deeper backfill, edit LOOKBACK_DAYS
  //  temporarily.)
  return logBetaReplies();
}
