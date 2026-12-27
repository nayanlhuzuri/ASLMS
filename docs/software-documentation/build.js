// ASLMS software documentation (Government submission). Run: node build.js <out.docx>
const fs = require("fs");
const path = require("path");
const {
  Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell, WidthType, ShadingType,
  AlignmentType, HeadingLevel, BorderStyle, PageBreak, Footer, Header, PageNumber, LevelFormat,
  VerticalAlign, TableLayoutType, PageOrientation,
} = require("docx");

const ref = JSON.parse(fs.readFileSync(path.join(__dirname, "ref.json"), "utf8"));

// ---------- palette and page ----------
const NAVY = "15335A", TEAL = "0E7C7B", GOLD = "B8862B", INK = "1F2933", MUTED = "5B6770";
const PALE = "EEF3F8", PALE_TEAL = "E6F4F3", PALE_GOLD = "FBF4E6", LINE = "C9D3DD", WHITE = "FFFFFF";
const FONT = "Calibri";
const PAGE_W = 11906, PAGE_H = 16838, MARGIN = 1134;
const CW = PAGE_W - 2 * MARGIN; // 9638

// ---------- inline markup: **bold** ----------
function runs(text, opts = {}) {
  const out = [];
  String(text).split(/(\*\*[^*]+\*\*)/).forEach((part) => {
    if (!part) return;
    const bold = part.startsWith("**") && part.endsWith("**");
    out.push(new TextRun({ text: bold ? part.slice(2, -2) : part, bold: bold || opts.bold, color: opts.color, size: opts.size, italics: opts.italics, font: FONT }));
  });
  return out;
}

const P = (text, o = {}) => new Paragraph({ children: runs(text, o), spacing: { after: o.after ?? 120, before: o.before ?? 0, line: o.line ?? 276 }, alignment: o.align });
const H1 = (text) => new Paragraph({ heading: HeadingLevel.HEADING_1, pageBreakBefore: true, children: [new TextRun({ text, font: FONT })] });
const H2 = (text) => new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun({ text, font: FONT })] });
const H3 = (text) => new Paragraph({ heading: HeadingLevel.HEADING_3, children: [new TextRun({ text, font: FONT })] });
const B = (text, level = 0) => new Paragraph({ numbering: { reference: "bullets", level }, children: runs(text), spacing: { after: 60, line: 276 } });
const N = (text, ref_ = "steps") => new Paragraph({ numbering: { reference: ref_, level: 0 }, children: runs(text), spacing: { after: 60, line: 276 } });
const pageBreak = () => new Paragraph({ children: [new PageBreak()] });
const spacer = (after = 120) => new Paragraph({ children: [], spacing: { after } });

const noBorder = { style: BorderStyle.NONE, size: 0, color: WHITE };
const noBorders = { top: noBorder, bottom: noBorder, left: noBorder, right: noBorder, insideHorizontal: noBorder, insideVertical: noBorder };
const thin = { style: BorderStyle.SINGLE, size: 4, color: LINE };
const thinBorders = { top: thin, bottom: thin, left: thin, right: thin };

function cell(children, width, o = {}) {
  return new TableCell({
    children: Array.isArray(children) ? children : [children],
    width: { size: width, type: WidthType.DXA },
    shading: o.fill ? { fill: o.fill, type: ShadingType.CLEAR, color: "auto" } : undefined,
    borders: o.borders ?? thinBorders,
    margins: { top: o.pad ?? 80, bottom: o.pad ?? 80, left: 120, right: 120 },
    verticalAlign: o.valign ?? VerticalAlign.TOP,
    columnSpan: o.span,
  });
}

// Standard data table: header row in navy, zebra rows
function table(headers, rows, widths, o = {}) {
  const total = widths.reduce((a, b) => a + b, 0);
  const head = new TableRow({
    tableHeader: true,
    children: headers.map((h, i) => cell(new Paragraph({ children: runs(h, { bold: true, color: WHITE, size: 20 }), spacing: { after: 0 } }), widths[i], { fill: NAVY })),
  });
  const body = rows.map((r, ri) => new TableRow({
    cantSplit: true,
    children: r.map((c, i) => cell(
      String(c).split("\n").map((line) => new Paragraph({ children: runs(line, { size: 20, bold: o.boldFirst && i === 0 }), spacing: { after: 40 } })),
      widths[i], { fill: ri % 2 ? PALE : WHITE })),
  }));
  return [new Table({ width: { size: total, type: WidthType.DXA }, columnWidths: widths, rows: [head, ...body], layout: TableLayoutType.FIXED }), spacer(160)];
}

// Callout box (one cell, coloured left rule)
function callout(title, lines, fill = PALE_TEAL, rule = TEAL) {
  const kids = [];
  if (title) kids.push(new Paragraph({ children: runs(title, { bold: true, color: rule, size: 21 }), spacing: { after: 60 } }));
  lines.forEach((l) => kids.push(new Paragraph({ children: runs(l, { size: 20 }), spacing: { after: 40 } })));
  return [new Table({
    width: { size: CW, type: WidthType.DXA }, columnWidths: [CW], layout: TableLayoutType.FIXED,
    rows: [new TableRow({ children: [cell(kids, CW, { fill, pad: 140, borders: { top: noBorder, bottom: noBorder, right: noBorder, left: { style: BorderStyle.SINGLE, size: 24, color: rule } } })] })],
  }), spacer(160)];
}

// ---------- brochure pieces ----------
function tile(title, body, fill, accent, width) {
  return cell([
    new Paragraph({ children: [new TextRun({ text: title, bold: true, color: accent, size: 24, font: FONT })], spacing: { after: 80 } }),
    new Paragraph({ children: runs(body, { size: 20, color: INK }), spacing: { after: 0, line: 264 } }),
  ], width, { fill, pad: 180, borders: { top: { style: BorderStyle.SINGLE, size: 18, color: accent }, bottom: noBorder, left: noBorder, right: noBorder } });
}
function gapCell(width) { return cell(new Paragraph({ children: [] }), width, { borders: { top: noBorder, bottom: noBorder, left: noBorder, right: noBorder } }); }

function tileGrid(items, cols, fills) {
  const gap = 200;
  const w = Math.floor((CW - gap * (cols - 1)) / cols);
  const widths = [];
  for (let i = 0; i < cols; i++) { widths.push(w); if (i < cols - 1) widths.push(gap); }
  const total = widths.reduce((a, b) => a + b, 0);
  const rows = [];
  for (let i = 0; i < items.length; i += cols) {
    const cells = [];
    for (let j = 0; j < cols; j++) {
      const it = items[i + j];
      const [fill, accent] = fills[(i + j) % fills.length];
      cells.push(it ? tile(it[0], it[1], fill, accent, w) : gapCell(w));
      if (j < cols - 1) cells.push(gapCell(gap));
    }
    rows.push(new TableRow({ cantSplit: true, children: cells }));
    if (i + cols < items.length) rows.push(new TableRow({ children: widths.map((ww) => cell(new Paragraph({ children: [], spacing: { after: 0 } }), ww, { borders: { top: noBorder, bottom: noBorder, left: noBorder, right: noBorder }, pad: 40 })) }));
  }
  return new Table({ width: { size: total, type: WidthType.DXA }, columnWidths: widths, rows, layout: TableLayoutType.FIXED, borders: noBorders });
}

function statStrip(stats) {
  const w = Math.floor(CW / stats.length);
  const widths = stats.map(() => w);
  return new Table({
    width: { size: w * stats.length, type: WidthType.DXA }, columnWidths: widths, layout: TableLayoutType.FIXED, borders: noBorders,
    rows: [new TableRow({ children: stats.map(([num, label], i) => cell([
      new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: num, bold: true, size: 40, color: i % 2 ? TEAL : NAVY, font: FONT })], spacing: { after: 20 } }),
      new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: label, size: 18, color: MUTED, font: FONT })], spacing: { after: 0 } }),
    ], w, { fill: PALE, pad: 160, borders: { top: noBorder, bottom: noBorder, left: i ? { style: BorderStyle.SINGLE, size: 6, color: WHITE } : noBorder, right: noBorder }, valign: VerticalAlign.CENTER })) })],
  });
}

function stepStrip(steps) {
  const arrowW = 360;
  const w = Math.floor((CW - arrowW * (steps.length - 1)) / steps.length);
  const widths = [];
  steps.forEach((_, i) => { widths.push(w); if (i < steps.length - 1) widths.push(arrowW); });
  const cells = [];
  steps.forEach(([n, title, body], i) => {
    cells.push(cell([
      new Paragraph({ children: [new TextRun({ text: n, bold: true, size: 36, color: GOLD, font: FONT })], spacing: { after: 40 } }),
      new Paragraph({ children: [new TextRun({ text: title, bold: true, size: 22, color: WHITE, font: FONT })], spacing: { after: 80 } }),
      new Paragraph({ children: runs(body, { size: 18, color: "DCE6F0" }), spacing: { after: 0, line: 252 } }),
    ], w, { fill: NAVY, pad: 180, borders: { top: noBorder, bottom: noBorder, left: noBorder, right: noBorder } }));
    if (i < steps.length - 1) cells.push(cell(new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: "▶", size: 28, color: GOLD, font: FONT })] }), arrowW, { valign: VerticalAlign.CENTER, borders: { top: noBorder, bottom: noBorder, left: noBorder, right: noBorder } }));
  });
  return new Table({ width: { size: widths.reduce((a, b) => a + b, 0), type: WidthType.DXA }, columnWidths: widths, layout: TableLayoutType.FIXED, borders: noBorders, rows: [new TableRow({ cantSplit: true, children: cells })] });
}

function band(text, sub) {
  return new Table({
    width: { size: CW, type: WidthType.DXA }, columnWidths: [CW], layout: TableLayoutType.FIXED, borders: noBorders,
    rows: [new TableRow({ children: [cell([
      new Paragraph({ children: [new TextRun({ text, bold: true, size: 34, color: NAVY, font: FONT })], spacing: { after: sub ? 40 : 0 } }),
      ...(sub ? [new Paragraph({ children: [new TextRun({ text: sub, size: 21, color: MUTED, font: FONT })], spacing: { after: 0 } })] : []),
    ], CW, { pad: 60, borders: { top: noBorder, left: noBorder, right: noBorder, bottom: { style: BorderStyle.SINGLE, size: 12, color: GOLD } } })] })],
  });
}

// ---------- cover ----------
function cover() {
  const tall = (text, size, color, o = {}) => new Paragraph({ alignment: o.align ?? AlignmentType.LEFT, spacing: { after: o.after ?? 120, before: o.before ?? 0 }, children: [new TextRun({ text, size, color, bold: o.bold, font: FONT, characterSpacing: o.cs })] });
  const block = new Table({
    width: { size: CW, type: WidthType.DXA }, columnWidths: [CW], layout: TableLayoutType.FIXED, borders: noBorders,
    rows: [new TableRow({ height: { value: 9200, rule: "atLeast" }, children: [cell([
      tall("GOVERNMENT OF ASSAM", 22, GOLD, { bold: true, cs: 60, before: 600, after: 1400 }),
      tall("ASLMS", 110, WHITE, { bold: true, after: 60 }),
      tall("Assam State Litigation Management System", 40, WHITE, { after: 500 }),
      tall("Every government case before the Gauhati High Court,", 28, "DCE6F0", { after: 40 }),
      tall("tracked in one place, from the court’s own data.", 28, "DCE6F0", { after: 1400 }),
      new Paragraph({ border: { top: { style: BorderStyle.SINGLE, size: 8, color: GOLD, space: 12 } }, children: [new TextRun({ text: "Software Documentation", size: 30, bold: true, color: WHITE, font: FONT })], spacing: { after: 60 } }),
      tall("Product overview · System requirements and design · Security · Operations", 21, "DCE6F0", { after: 0 }),
    ], CW, { fill: NAVY, pad: 600, borders: { top: noBorder, bottom: noBorder, left: noBorder, right: noBorder } })] })],
  });
  const meta = table(["Document", "Details"], [
    ["Title", "ASLMS Software Documentation"],
    ["Owner", "Government of Assam"],
    ["Version", "1.18"],
    ["Date", "27 December 2026"],
    ["Status", "Submitted for review"],
    ["Classification", "For official use"],
  ], [2600, CW - 2600], { boldFirst: true });
  return [block, spacer(400), ...meta];
}

// ---------- brochure ----------
function brochure() {
  const out = [];
  out.push(band("At a glance", "What ASLMS is and why it matters"));
  out.push(spacer(160));
  out.push(P("Government departments in Assam are party to tens of thousands of cases before the Gauhati High Court. Until now, finding a department’s cases, keeping track of hearing dates and knowing who holds a file has depended on manual effort spread across offices. **ASLMS brings it together**: it collects the court’s records through the official eCourts interface every day, recommends each case to the department it most likely belongs to, and gives the department everything it needs to act on time, with a permanent record of who did what.", { line: 300, after: 200 }));
  out.push(tileGrid([
    ["Official court data", "Cause lists, case records, orders and status come only from the official NAPIX interface of eCourts for the Gauhati High Court. No website scraping. Every answer is kept exactly as received."],
    ["Recommend, then claim", "The system scores every case for every department and recommends it. A case becomes a department’s only when a person in that department claims it. Nothing is assigned automatically."],
    ["Never miss a hearing", "Hearing reminders a week ahead and critical alerts within 48 hours, a personal calendar, a daily e-mail digest, and next dates read from new orders for confirmation."],
    ["Accountable file movement", "The case file moves from officer to officer with a remark, a pending action and a due date. Notes are permanent, and every significant action is written to the audit log."],
  ], 2, [[PALE, NAVY], [PALE_TEAL, TEAL], [PALE_TEAL, TEAL], [PALE, NAVY]]));
  out.push(spacer(280));
  out.push(statStrip([["17", "High Court APIs integrated"], ["10", "user types"], [String(ref.functions.length), "grantable functions"], ["24", "case stages"], ["6 h", "backup interval"], ["0", "cloud AI services"]]));
  out.push(pageBreak());

  out.push(band("How it works", "From the court’s records to the officer who acts on them"));
  out.push(spacer(200));
  out.push(stepStrip([
    ["1", "Collect", "Every day the system fetches the cause lists, case records, status and orders from the court’s official interface."],
    ["2", "Recommend", "Each case is scored for every department from counsel codes, names, keywords, linked cases and watchlists."],
    ["3", "Claim and assign", "The department reviews its recommendations, claims its cases and assigns each to a unit and a dealing officer."],
    ["4", "Act and track", "Officers move the file, write notes, upload filings and receive alerts until the case is disposed."],
  ]));
  out.push(spacer(300));
  out.push(band("Who uses it"));
  out.push(spacer(120));
  out.push(...table(["User group", "What ASLMS gives them"], [
    ["Departments", "Case Claim with recommendations, transfers and the unclaimed pool; a case inbox of files with them, their cases, files sent and the department’s cases; assignment to units and officers; department reports and hearing calendar."],
    ["Officers", "The cases with them, pending actions and due dates, the full case record with orders, notes and documents, and alerts by portal and e-mail."],
    ["Standing counsel", "The cases carrying their department’s counsel codes, and the notes and documents shared with counsel."],
    ["State oversight", "A read-only State-wide view: cases by department, hearings, unclaimed cases and overdue actions, with State reports."],
    ["Central operator", "Follow-up of unclaimed cases and data quality, court searches and suggestions to departments."],
    ["Auditors", "Read-only case records and the complete audit log with before-and-after values."],
    ["Super Administrator", "Offices, users and access, department mapping and scoring, data collection, system health and configuration."],
  ], [2400, CW - 2400], { boldFirst: true }));
  out.push(pageBreak());

  out.push(band("Features", "One portal for the whole life of a case"));
  out.push(spacer(160));
  out.push(tileGrid([
    ["Case claim and inbox", "Recommended cases strongest first, with the reasons behind each score; claim, dismiss or suggest another department. An inbox of four tabs: With Me, My Cases, Sent by Me, Department. Cases before any other court entered by hand, looked up at the court first."],
    ["Case page", "Summary, hearings, orders, documents, notes, timeline, parties, linked cases, custody and stage, all read from the ASLMS database."],
    ["Search", "Search ASLMS by CNR, case number, party or advocate, or the text of orders; search the High Court by CNR, case, filing number, party or advocate."],
    ["Hearings and alerts", "Bell and e-mail alerts, a personal calendar, department hearings and the next hearing from the latest court order."],
    ["Cause list", "Any date and bench in court order, with each entry’s recommendation or owner, a Claim button and the original list."],
    ["Notes and documents", "Append-only notes with corrections linked to the original; uploads checked by content and scanned for viruses; visibility per item."],
    ["Case Assistant", "Questions answered from court records, found by meaning as well as by words, with every source cited and every sentence checked against its source. AI summaries of cases and judgments and lists of similar cases, checked the same way. Prepared for the in-house SourceTrace service; until it is connected, a local model on Government servers writes them, never a cloud service."],
    ["Dashboards and reports", "Personal, department and State dashboards; four reports with Excel and PDF export."],
    ["Administration", "Offices in the government hierarchy, users and memberships, user types and functions, department mapping and scoring, and general requests from officers with a track they can follow."],
    ["Data collection", "Live overview with finish estimates, requests carried out at once, automatic collection with load control, and problems and fixes."],
    ["System health", "The state of every court API and ASLMS service, with a limited, audited live test."],
    ["Audit log", "Every significant action, searchable by person, case, office and date, with before-and-after values."],
  ], 3, [[PALE, NAVY], [PALE_TEAL, TEAL], [PALE_GOLD, GOLD]]));
  out.push(spacer(240));
  out.push(...callout("Built for trust", [
    "**Own servers.** All data stays on government infrastructure. No public cloud service and no cloud AI.",
    "**Two-step sign-in.** Password plus a one-time code by e-mail at every sign-in; lock-out after repeated failures.",
    "**Visibility on the server.** What each person may see is decided by the server for every request, by office and role.",
    "**Nothing lost.** Legal records are never deleted; every court call is logged; backups every six hours with a weekly restore test.",
  ], PALE_GOLD, GOLD));
  return out;
}

// ---------- formal sections ----------
const C = [];
function add(...xs) { xs.flat().forEach((x) => C.push(x)); }

const TOC_PAGES = {"1. Introduction": 11, "2. System overview": 12, "3. Users, roles and access": 14, "4. Functional description": 16, "5. Court data integration (NAPIX)": 28, "6. Case Assistant and SourceTrace": 31, "7. System architecture": 38, "8. Data design": 40, "9. Security": 42, "10. Non-functional characteristics": 44, "11. Deployment and operations": 45, "12. Quality assurance": 47, "13. Status, variations from the plan and planned enhancements": 48, "Annexure A. Scheduled jobs": 52, "Annexure B. Functions": 55, "Annexure C. Court APIs": 58, "Annexure D. Glossary": 60, "Annexure E. Worked example: two orders from text to answer and summary": 62, "Annexure F. The court list": 70};
function documentControl() {
  add(H1("Document control"));
  add(table(["Version", "Date", "Description"], [["1.0", "27 October 2026", "First issue for submission: product overview, requirements and design of the system as built, security, operations and planned enhancements."], ["1.1", "27 October 2026", "Data collection console (first part) in service; the local-model Case Assistant approved as a variation from the plan; status figures and planned enhancements brought up to date."], ["1.2", "28 October 2026", "Session time-out, the next-hearing highlight, the Case Assistant’s local model (first part) and search and sort in lists (first round) in service; sign-in session rules corrected; status figures of 28 October 2026; Case Assistant polish and the next hearing shown directly from the latest court order added as planned enhancements."], ["1.3", "28 October 2026", "Case Assistant polish built: Enter sends a question, six quick facts answered from the court record held for the case without the AI, sources opened from their reference, fewer repeated answers; a variation from the plan added for the quick facts."], ["1.4", "28 October 2026", "Next hearing shown directly from the latest court order: one next hearing per case, court-given dates not editable, approximate dates for periods, a flag where the order and the court differ, and functions to report and correct a misread order."], ["1.5", "2 November 2026", "Brought up to date with the portal of 2 November 2026: the case inbox in four tabs (With Me, My Cases, Sent by Me, Department); the data collection console’s Problems and Fixes tab and requests carried out at once from Collect Now; the court calls section of system health; the Case Assistant polish and the next hearing from the latest court order in service; functions annexure refreshed (53 functions); status figures of 2 November 2026; the portal framework upgraded to its latest security release; Close Case and sign-in with an authenticator app added as planned enhancements."], ["1.6", "2 November 2026", "Cause-list days nobody asked for: a nightly check at 04:15 queues every past day of the collection period whose cause list was never asked for, the daily cycle catches up the missed recent days after an outage, and the data collection overview names such days; the setting `CAUSELIST_CATCHUP_DAYS`."], ["1.7", "2 November 2026", "Cause list screen: the original PDF of a list reachable without first choosing a bench (a bench chooser behind View Cause List, a note while all benches are shown, and View PDF and Download PDF on each list heading)."], ["1.8", "14 November 2026", "The Case Assistant split by purpose: the case page’s Assistant tab is about its own case; the Assistant page has the tabs My Work, My Cases and All Court Orders; My Work answers twelve fixed questions about the officer’s own work, including the cases the officer or the department claimed and the cases waiting to be claimed, with the count first and the rows written by ASLMS from the portal’s own lists, the local model only choosing the list; the variation in section 13.2 extended."], ["1.9", "16 November 2026", "Court orders read into their parts by rules (a variation from the plan, owner’s case research plan of 12 November 2026): the new section 6.5 and Annexure E, a worked example on one masked order; the order-reading job in Annexure A; What the Order Says on the case page and Order Reading Checks on the data collection console described; case research added as a planned enhancement."], ["1.10", "17 November 2026", "Order reading review advisories: the order reading at version 2 (a linked case’s block ends where it ends; pages before the first printed marker counted back), a daily check that finds changed texts, the case page’s Orders tab naming why an order has no reading, and Annexure E at version 2."], ["1.11", "18 November 2026", "State Insights, first part (backlog row 258): the readings of every case by fixed rules for the Insights page (which cases are State cases, the departments and posts named in cause titles and respondent names, the original writ of a contempt case), the subject groups and kinds of case, the names in cause titles mapped to departments, and the counts, case list and audited Excel and PDF export behind the page, all limited by the viewer’s visibility on the server; three new functions in Annexure B and two jobs in Annexure A; the page itself added as a planned enhancement."], ["1.12", "19 November 2026", "State Insights, second part (backlog row 259): the Insights page under Oversight described in section 4.12 (headline figures, the charts that narrow one another with View As Table, the accountability section, the case list and the export dialog, every choice kept in the page address); Insights Groups and Names in Cause Titles added to Administration in section 4.13."], ["1.13", "20 November 2026", "State Insights, third part (backlog row 260): a seventh recommendation signal in section 4.2, a department named in the cause title of the latest order or among the respondents (weight 0.60, kept inside the possible band, so alone it is only a possible match and never assigns a case); the reason shown in Case Claim."], ["1.14", "21 November 2026", "Cause-title signal review advisories (backlog row 273): a respondent already matched by a keyword or name pattern of a department adds no cause-title signal for the same department, so the same evidence is never counted twice; a name printed only in the cause title counts only when nothing among the respondents already points to that department; a lasting mark on each changed reading until the case is scored again, so no rescore is lost."], ["1.15", "9 December 2026", "Brought up to date with the system deployed on 9 December 2026. The meaning search over court orders and the sentence-by-sentence check of every local-model answer (section 6.5, Annexure E, a new variation in section 13.2); similar cases and AI summaries of cases and of judgments, built and switched off until their screens are ready, with the separate summary writer service (sections 6.5 and 7.3); one hourly allowance for each court family, so District Court calls never use the High Court allowance (section 5.2); the District Court client, the list of every court and forum and the District Court reference lists collected weekly (sections 4.18, 5.1 and 5.6); cases entered by hand for any court, built in the server with their screens to follow (section 4.18); general requests from officers to the Department Administrator and the Super Administrator, with a track the requester sees (section 4.17); the public home page with the sign-in card (section 4.16); the reference of the ASLMS interface (section 12.4); lists that keep their rows in place while new results load (section 4.3); the backup service check after every deployment (section 11.3); Annexure A (scheduled jobs) and Annexure B (functions, read again from the reference data: " + ref.functions.length + " functions, including Close Cases and Reopen Cases, which the earlier list left out) refreshed; status figures of 9 December 2026."], ["1.16", "13 December 2026", "Entering cases for every court, as built (backlog rows 293 to 298): section 4.18 rewritten as the walk-through of the screens: Enter a Case from the Case Inbox and from Search, the look-up and what ASLMS found, the comparison with the court record, Confirm and Claim and Save and Claim, the Manual Entry badge, the Entry Record and Edit Entry, Update After Hearing with the court order and its tick, the re-check in plain words, Court Record Found with This Is Our Case and Not Our Case, the Case Chain, Enter From a Sheet with Check, Check the Court Records and Apply, and the Dashboard items Enter What Happened and No Next Date; the new Annexure F on the court list (the High Court seats, the District Court establishments, the forums kept by the Super Administrator, the case types of each court, the Courts and Forums screen); District Court cases looked up, re-checked and kept current within the District Court allowance (sections 5.2, 5.4, 5.6 and Annexure C); the sheet of cases as a variation from the upload rules (sections 9.4 and 13.2); three jobs in Annexure A; Annexure B read again from the reference data (" + ref.functions.length + " functions, with Enter Cases From a Sheet)."], ["1.17", "21 December 2026", "Brought up to date with the system of 21 December 2026 (backlog row 324). AI summaries in service since 18 December 2026: the AI Summary tab of the case page and the summary of a judgment or final order under What the Order Says (section 4.5), written beside the court’s work with a person’s question first, each sentence returned with its own sources, sources added by ASLMS where they hold a fact, and the rules by which a summary is withheld, including the summary’s own first-sentence rule (section 6.5); Similar Cases on the case page and Find Cases Like This on the Case Assistant (sections 4.5, 4.11 and 6.5); precedent notes built and deployed, switched off until the owner’s check (sections 4.11, 6.5, 9.7 and 13.2, Annexures A and D); Enter From a Sheet in service since 15 December 2026 (section 4.18); a shared Insights link and the Compliance click (section 4.12); the AI Summaries and Precedent Notes sections of the data collection console and the service checks of system health (section 4.14); a forum with Open entered cases cannot be deactivated (Annexure F.3); Annexure E follows a case summary through the checks (E.14 to E.16)."], ["1.18", "27 December 2026", "What happened at each new hearing (backlog rows 221 and 345): the court’s Show Business record asked at 21:30 on days 1, 3, 7 and 14 after each new hearing and shown in the Hearings tab’s Business column and on the timeline (sections 4.5 and 5.6, Annexures A and C); a hearing the court has not recorded by day 14 marked Not Recorded by the Court, even when the case was merged or can no longer be asked about; the Case Assistant and the meaning search read a hearing’s text only from the court’s records, never from what an officer typed."]], [1400, 2200, CW - 3600]));
  add(new Paragraph({ heading: HeadingLevel.HEADING_3, pageBreakBefore: true, children: [new TextRun({ text: "Contents", font: FONT })] })); // its own page, so a longer version table never moves the sections
  [
    "1. Introduction", "2. System overview", "3. Users, roles and access", "4. Functional description", "5. Court data integration (NAPIX)",
    "6. Case Assistant and SourceTrace", "7. System architecture", "8. Data design", "9. Security", "10. Non-functional characteristics",
    "11. Deployment and operations", "12. Quality assurance", "13. Status, variations from the plan and planned enhancements",
    "Annexure A. Scheduled jobs", "Annexure B. Functions", "Annexure C. Court APIs", "Annexure D. Glossary",
    "Annexure E. Worked example: two orders from text to answer and summary", "Annexure F. The court list",
  ].forEach((t) => add(new Paragraph({ spacing: { after: 60 }, tabStops: [{ type: "right", position: CW, leader: "dot" }], children: [new TextRun({ text: t, font: FONT }), new TextRun({ text: "	" + (TOC_PAGES[t] ?? ""), font: FONT })] })));
}

function s1() {
  add(H1("1. Introduction"));
  add(H2("1.1 Purpose"));
  add(P("This document describes the Assam State Litigation Management System (ASLMS): what it does, who uses it, how it is built, how it protects data, and how it is operated. It is written for submission to the Government of Assam and for the officials, reviewers and technical teams who will approve, host and use the system."));
  add(H2("1.2 Scope"));
  add(P("The document covers the system as built on 21 December 2026: the web portal with its public home page, the application server, the background data collection from the Gauhati High Court and the District Court reference lists, cases entered by hand for every court with their look-up at the court, the database and document store, notifications, the Case Assistant with its local model, meaning search and checked answers, similar cases and AI summaries, and the monitoring and backup arrangements. Everything described is deployed. Precedent notes (sections 4.11 and 6.5) are built and deployed but switched off until the owner’s check of the local model, and are described as such. Enhancements that are approved but not yet built are listed in section 13."));
  add(H2("1.3 Audience"));
  add(table(["Reader", "Most relevant sections"], [
    ["Approving authorities and department heads", "The brochure pages, 2, 3, 4 and 13"],
    ["Department administrators and nodal officers", "3, 4, Annexure B and Annexure F"],
    ["Hosting and IT teams (State Data Centre)", "7, 9, 10, 11 and Annexure A"],
    ["Security and audit reviewers", "8, 9 and 12"],
  ], [4200, CW - 4200]));
  add(H2("1.4 References"));
  add(B("Legal Case Monitoring Portal: the agreed plan, the source of truth for the system’s scope."));
  add(B("eCourts NAPIX High Court API specifications issued by the e-Committee, Supreme Court of India, and the gateway documentation for the subscribed APIs."));
  add(B("ASLMS database standard and schema design, approved 29 September 2026."));
  add(B("ASLMS operations runbook (installation, upgrade, backup, restore, monitoring)."));
  add(B("ASLMS process workflows: how the system handles data, step by step."));
  add(H2("1.5 Conventions"));
  add(P("Times are Indian Standard Time. “The court” means the Gauhati High Court unless a District Court or another forum is named. Screen labels are written as the portal shows them, in Title Case and bold where a step names a button. Terms are explained in Annexure D."));
}

function s2() {
  add(H1("2. System overview"));
  add(H2("2.1 Background"));
  add(P("An earlier system collected case information by reading the court’s public website. It proved the value of a central record but depended on web pages that change without notice, and it served a limited number of departments. Access to the official eCourts APIs (NAPIX) has since been approved. ASLMS is a new system built on that official source, for every department of the State."));
  add(H2("2.2 Objectives"));
  add(N("Give every department a single, reliable place to find and track its cases before the Gauhati High Court.", "obj"));
  add(N("Obtain court data only from the official interface, keep every answer as received, and keep it current automatically.", "obj"));
  add(N("Route each case to the department it belongs to by recommendation, with the department deciding by claiming it.", "obj"));
  add(N("Make sure no hearing or court direction is missed, through alerts, calendars and next dates read from orders.", "obj"));
  add(N("Keep an accountable record of how each case is handled inside government: file movement, notes, documents and decisions.", "obj"));
  add(N("Give State oversight and auditors a complete, read-only view.", "obj"));
  add(H2("2.3 Principles the system never breaks"));
  add(table(["Principle", "What it means in practice"], [
    ["Recommend and claim", "The system only recommends a case to a department. A case belongs to a department only after a person in that department claims it, and once claimed it never returns to the unclaimed pool."],
    ["One gateway to the court", "Every call to the court goes through one integration component that handles encryption, the access token, retries and the hourly allowance, and logs every call. A failed call is recorded, never lost."],
    ["A master switch", "Court data collection is off unless an operator switches it on when the services start."],
    ["Every court answer kept", "Each answer is stored exactly as received, and every field also has a defined place in the database."],
    ["No made-up identifiers", "A CNR always comes from the court. A case known only by its number is provisional until the court confirms its CNR."],
    ["Visibility on the server", "The server decides what each person may see, for every request. Hiding something on screen is never the protection."],
    ["Notes are append-only", "A note is never edited or deleted. A correction is a new note linked to the original."],
    ["No deletion of legal records", "Cases, orders, documents and notes are kept. Documents can be archived, not deleted. Offices are deactivated, not deleted."],
    ["Everything significant audited", "Ownership decisions, file movements, notes, uploads, user and configuration changes, court searches and exports write an audit record."],
    ["No cloud AI. AI only through SourceTrace or, until it is available, a local model on Government servers", "No cloud AI service or cloud model, and no AI runtime inside ASLMS itself; the system refuses to start if one is found or a cloud model is configured. Only court orders and court filings may ever go to SourceTrace, never notes or internal documents. The local model reads one case\’s internal records only after the officer switches them on in that case\’s Assistant tab."],
  ], [2600, CW - 2600], { boldFirst: true }));
  add(H2("2.4 The system in context"));
  add(P("People use ASLMS through a web browser. ASLMS runs on government servers and connects to the following outside services:"));
  add(table(["Outside service", "Purpose", "Direction"], [
    ["NAPIX (eCourts, Gauhati High Court and the district courts of Assam)", "High Court: cause lists, case records, status, orders, searches and reference lists. District courts: reference lists, and the look-up, record, status and orders of cases entered by hand", "ASLMS calls out; encrypted"],
    ["Government e-mail relay", "Sign-in codes, alerts and the daily digest", "ASLMS sends"],
    ["SourceTrace (in-house AI service)", "Case Assistant answers from court orders and filings", "Prepared; connects when its API documentation is available"],
    ["Local model (Ollama)", "Case Assistant answers, the meaning-search vectors of court orders, AI summaries (in service since 18 December 2026) and precedent notes (built, switched off until the owner’s check), all by local AI models on the ASLMS host or a Government server, until SourceTrace is connected", "Built; switched on by settings, never a cloud model"],
  ], [3000, 4038, 2600]));
}

function s3() {
  add(H1("3. Users, roles and access"));
  add(H2("3.1 Offices, logins and memberships"));
  add(B("**Offices** form a tree that follows the government hierarchy: the State, then departments, then directorates and units. Offices are deactivated, never deleted."));
  add(B("**A login** belongs to one person and is identified by e-mail. The Super Administrator may create a login before its office is decided; such a login can sign in but sees nothing until it is placed in an office or named head of a department."));
  add(B("**A membership** places a login in one office with a designation (from a State-wide list) and a user type. One person can hold several memberships, for example in two departments, each with its own type."));
  add(B("Each department has one head and at most one department administrator. There is one Super Administrator for the State."));
  add(B("The head of a new department is chosen from existing logins. A change of head is proposed by the department administrator and approved by the Super Administrator through an administrative ticket."));
  add(B("When a person leaves an office, every case assigned to them and every file they hold is handed to a named officer first, in one recorded step."));
  add(H2("3.2 User types"));
  add(P("There are ten user types. Each type has a default set of functions; the Super Administrator can change the defaults of a type and grant or withdraw single functions for a person. The full list of the " + ref.functions.length + " functions is in Annexure B."));
  add(table(["User type", "Default role"], ref.roles.map((r) => [r.label, r.description]), [2800, CW - 2800], { boldFirst: true }));
  add(H2("3.3 Delegation"));
  add(P("A department administrator can create users and grant functions only inside their own department, only for officer, directorate, counsel and reviewer types, and only functions they hold themselves. Every grant is audited."));
  add(H2("3.4 Who can see which case"));
  add(P("For every request the server works out the person’s reason to see the case. Without one, the case does not exist for that person: the answer is “not found”, not “forbidden”."));
  add(table(["Person", "Sees"], [
    ["Super Administrator, State oversight, central operator, Auditor", "Every case in the State, read-only except for the Super Administrator’s administrative functions."],
    ["Department head or administrator", "Cases owned or watched by the department, recommended to it, being transferred to it, and the unclaimed pool to claim from."],
    ["Department officer or directorate officer", "Cases assigned to them or their unit, and cases whose file is with them or their office."],
    ["Standing counsel", "Cases carrying their department’s counsel code on a cause list or among the advocates."],
  ], [3600, CW - 3600], { boldFirst: true }));
  add(P("Notes and documents carry their own visibility, chosen each time by the person who adds them:"));
  add(table(["Visibility", "Who sees it"], [
    ["Everyone on the case", "Everyone who can see the case, except standing counsel, who see only their own"],
    ["Shared with counsel", "Everyone on the case, including standing counsel"],
    ["Private to my office", "The office, the author, and the department’s head and administrator. State-wide readers see these only with the separate “See Private Records Too” function."],
  ], [2800, CW - 2800], { boldFirst: true }));
  add(P("Court records (orders and cause lists) are open to everyone who can see the case."));
}

function s4() {
  add(H1("4. Functional description"));
  add(P("This section describes each module of the portal as built."));

  add(H2("4.1 Dashboard"));
  add(P("The first screen after sign-in shows what needs the person’s attention, according to their memberships and functions: a headline of their work, upcoming hearings, cases with pending action and items needing attention. A department view adds recommendations awaiting review and the department’s hearings and overdue actions. The State dashboard shows one row per department with unclaimed cases, hearings and overdue actions. Dashboards read only the ASLMS database."));

  add(H2("4.2 Recommendation and claim"));
  add(P("When a cause list or a court record arrives, the matching engine scores the case for every department from these signals:"));
  add(table(["Signal", "Example", "Default weight"], [
    ["Standing counsel code on the cause list or among the advocates", "“SC, EDU”", "0.95"],
    ["Name pattern in a party name", "“Director of Secondary Education”", "0.80"],
    ["The department’s watchlist", "A CNR the department follows", "0.75"],
    ["A linked case the department owns", "The original case behind an appeal", "0.70"],
    ["Partial counsel code match", "A printed code that contains or is contained in a mapped code", "0.60"],
    ["Keyword in a party name", "“school”", "0.40"],
    ["Department named in the cause title of the latest order or among the respondents, read by the Insights rules", "“…Govt. of Assam, Finance Department”", "0.60"],
  ], [4600, 3238, 1800]));
  add(P("Signals combine, so several weak signals together make a stronger match. The score decides the result:"));
  add(table(["Score", "Result"], [
    ["0.85 and above", "**Strong recommendation**, with an alert to the department’s claimers"],
    ["0.50 to 0.85", "**Possible match**, listed for the department to review"],
    ["Below 0.50", "No recommendation; the case stays in the unclaimed pool"],
  ], [2600, CW - 2600]));
  add(P("The Super Administrator can change the weights and the two bands, with a reason and a full history. Department administrators keep their department’s counsel codes, keywords, name patterns and watchlist; a panel lists counsel codes seen on cause lists that no department has mapped yet. Recommendations are recalculated after every mapping change. The partial counsel code and the cause-title signal are kept inside the possible band, so either alone is only a possible match; a cause title often names several departments, so the department still decides by claiming. A respondent already matched by a keyword or name pattern of a department adds no cause-title signal for that department, so the same evidence is never counted twice. The mapping lists (counsel codes, keywords, name patterns and the watchlist) can be searched and sorted, and the list of counsel codes recommended from cause lists reads every unmapped code in pages of 100, with its own search and sort."));
  add(H3("Acting on a recommendation"));
  add(B("**Review.** The case opens in a large window with its details, parties, hearings, orders, linked cases and the reasons behind the score. Everything is read from the ASLMS database; opening it makes no call to the court."));
  add(B("**Claim.** The department becomes the primary owner. The person may assign the case at the same time to a responsible unit and a dealing officer, and add a note. A claim closes other departments’ open recommendations for that case with a notice, and queues a fresh court record."));
  add(B("**Dismiss.** The engine never recommends the case to that department again."));
  add(B("**Suggest another department**, with a reason; that department is alerted."));
  add(P("A case another department has already claimed can be followed as a **watcher**. Ownership can move only by a **transfer** that the receiving department accepts. Inside the department, a case can be **assigned** to a unit and officer, or **taken over** by a colleague."));

  add(H2("4.3 Case inbox"));
  add(P("The case inbox is one menu entry with four tabs, each answering one question:"));
  add(B("**With Me:** every case whose file is with the person now, whatever the court’s status, the most urgent due date first, with the action asked and who sent it. A Show control switches between the person’s own files and those with their offices; the count appears on the tab and in the side menu."));
  add(B("**My Cases:** every case the person is connected to (assigned to them or their unit, claimed by them or through an accepted transfer, or with them), active cases first and disposed cases after, with the badges Assigned to Me, Claimed by Me and With Me."));
  add(B("**Sent by Me:** the files the person sent that are still out, overdue first, with the earlier history on request."));
  add(B("**Department:** for heads, administrators, trackers and State-wide readers, the department’s cases, active first, with the quick filters Overdue and With Another Office."));
  add(P("The Case Inbox’s main button is **Enter a Case** for people holding Enter Cases, with **Enter From a Sheet** beside it for those who also hold Enter Cases From a Sheet (section 4.18). A disposed case carries a Disposed badge rather than a separate tab. Recommendations, the unclaimed pool and transfers are reached from **Case Claim**. Each list has server-side filters (status, year, case type, bench, dates, stage and more), and **Search Words** narrow a list by the words typed; filtering and searching run on the server and never widen what the person may see. While new results load, the rows already shown stay in place, dimmed, with a moving bar and a spoken “Updating…” notice; a blank loading frame appears only when a screen first opens."));

  add(H2("4.4 Search"));
  add(P("Search has two parts. **Search ASLMS** reads only the ASLMS database: a CNR, an ASLMS reference or a case number is matched exactly, words are matched against parties and advocates, and a separate tab searches the text of orders and documents. **Search the High Court** is used deliberately, by people holding that function, by CNR, case number, filing number, party name or advocate name."));
  add(B("A case already held with its full record is answered from the database, with no court call and nothing counted against the person’s allowance."));
  add(B("A case held without its full record is updated in place, never duplicated."));
  add(B("Results with a valid CNR are stored and scored, so the next person finds them locally; results without a CNR are shown but never stored."));
  add(B("Each person may make 30 court searches an hour; every court search is audited."));
  add(B("When a search of the High Court by CNR, case number or filing number finds nothing, **Not Found? Enter This Case** for people holding Enter Cases, opens Enter a Case with the court and the values filled in (section 4.18); its look-up reuses that search, so no second court call is made."));

  add(H2("4.5 Case page"));
  add(P("The case page shows a summary header (case number, CNR, status, court and bench, next hearing, owner and who has the file) with an action rail, and tabs for Overview, AI Summary, Hearings, Orders, Documents, Notes, Timeline, Assistant and More (Parties, Linked cases, Similar Cases, Custody and stage, Alerts, Details). Orders open inline with print and download. All of it is read from the ASLMS database; opening a case page never calls the court."));
  add(P("**Hearings** lists the case’s hearings from the court, newest first, with the business date, purpose, bench, next date, the **Business** column and the order. The Business column holds what happened at the hearing as the court recorded it in its Show Business record, asked by ASLMS after each new hearing (section 5.6). While the court has not recorded it yet, the column says **Not Recorded by the Court Yet** with the day ASLMS asks again; once 14 days have passed with nothing recorded it says **Not Recorded by the Court**. A hearing an officer recorded with Update After Hearing (section 4.18) keeps the officer’s own text on the officer’s row. When the court’s text arrives the Timeline shows **What happened at a hearing** with it."));
  add(P("**AI Summary**, the second tab, for people holding the Case Assistant: the case’s summary written by the local model from its court orders and case details only (section 6.5). It opens under the strip “AI Summary: Check Against the Orders” with a line saying how it was written, then a facts line (when it was written, how many of the case’s orders were read, the model) and, where some were not read, the orders left out with the reason. Its parts are What the Case Is About, What the Court Has Ordered, Where It Stands and Directions to the State. Each sentence ends with buttons naming its sources (an order’s date and page, or Case Details); a button opens the passage the sentence cites and the order at its page. Sentences removed by the checks are counted in a note under the summary, and **Versions** lists every earlier version with why it was written. Every state is said in words: Writing (the summary appears when it is ready; the officer may leave the page), Out of Date and Refreshing (a new order has arrived; the earlier version is shown until the new one is written), Withheld (with a link to the Orders tab) and Switched Off (the last summary, no longer brought up to date). Opening the tab asks for the summary once, which counts in the person’s 20 summary requests an hour."));
  add(P("**Similar Cases** (under More, after Linked cases) lists the ten cases whose orders and case details read most like this one’s, closest first, with their status, the outcome read by rule and the matching passage of their orders; a case the reader may not open is marked **Court Record Only** and shows only court-public facts. **Ask About Similar Cases** opens the Case Assistant limited to those cases. On the Orders tab, a judgment or final order also carries its own AI summary under **What the Order Says** (What the Court Decided, Main Reasons and Directions to the State), with the same label, citations and versions."));
  add(P("Every case has an ASLMS reference on the court’s code, for example ASLMS/GHC/CASE/2026/000280, alongside the court’s CNR. A case entered by hand carries the **Manual Entry** badge in its header and on the rail until it is linked to the court’s record (section 4.18)."));

  add(H2("4.6 File movement (custody) and stages"));
  add(B("Whoever holds the file can **send** it to any officer, in any department, with a remark, a pending action (examine, reply, file, comply, parawise comments and others) and an optional due date."));
  add(B("The receiver is alerted. The holder gets “due soon” before the due date and “overdue” after it, which the department’s trackers also see."));
  add(B("The department head and administrator can **recall** the file. Moving the file never changes ownership, and every move is kept in the file’s history."));
  add(B("The case’s **stage** is set by a person from 24 stages (notice issued, reply filed, appeal, contempt and others). The system never sets a stage by itself."));

  add(H2("4.7 Notes"));
  add(B("The holder of the file writes drafts that become permanent when the file moves on; anyone else’s note is permanent at once."));
  add(B("Visibility is chosen every time. Up to five attachments, each virus-scanned."));
  add(B("A note is never edited or deleted. A correction is a new note linked to the one it supersedes. Each note records the author’s name, designation and office at the time."));

  add(H2("4.8 Orders and documents"));
  add(B("Court orders of every held case are downloaded automatically, stored with their date, and their text extracted for search."));
  add(B("Users can upload court filings (writ petitions, affidavits, replies, applications and others) and internal documents (parawise comments, instructions to counsel and others): PDF, Word or image, up to 20 MB."));
  add(B("The type is checked from the file’s content, not its name, and every file is virus-scanned before it is stored; an infected file is refused and the attempt audited."));
  add(B("Each document has its own visibility. Documents can be archived, never deleted. Downloads of uploaded files are audited."));

  add(H2("4.9 Hearings, next dates, alerts and calendar"));
  add(P("Hearing dates come from the court’s own next date, from cause-list listings, and from dates read in order text. Each case has one next hearing, worked out by the server: the court’s own record first, otherwise the date read from the latest order, shown directly with no confirmation. A written date is shown exact; a period such as “list after four weeks”, a qualified date or a returnable date is shown as an approximate date counted from the order, with its words, until the court’s own date replaces it. When the court’s date and an exact date read from the latest order differ, the court’s date is shown and the difference is flagged. Nobody can edit a date the court has given; only where the court gave none does an officer enter a date by hand. An officer can report a date read wrongly from an order, and the Super Administrator (by default) corrects it; both steps are audited."));
  add(table(["Event", "Alert"], [
    ["Hearing within 7 days", "High; critical within 48 hours"],
    ["Listed for tomorrow (from the evening cause list)", "To the people working on the case"],
    ["New order; next date, status or bench changed; disposed", "To the owners and the people working on the case"],
    ["File received or recalled", "To the person concerned"],
    ["Action due soon or overdue", "High, then critical; also to the department’s trackers"],
    ["New note on a case", "To the people working on the case"],
    ["Strong recommendation or suggestion from another department", "To the department’s claimers"],
    ["Assigned, taken over, transfer requested or decided", "To the people concerned"],
    ["A next date to enter (the court gave none)", "To the officers working on the case"],
    ["A next date reported as wrong", "To the holders of Correct Misread Next Date"],
  ], [5000, CW - 5000]));
  add(P("Alerts appear in the portal’s bell. Critical alerts are e-mailed at once; the rest come in a daily digest at 08:00 that also lists the next seven days’ hearings. Each person sets their own preferences. E-mails carry case numbers, dates and the kind of alert, never note text or document names. **My calendar** shows a person’s hearings and due dates, including dates read from orders; **department hearings** shows the whole department."));
  add(P("The next hearing is shown with one badge on the case page, the case lists and the dashboards: Today and Tomorrow in strong red, two to seven days in amber with the number of days, later dates as the date, and Date Passed, No Date Yet or Disposed in words. A date counted from an order is labelled Around. The meaning is always given in words, never by colour alone."));

  add(H2("4.10 Cause list"));
  add(P("Any date and bench can be viewed in court order with the printed entries, each entry’s recommendation or owner, a Claim button, counts and filters, and the original list document. The court publishes a separate list, with its own PDF, for each bench: with all benches shown, a note says so, **View Cause List** asks which bench to open (judges, lists and entries of each, with its printed entries or its original PDF), and each list heading in the entries offers **View PDF** and **Download PDF**. A list the court re-issues with different entries is kept as a new version, and every screen shows the current version."));

  add(H2("4.11 Case Assistant"));
  add(P("A person holding the Case Assistant function asks a question in words, within one of three scopes (this case, my cases, all court orders), and gets answers with every source cited by document, date, page and excerpt. An answer can be copied into a case note. Section 6 describes the privacy rules and the SourceTrace connection."));
  add(P("On All Court Orders and My Cases the orders are found by meaning as well as by words (section 6.5), and a filters panel narrows the search to judgments, final orders or orders, to substantive orders only, to an outcome, to outcomes against the State (read by rule), to orders citing a judgment or an act, or to a range of dates; the filters a question was asked with are shown with it. Each cited order opens in a passage view with the exact passage highlighted and a link that opens the PDF at its page. A citation whose order text has changed since the answer carries a “Text Has Changed” note, and sentences removed by the checks are named under the answer."));
  add(P("On All Court Orders, **Find Cases Like This** takes a description of an issue in words (10 to 2,000 characters) and lists the ten cases most like it, with their matching passages (section 6.5). **Ask About These Cases** then limits the tab to those cases, shown as a chosen-cases chip (at most 10), so a question is answered from their orders only. Each search counts as one of the person’s questions in the hour; ASLMS records that a search was made, never its words."));
  add(P("**Write a Precedent Note**, on All Court Orders, is built and deployed and switched off until the owner’s check of the local model: the button shows only when notes are on. It asks for the issue (3 to 300 characters) and the number of cases at most, and uses the tab’s Search Filters, always with substantive orders only. The note is written in the background (section 6.5), and the officer may leave the page. The **Precedent Notes** card under the conversations lists the officer’s own notes with their state. The note page shows the progress while the note is written (Reading 4 of 12 Orders), then the entries grouped by year and then by outcome, each with the Holding, Reasoning in Brief, Directions to the State and the facts read by rule; each source button opens the passage the sentence cites, and **Open the Order** opens the order at its page, or the court-record view for a case the officer cannot open. **Read and Left Out** lists the orders read and why each was left out. **Copy to Note** copies the note into a case note of a case the officer chooses, and **Write Again** writes a new version, keeping the earlier ones under **Versions**. The page says in words when a note was **Stopped Early** (its time ran out, ASLMS was restarted or the model stopped answering), when an entry was **Withheld by the Checks** (no statement supported by the order was written, so only the facts read by rule are shown) and when an order’s text **Has Changed** since the note was written. A note is the officer’s own: another officer, or the Super Administrator, is told it is not one of theirs."));

  add(H2("4.12 Reports"));
  add(table(["Report", "Content"], [
    ["Pending cases", "By department, court, case type and age"],
    ["Hearings and disposals", "Over a chosen period"],
    ["Pending actions", "Pending and overdue actions by office"],
    ["Data health", "The daily data cycle, failed court calls and Case Assistant intake"],
  ], [2800, CW - 2800], { boldFirst: true }));
  add(P("Reports run for a department or, with the State function, across all departments, with scope, period and holding department chosen on screen. They can be exported to Excel and PDF; every export is audited."));
  add(P("**Insights** (under Oversight, before Reports) shows the whole State, with View State Insights and a State-wide membership, or one department, with View Department Insights. On top are the view, the Pending, Disposed or All switch, State Cases Only and Include Interlocutory Applications, the dates (Date Of with From and To and quick choices) and the chosen filters as chips with Clear All. Below come five headline figures (the first, Cases, is labelled State Cases Only or All Cases by the switch), the charts (kind of case by age, next hearing, age, year filed, by department in three bands never added together or by unit, posts named, subject, counsel codes, registrations against disposals and how cases end), the accountability section (action status, compliance with court directions, who is holding cases and the department scorecard) and the case list, 20 a page. A click on a bar or a figure narrows every other count and the list; a second click removes it. Every chart can be shown as a table whose rows carry the same filters. Every choice is kept in the page address, so a link can be shared; another person opening it sees only the counts of their own view. A shared link to a view the reader may not see opens the reader’s own view with a short note and Clear Filters, never an error page, and a click in Compliance keeps the department and the Claimed band already chosen and adds its own filter. On a phone the charts are shown one below another. The list can be exported to Excel or PDF with the fields chosen in a dialog (the PDF holds at most 2,000 cases); every export is audited."));

  add(H2("4.13 Administration"));
  add(B("**Offices:** departments, directorates and units in the government hierarchy, with their head; the State-wide list of designations."));
  add(B("**Users:** creation, memberships, designations, user types, single-function grants, sign-in on or off, password reset, and the head-change tickets."));
  add(B("**User types:** the matrix of functions for each type, changed only by the Super Administrator."));
  add(B("**Department mapping:** counsel codes with the unmapped-codes panel, keywords and name patterns, the watchlist, the names in cause titles with the unmapped-names panel, and the scoring weights and bands with their history."));
  add(B("**Insights Groups:** the court’s subject categories and case types placed in the subject groups and kinds of case the Insights page counts by, changed only by the Super Administrator, each change audited."));
  add(B("**General Requests:** the queue of officers' requests for the Department Administrator and the Super Administrator (section 4.17)."));
  add(B("**Courts and Forums:** the list of every court and forum, with each court’s case types; forums and their case types are added by the Super Administrator (Annexure F)."));

  add(H2("4.14 Data collection and system health"));
  add(P("The data collection console shows what the system holds and what is left to fetch, in tabs:"));
  add(B("**Overview:** honest counts of cause-list days, case records and orders across all collection work, two finish estimates (case records, and every order as well) worked out from the measured pace, a month-by-month table and a live refresh while collection runs."));
  add(B("**Collect Now:** requests carried out at once, ahead of all other work, which keep going if the person leaves the page: **One Case** (up to 20 ticked cases, each with its details and every missing order before the result is shown, with live progress); **Several Cases** (up to 200 lines of ASLMS numbers, CNRs or case numbers, checked line by line before fetching); **All Cases Listed on a Day** (only cases never fetched, or every case listed, leaving out cases refreshed in the last six hours); one day’s cause lists; and the court’s reference lists. A request of several cases uses the whole hourly allowance: the screen says beforehand how many court calls it needs, when it should finish and how other people’s court searches are affected; only one such request runs at a time and **Stop Using Everything** returns the rest to the normal turn. The Requests list shows each request of the last seven days with its progress and items. Every request and stop is audited."));
  add(B("**Automatic Collection:** load control (start, pause, resume and the collection order) through confirmation dialogs, the daily schedule in plain words, and the search by department names."));
  add(B("**Problems and Fixes:** what needs a person: the court connection with its check; **Failed Fetches** by kind with Retry and Retry All; **Possible Duplicates** to confirm as the same case; and **Data Gaps** (cases held without details, orders the court could not supply, and documents without searchable text), each with its fix."));
  add(B("**Research Index** (for readers of data health): how much of the meaning search is built, the cases ready for Similar Cases, the model’s state, chunks waiting or failed and the space both tables take, with its own Refresh button."));
  add(B("**AI Summaries**: the switch (On or Off), when the summary writer was last seen, the claimed cases with a current, an out-of-date or no summary, the requests waiting, the summaries written and withheld in the last 24 hours with the median time, the summaries that could not be written, the writer’s last run and the space taken."));
  add(B("**Precedent Notes**: the switch, the notes waiting and being written, and for the last seven days the notes by state, the notes stopped early by reason, the median time and orders read, and the entries by state. Like every section here it shows counts only and starts or stops nothing."));
  add(P("Reading these screens never calls the court; only the explicit requests and checks do, and they are audited. An Update From the Court button on the case page follows (section 13.3)."));
  add(P("The system health screen shows the state of each of the 17 court APIs from the call log, ten ASLMS services (and three more when they are switched on: the Case Assistant Model, the Research Index Model and the Summary Writer, thirteen in all on the development system), a live test of one court API that is limited, guarded and audited, and a Court Calls section with the call log, the recent resets of the hourly allowance and e-mail delivery figures. Figures about the hourly allowance are labelled for the High Court, and a separate District Court Allowance card shows the District Court window. The three model checks show whether the chat model and the embedding model are loaded and whether the summary writer is alive."));

  add(H2("4.15 Audit log"));
  add(P("The Super Administrator and the Auditor can search every audited action by person, case, office, action and date, newest first, and open each entry to see the values before and after. Links lead to the audit trail from each case, person and office page. Reading the audit log is not itself audited, and audit records cannot be changed."));

  add(H2("4.16 The home page and sign-in"));
  add(P("The portal’s address opens one public home page, which is also the sign-in page. Its first screen is a navy band with the gold emblem and the sign-in card, the only place to sign in; the one-time code is entered in the same card, without leaving the page. Below it, two sample pictures (the Case Inbox and a cited Case Assistant answer, drawn with the portal’s own parts and plainly labelled Sample Data, with masked case numbers and no real names) and a short strip on what ASLMS does. The page shows no figures and no contact details; it says that a login is given by the department’s administrator. After the code, the Dashboard fades in once. Every movement is instant for a person who has asked their computer to reduce motion."));

  add(H2("4.17 General requests"));
  add(P("Any signed-in officer can raise a general request from **My Requests**: a new user to be added, a change to their own access, a correction of case data, a problem with the portal, or anything else, with a description, an optional linked case and attachments checked like any upload. Each request has a reference such as ASLMS/HOME/GRQ/2026/000012."));
  add(B("**Where it goes.** A request goes to the Department Administrator of the office it is raised from. A Department Administrator’s request, a State-level officer’s, a login with no office yet, or a request from a department without an active handler goes straight to the Super Administrator."));
  add(B("**What happens to it.** The Department Administrator adds remarks, resolves it (done, or not possible, with what was done or why not) or forwards it to the Super Administrator with a required remark. The Super Administrator resolves it or sends it back with a required remark, and may take it to the State level only when the department has nobody to act on it. Nothing moves without a person’s step."));
  add(B("**The track.** Every step and remark is kept, never changed, and shown to the requester with names, designations, times and files. After a resolution the requester may close the request or reopen it within 14 days; after that it closes itself. The requester may withdraw an open request."));
  add(B("**Alerts.** Each step alerts the people concerned in the portal and by e-mail, following their preferences. A request open for 30 days alerts the department’s Head of Department once, who can read it but not act; the request does not move."));
  add(P("Handlers work from **Administration, General Requests**, with tabs for what waits with them, what they forwarded and what is resolved, counts and waiting times; the side menu and the dashboard show the count. A New User request can open the New User form filled from the request. Two functions govern the work: Handle General Requests (Department Administrators by default) and General Requests at the State Level (the Super Administrator). Every step writes an audit record."));

  add(H2("4.18 Entering cases for every court"));
  add(P("On 5 December 2026 the owner asked for cases to be entered by hand for every court: the Gauhati High Court and its benches, the district courts of Assam, the Supreme Court of India, other High Courts, tribunals and other forums (a variation from the plan, section 13.2). The courts and their case types are described in Annexure F. An officer enters a case in three steps; ASLMS looks the case up in its own records first and then, for the High Court seats and the Assam district courts, at the court. Saving is the officer’s own claim for the department."));
  add(...callout("What ASLMS never does with an entered case", [
    "It never assigns a case to a department by itself: the claim is always a person’s act for their own department, and a case claimed this way never returns to the unclaimed pool.",
    "It never makes a second record of a case another department holds, never stores a typed CNR as the court’s CNR, and never invents a court or establishment code.",
    "It never links a case to a court record without the holder’s This Is Our Case, and never lets anyone change by hand a value that came from the court.",
    "Nothing is deleted: every correction is a new version with a reason, and every step writes an audit record.",
  ]));

  add(H3("Who may enter a case"));
  add(B("**Enter Cases** (Department Administrators and Department Officers by default) enters one case at a time. **Enter Cases From a Sheet** (Department Administrators by default), together with Enter Cases in the same department, enters a department’s case register from an Excel sheet. Both can be changed for a user type or a person like every function (Annexure B)."));
  add(B("**Where to start.** The Case Inbox’s **Enter a Case** button, with **Enter From a Sheet** beside it for sheet holders. On Search, when a High Court search by CNR, case number or filing number finds nothing, **Not Found? Enter This Case** opens the form with the court and the values filled in. On a case page, a suggested earlier stage of the Case Chain offers **Enter This Case** the same way."));

  add(H3("Step 1: Which Case"));
  add(B("**For.** An officer who enters cases for more than one department first chooses the department; the look-up is made for that department."));
  add(B("**Court.** The court is chosen from one list with a search box (name, place, district or code), grouped as High Court Seats, District Courts by district, Supreme Court, and Tribunals and Other Forums."));
  add(B("**A High Court seat or an Assam district court.** Under **Identify the Case By**, either **Case Type, Number and Year**, with **This Is a Filing Number** when the number is a filing number, or the **CNR**: 16 characters beginning with the court’s establishment code. A CNR of another court is pointed out, with **Use That Court**. If a district court’s case types are not loaded yet, the CNR can still be used."));
  add(B("**Any other court or forum.** The case type from that forum’s own list, the number and the year, and optionally the **Number As Printed**. A type that is not on the list is asked for with **Missing Case Type? Ask for It**, which opens a general request (section 4.17) of the kind Add a Case Type, already filled in, without leaving the form."));
  add(B("The button reads **Check the Court Record** for a court ASLMS can check and **Continue** for the others."));

  add(H3("Step 2: What ASLMS Found"));
  add(P("ASLMS first looks in its own records, with no court call: the same CNR, or the same court, case type, number and year, or the same filing number, whether held as a court case or as a case entered by hand. Only when nothing is held does it search the court, by the court’s family (High Court or District Court). That search is a court search in every respect: it counts in the person’s 30 court searches an hour and in the court family’s hourly allowance, it is audited, and what the court returns is stored as an unclaimed court case and scored like any search result. Each answer says whether it came from ASLMS’s records with no court call or whether ASLMS asked the court."));
  add(table(["What the officer sees", "What it means and what comes next"], [
    ["**Court Record Found**", "The court’s record and **What You Typed** side by side, field by field, with **Differs** where they disagree. A badge **Strong Match for Your Department** or **Possible Match for Your Department** shows when the engine scored the record for that department; nothing shows below 0.50. When the court returns more than one record, the officer chooses one by its CNR. **Confirm and Claim** goes to step 3; **Not This Case: Edit What I Typed** goes back. If the officer leaves, the record stays an unclaimed court case like any search result."],
    ["**Held by Another Department**", "The holding department, its ASLMS number and the office with the file. No second record is made. **Ask the Holding Department** sends a remark of 10 to 500 characters to the people who assign cases in that department and to the officer with the file, asking them to suggest the case to the officer’s department for joint holding or to transfer it. It moves nothing."],
    ["**Already with Your Department**", "The department already holds the case; **Open Case** opens it."],
    ["**No Court Record Found**", "Save as a Manual Entry; ASLMS keeps checking the court (see The re-check below)."],
    ["**The Court System Could Not Be Checked**", "The reason in words: court searches switched off, the hourly allowance nearly spent, the court gateway busy or too slow or not answering properly, or the person’s court searches for the hour used. Save as a Manual Entry; ASLMS checks again an hour later."],
    ["**Not a Court ASLMS Can Check**", "The Supreme Court, a tribunal or another forum. Save as a Manual Entry."],
  ], [3000, CW - 3000], { boldFirst: true }));

  add(H3("Step 3: Details, then Save and Claim"));
  add(B("Four optional sections that open and close: **Parties and Our Side** (petitioners, respondents, and Our Side: Petitioner, Respondent or Proforma Party), **Dates** (filing date, Pending or Disposed, the next hearing date and its purpose, or the decision date and the nature of disposal), **Subject and Grouping** (the subject in up to 500 characters and the Insights Group, so the case is counted on the Insights page) and **Advocates** (our advocates and the other side’s, with a counsel code and Bar Registration Number where known). After Confirm and Claim only Our Side and Subject and Grouping are asked: the court’s record fills the rest."));
  add(B("The step names the department (“For: …”) and, for a person who may assign, offers **Assign Now (Optional)** with a Responsible Unit and a Dealing Officer, as the claim dialogs do."));
  add(B("**Save and Claim** saves the case and claims it for the department in the officer’s name, written and audited exactly like a claim in Case Claim. The file starts with the officer who entered it. The server checks the look-up again (it is valid for 30 minutes) and the duplicates again, so a case another department claimed meanwhile is never claimed twice."));
  add(B("The case’s ASLMS number is made on its court’s code: ASLMS/GHC/CASE/… for the High Court, the establishment’s own code for a district court (for example ASLMS/ASKM01/CASE/…), SCI for the Supreme Court and the forum’s code for a forum (Annexure F)."));

  add(H3("The case page of a case entered by hand"));
  add(B("**Manual Entry** badge in the header, and a rail card **Entered by Hand** with “Entered by <office> on <date>” and when ASLMS checks the court record again, or that it cannot check this court. A line on the page says the number and details are as entered, not from the court; Fetch From Court is not offered."));
  add(B("The typed details fill the case page, the Case Inbox, alerts, reports, the hearing calendar and the Insights page as court data does, so the whole workflow (file movement, notes, documents, alerts, stages, Close Case) works unchanged."));
  add(B("**Entry Record**, on the Details tab: the values as entered now and a table of every version, with What Happened (Entered, Corrected, Hearing Update, Linked to the Court Record), What Changed, Why, By and When. It stays on the case after the link to the court record."));
  add(B("**Edit Entry** corrects typed values with a reason of 5 to 500 characters; only the changed fields are sent, and each correction is a new version with an audit record. On a case still entered by hand the court, type, number and year can be corrected too: the duplicate check runs again, the ASLMS number does not change, and the re-check starts afresh. Once the case is linked to the court’s record, only Our Side, the subject and the Insights group can be changed; nothing fetched from the court is ever changed by hand."));

  add(H3("Update After Hearing and the court’s orders"));
  add(B("**Update After Hearing**, on the rail of a case entered by hand, is for a person holding Enter Next Dates who has the file or is an officer of the owning department. It asks for the hearing date (by default the next date that has passed), **What Happened** (3 to 2,000 characters) and the outcome: Adjourned, Heard, Reserved, Disposed or Other. For Disposed it asks the decision date and the nature of disposal; otherwise the next hearing date and its purpose, or **No Date Given** ticked with the reason."));
  add(B("**The Order of This Hearing (Optional)** in the same dialog takes the order file (PDF, Word or image) and the kind of order (Interim, Final or Judgment), dated the hearing date. Once a file is chosen, the officer must tick **This is the court’s order as issued**; nothing is saved, neither the update nor the order, until it is ticked, and choosing another file clears the tick."));
  add(B("**Upload a Court Order** on the Orders tab does the same at any time, with the order date. Court orders can be uploaded only to a case entered by hand: a court case’s orders come from the court."));
  add(B("An uploaded order is checked and virus-scanned like every upload, can be read by everyone who may see the case, and is listed as “Uploaded by <office>”. It is read like any court order: its text, its parts, its next date, the meaning search and the Case Assistant. A wrong upload is archived with a reason and uploaded again."));
  add(B("The next date entered drives the alerts, the calendar and the next-hearing badge like a court date."));

  add(H3("The re-check: ASLMS keeps looking for the court’s record"));
  add(B("A case entered by hand for a High Court seat or an Assam district court is checked at the court again every day for its first 30 days, then once a week; when the court could not be checked at saving, the first re-check comes an hour later. The Supreme Court, tribunals and other forums are never checked."));
  add(B("Each re-check looks in ASLMS’s own records first and only then makes one court search, made by the worker within a daily number for each court family and the family’s hourly allowance. The re-check pauses while the case is closed or while a court record found for it waits for the holder’s decision, and stops for good once the case is linked."));
  add(B("The court data ASLMS collects anyway (cause lists, searches, discovery) is watched in the same way: a court record with the same court and number raises the same notice."));

  add(H3("Court Record Found: This Is Our Case or Not Our Case"));
  add(B("When a court record that may be the case turns up, a **Court Record Found** alert goes to the officer with the file and the department’s officers holding Enter Cases, and the case page shows the notice with the court’s number, the CNR, the parties and how it was found (Found by the Court Check, or Found in the Court Data ASLMS Collects)."));
  add(B("While the decision waits, that court record is held back: the engine does not recommend it, it is not in the unclaimed pool, and no other department can claim it."));
  add(B("**This Is Our Case** links the two: the case keeps its ASLMS number, notes, file movement and documents; the court’s details replace the typed ones, which stay in the Entry Record; the full court record is fetched; the re-check stops and the Manual Entry badge goes. If another department already holds that court record, or it has records of its own, nothing moves: the pair is listed under Possible Duplicates on the data collection console and the holder uses the existing transfer and suggestion actions."));
  add(B("**Not Our Case**, with a remark of 3 to 500 characters, rejects it; that court record is never proposed for this case again."));

  add(H3("The Case Chain"));
  add(B("The Linked Cases tab of every case begins with the **Case Chain**: the earlier stages (lower courts), This Case and the later stages (higher courts) of the same dispute, from district court to High Court to Supreme Court, each with its relation (Appeal, Revision, Review, Writ Against, Transfer, Execution or Other) and who linked it and when. A linked case the reader may not open is shown by its court and number only."));
  add(B("**Link Another Stage** finds the other case among those the officer can open, by case number, CNR, ASLMS number or party name, and asks where it stands (an earlier or a later stage), the relation and an optional note. It needs Enter Cases, sight of both cases, and that the officer’s department holds one of them. **End Link** ends a link with a reason; the link stays on record as ended."));
  add(B("**Suggested From the Court’s Lower-court Details** lists the lower-court cases the court’s record names: **Link** when ASLMS holds the case, or **Enter This Case** with the court and number filled in when it does not."));

  add(H3("Enter From a Sheet"));
  add(P("A Department Administrator enters the department’s case register from an Excel sheet at Case Inbox, **Enter From a Sheet** (in service since 15 December 2026), in three steps, each audited."));
  add(N("**Download Template** gives a workbook with the Cases sheet (one row per case, with the columns of the form: Court, Case Type, Number, Year, Filing Number?, Number as Printed, CNR, the parties, Our Side, the dates, Subject, Insights Group and the advocates), How to Fill, and the list of courts with their codes.", "steps"));
  add(N("**Check a Sheet** takes an .xlsx workbook of up to 5 MB and 500 rows. The sheet is scanned for viruses, read once and never stored; ASLMS keeps only its fingerprint, its name and the rows read. The check makes no court call: it finds missing or wrong values, repeated rows, and cases already held. Each row gets a state, such as Needs Correcting, Ready to Look Up, Held by Another Department, Already Yours or Repeated in the Sheet.", "steps"));
  add(N("**Check the Court Records** queues one look-up per row, a limited number each hour for each court family, so other work is not held up; the officer may leave the page, and the page reads the sheet again every 15 seconds while answers arrive (Court Record Found, Not Found in Court Records, Court Not Reachable, Not Checked Automatically). These look-ups are not the officer’s own searches and do not use the officer’s hourly limit.", "steps"));
  add(N("**Review and Apply.** The review table shows each row with What You Typed, the Result and the court’s record (with Differs where they disagree). The officer ticks the rows whose court record is the case typed, or uses **Tick All Exact Matches**; a row the court matched with several records is entered on its own with Enter a Case. **Apply Sheet** shows what will happen before **Apply and Claim**: ticked rows are claimed with the court’s record, rows not found or not checked are saved as manual entries, rows not ticked are skipped, and rows held elsewhere, already yours, repeated or needing correction are left as they are. Every row saved is the department’s claim in the applying officer’s name. If anything changed since the review, Apply refuses and shows the new plan. **What the Apply Did** then gives the counts.", "steps"));
  add(P("A sheet not applied within 7 days is closed (Closed Unapplied); nothing it would have entered is touched. The sheet has no Responsible Unit or Dealing Officer columns: the department assigns the claimed cases afterwards. A sheet is seen only by its department’s holders of Enter Cases From a Sheet and the Super Administrator."));

  add(H3("Reminders and the Dashboard"));
  add(B("At 07:30 each day, a case entered by hand whose hearing date has passed with nothing recorded raises the alert **Enter What Happened** to the officer with the file (or to the owning department), in the bell and in the 08:00 digest; it closes when the update is entered."));
  add(B("The Dashboard’s **Needs Your Attention** list shows two items to people who enter next dates on the case: **Enter What Happened** (“Hearing passed, nothing recorded”) and **No Next Date** (“Give the next hearing date”) for a case entered by hand with no hearing to come. Both open the case page, where Update After Hearing and Edit Entry are."));

  add(H3("Where else entered cases appear"));
  add(B("**Insights and reports** count entered cases with the rest; the Insights group chosen at entry places a case whose court gives no category. A Court and Forum filter for the reports is still to come (section 13.3)."));
  add(B("**The Case Assistant** reads uploaded court orders as court orders. The typed details of a case entered by hand are the department’s own record, not court information: they are offered, labelled as entered by the office, only to those who may open the case, and never appear in All Court Orders. An uploaded order goes to SourceTrace, once it is connected, only after the case is linked to a CNR."));
}

function s5() {
  add(H1("5. Court data integration (NAPIX)"));
  add(H2("5.1 The gateway"));
  add(P("All court data comes from the NAPIX APIs through one integration component; no other part of the system calls the court."));
  add(B("**Access token.** ASLMS signs in with its own credentials, kept only in the server’s protected configuration file, and receives a token valid for about 55 minutes, shared by every part of ASLMS and renewed before it expires. A rejected token is renewed once and the call repeated."));
  add(B("**Encryption.** Every request and answer is encrypted as the NAPIX specification requires."));
  add(B("**Retries.** A busy court server is tried up to three times with short pauses; work that still fails returns to the queue."));
  add(B("**Call log.** Every attempt is recorded: which API, when, how long, the result and error, and the person whose action caused it."));
  add(B("**Answers kept.** Every successful answer is stored exactly as received; order and cause-list documents go to the document store."));
  add(B("**Two court families.** The same component holds a client for the High Court APIs and, since 6 December 2026, one for the District Court APIs of Assam, checked live with eleven calls on that day. A District Court answer of “no record” arrives as an encrypted error status, which the component reads before deciding whether the call failed."));
  add(H2("5.2 The hourly allowance"));
  add(P("NAPIX allows ASLMS about 1,000 High Court calls an hour and, separately, 1,000 District Court calls an hour, which are ASLMS’s alone (owner, 5 November 2026). ASLMS keeps one window for each court family, told apart by the API called, and detects when each window resets from its own call log, so a District Court call never uses the High Court allowance or moves its figures. The connection check (Overview) counts against the District Court allowance. The worker checks the High Court window with one High Court call (the Bench Master), not with the connection check. Within the High Court window ASLMS keeps a reserve so that people’s searches are not blocked by background work:"));
  add(table(["High Court calls left in the hour", "What may run"], [
    ["150 or more", "Everything, including the historical load and discovery"],
    ["100 to 149", "Only people’s requests and the daily cycle"],
    ["Fewer than 100", "Nothing from the queue; the worker waits for the reset"],
    ["Fewer than 50", "A person’s court search is refused with “try again shortly”"],
  ], [3000, CW - 3000]));
  add(P("A person’s look-up of a District Court case is refused in the same way when fewer than 50 District Court calls are left (`NAPIX_DC_SEARCH_FLOOR`); the officer may still save the case as a manual entry. District Court work on the queue (the reference lists, the records, status and orders of District Court cases, and the re-checks of District Court entries) waits while the District Court window is below its reserve."));
  add(P("At most six court calls run at a time for people’s requests; when all are busy a person waits up to 20 seconds and then sees “the court service is busy, try again shortly”, which is not counted against them."));
  add(H2("5.3 How a case enters the database"));
  add(P("A case arrives from a cause list, a person’s court search, department discovery (a weekly search by a department’s registered names), a department’s watchlist, the historical load, or an officer entering it by hand (section 4.18). Every path ends at one step that finds or creates the case and never creates a second copy. A case known only by its number from a cause list is created as provisional and a court lookup is queued; when the court confirms its CNR the provisional case receives it. The full court record then fills parties, advocates, acts, hearings, orders, applications, objections, transfers, writ details, linked cases and lower-court details, and every distinct version of the record is kept."));
  add(H2("5.4 How a held case stays current"));
  add(B("Cases not disposed: current status **every day** (250 cases per call), a full record **whenever the status changes** and **at least once every 7 days**: each night at 22:00 the cases whose last full record is 7 days old are queued, claimed cases first, oldest first, and a case refreshed for any reason waits a fresh 7 days."));
  add(B("A case just heard is checked again 3, 7, 14 and 30 days after the hearing, until the order for that hearing is stored."));
  add(B("New orders found in the full record are downloaded in the background, their text read, and the owners alerted."));
  add(B("Disposed cases are refreshed monthly for a year after disposal; a case restored to pending rejoins the daily cycle."));
  add(B("Cause lists for today and tomorrow are re-checked in the evening and morning; a corrected list is kept as a new version."));
  add(B("A past day whose cause list no collection has asked for is queued by a nightly check at 04:15 and named on the data collection overview; after an outage the daily cycle catches up the missed recent days as soon as the scheduler starts again (`CAUSELIST_CATCHUP_DAYS`, default 7)."));
  add(B("A claim or an accepted transfer queues a fresh full record at once."));
  add(B("District Court cases that ASLMS holds with their CNR (cases entered by hand and linked to the court’s record) are kept current in the same way, through the District Court client and within the District Court allowance: current status daily at 20:00 and the nightly refresh at 22:00 under its own daily number. A case entered by hand and not yet linked is re-checked instead (section 4.18)."));
  add(H2("5.5 Queue, priorities and failures"));
  add(P("All court work waits in one queue in priority order: reference lists, then the cause lists, then people’s requests (the court look-ups of a sheet of cases just below a person’s own search) and the daily status, then the full records (after a status change or a hearing, then the nightly 7-day refresh, claimed cases first), the historical load, and finally order documents; the re-checks of cases entered by hand come last of the daily work. Case details are completed before order documents, except for a case a person has asked for, which gets its orders at once. Two workers take items from the queue; the second never takes the daily status check, so order documents and short calls keep moving while the first waits on a slow status answer."));
  add(P("A failed item is retried after 10 minutes, 1 hour, 6 hours, 24 hours and 72 hours, then marked failed and listed for an operator, who can queue it again. “Not found” and input errors are not retried. If the court keeps failing, the worker pauses for five minutes."));
  add(H2("5.6 What is not fetched, and retention"));
  add(B("Search rows without a valid CNR are shown but not stored, so no identifier is ever made up."));
  add(B("Show Business is asked at 21:30 for what happened at each new hearing the court’s own record names (the status check or the full record), on days 1, 3, 7 and 14 after the hearing while the court has recorded nothing, and never again once it has; a hearing still not recorded after 14 days is marked Not Recorded by the Court. Only a refusal of the request itself ends the asking early; any other answer counts as nothing recorded yet. The answer is kept verbatim and its text fills the hearing. It is also the system health test. Act Details, Neutral Citation and Advocate Bar Registration are not used."));
  add(B("From the District Court APIs ASLMS fetches the reference lists (the state list, of which Assam, code 18, is kept; districts, court complexes, establishments and each establishment’s case types, every Sunday at 04:45 and on request) and, only for cases entered by hand, the search by case number, filing number or CNR, then the record, status and orders of a case the court found. The daily cause lists are not collected for district courts, and no District Court case is discovered or loaded otherwise."));
  add(B("Nothing is deleted except the call log, which is kept for two years. Cases, orders, documents, notes, the audit log and every answer as received are kept permanently."));
  add(P("The schedule of all jobs is in Annexure A, and the APIs used in Annexure C."));
}

function s6() {
  add(H1("6. Case Assistant and SourceTrace"));
  add(P("All AI in ASLMS goes through the Case Assistant’s connector interface. SourceTrace, the Government’s in-house retrieval-augmented generation service, is the intended AI. Until it is available, the owner has allowed (27 October 2026) one alternative for Case Assistant questions only: a local AI model served by Ollama on the ASLMS host or a server the Government controls, reached over the network. No cloud AI service or cloud model is used, no AI runtime runs inside ASLMS itself, and the system refuses to start if one is found or a cloud model is configured."));
  add(H2("6.1 What is sent, and what never is"));
  add(table(["May be sent to SourceTrace", "Never sent"], [
    ["Court orders and judgments, with their case details", "Case notes and their attachments"],
    ["Court filings uploaded by users, with their case details", "Internal and administrative documents"],
    ["", "File remarks, drafts, cause-list files and department uploads kept private"],
  ], [CW / 2, CW / 2]));
  add(P("The rule is enforced in three places, including the database. Ingestion records are append-only, with automatic retries and a screen listing failures."));
  add(P("The local model follows its own, narrower rule. By default, in every scope, it reads court information only: court orders, the court filings the officer may open, and the case details and hearings. On a case’s Assistant tab, and only there, the officer may press “Include This Case’s Internal Records”; from then on, in that conversation only, the model also reads that case’s saved notes, file movement with remarks, pending actions and department documents that the officer may open on the case page. Drafts are never read, another case’s records are never read, the switch is recorded in the audit log, and it cannot be switched off within the conversation."));
  add(H2("6.2 Current status: preview mode and the local model"));
  add(P("The Case Assistant screens, conversations, scopes, citations and privacy rules are built. The SourceTrace API documentation is awaited, so the connector to the real service is not yet built. In development and test, a preview mode answers by full-text search over the stored court text on the ASLMS server and shows the matching passages with the line “Preview: passages found in the court records, not an AI answer.” Nothing leaves the server. Preview mode is refused in production."));
  add(P("The local-model mode is built and allowed in production as the fallback until SourceTrace is connected. ASLMS finds the passages and records itself and gives them to the model as numbered sources; the model only writes the answer. Every sentence must cite its source; the server removes references to sources that were not given, then checks the answer sentence by sentence against the sources it cites (section 6.5), and an answer that fails those checks is replaced by a fixed line. Each answer shows which sources were court records and which were internal, and the text that was given to the model."));
  add(P("Pressing Enter sends a question; Shift and Enter start a new line. Sources are not listed under an answer: each reference in the text, such as S1, opens that source in a dialog with its excerpt and a link to open it, and a Sources button opens the full list. The model is given the officer’s earlier questions in the conversation, not its own earlier answers, so that it answers the new question instead of repeating itself; a check command measures how much answers repeat."));
  add(P("On a case’s Assistant tab, six quick facts are answered straight from the court record held for the case, without the AI: the next hearing, the parties, the advocates, the status, the date of the last order and the bench. They are recognised only when the whole question is one of a fixed set of English forms, such as “when is the next date” or “who are the parties”; any other question goes to the AI. A quick fact is marked “From the Case Record”, cites the case details as its source, gives the same values as the case page, and is stored and audited like any answer. This is a variation from the plan (section 13.2)."));
  add(P("The two assistants serve different purposes (owner, 12 November 2026). The Assistant tab on a case page is about that one case, as the plan describes, with other cases’ court orders for comparison; a line under its question box leads to the Assistant page. The Assistant page has three tabs: My Work, My Cases and All Court Orders. My Work answers twelve fixed questions about the officer’s own work: pending actions, files with the officer or sent by the officer, hearings, tomorrow’s cause lists, due dates, unread alerts, new orders, what needs attention today, the cases the officer claimed, the cases the department claimed and the cases recommended to the department and waiting to be claimed. Each is read from the same list the portal shows, with the officer’s own rights. ASLMS writes the answer, the count first (“You claimed 14 cases in the last 30 days.”), then at most 25 rows with links and a link to the full list; the local model only chooses which list to read, and when it is busy or not loaded a fixed keyword table chooses instead. Remarks, note text, documents, alert texts and recommendation reasons are never shown, and the assistant never claims, sends or assigns."));
  add(H2("6.3 Privacy rules"));
  add(B("Court information from NAPIX is open to every Case Assistant user. A cited order of a case the person cannot open is shown on a read-only court-record page with public facts only, never the owner, notes, file or documents; each opening is audited."));
  add(B("Department uploads, court filings included, appear only for people who may already see that document."));
  add(B("Conversations are private to the person who held them; no administrator or auditor can read them."));
  add(B("An answer that drew on an internal record the person can no longer open is hidden when read again."));
  add(B("Every question, answer and court-record opening writes an audit record with lengths, fingerprints and identifiers, never the text."));
  add(B("Each user may ask 30 questions an hour, one at a time."));
  add(H2("6.4 Approved alternative: a local model on Government machines"));
  add(P("Because SourceTrace is not yet available, the owner approved on 27 October 2026 a local model, served by Ollama on the ASLMS host or another Government server, as the Case Assistant’s answering engine until SourceTrace is connected. It is allowed in production and recorded as a variation from the plan (section 13.2). The first part and the second, questions about the officer’s own work from the Assistant page (My Work), are in service; the owner’s live check of My Work is still to be recorded. On the owner’s case research plan (12 November 2026) the same local server also turns court orders into vectors for the meaning search, writes AI summaries (in service since 18 December 2026) and, once switched on, precedent notes (section 6.5)."));
  add(table(["Rule", "How it works"], [
    ["Nothing leaves Government machines", "The model runs locally; a cloud model name or address stops the system from starting, and in production the model must be on a private address."],
    ["Court information by default", "In every scope the model reads only court information: orders, permitted court filings, and case details and hearings."],
    ["Internal records only when switched on", "On a case’s own page, the officer may switch on “Include This Case’s Internal Records”. Only then, and only for that case, the model also reads its notes, file movement and department documents that the officer may see. Drafts are never read. Switching on is audited and marked on the conversation."],
    ["Sources checked", "ASLMS picks the passages; the model writes only from them and must cite them. The server checks every citation and withholds an answer without a valid source. Each source opens from its reference in the answer, and the full list from the answer’s Sources button."],
    ["My Work questions", "From the Assistant page, twelve questions about the officer’s own work (pending actions, due dates, hearings, alerts, new orders, cases claimed and cases waiting to be claimed) are answered from the same lists the portal shows, never from note contents. ASLMS writes the count and the list; the model only chooses which list."],
    ["Meaning search and checks", "A second, small local model (embeddinggemma:300m) turns court orders and court-public case facts into vectors so that orders are found by meaning; no note or internal record is ever indexed. Every answer is checked sentence by sentence against the sources it cites."],
    ["Summaries", "The chat model writes cited AI summaries of claimed cases and of judgments and final orders, from court information only, one at a time, beside the court’s work, giving way to people’s questions and to precedent notes (in service since 18 December 2026)."],
    ["Precedent notes", "Built and switched off until the owner’s check: an officer’s private note on an issue, written one court order per call from court information only, every sentence checked and cited."],
    ["SourceTrace unchanged", "SourceTrace keeps the plan’s rule: court orders and court filings only."],
  ], [2800, CW - 2800], { boldFirst: true }));
  add(P("The default model is qwen3.5:4b, which runs on a graphics card with 8 GB of memory and answers in a few seconds; a larger model can be set for the pilot server. The assistant informs and never acts: it cannot send files, change stages or write notes."));

  add(H2("6.5 Case research: how orders and case details are used"));
  add(P("The owner’s case research plan (12 November 2026) has four steps, local first and SourceTrace later: reading every court order into its parts, a meaning search over the orders, similar cases and summaries, and precedent notes. The first three steps are in service; the fourth, precedent notes, is built and deployed and switched off until the owner’s check of the local model. Each is a variation from the plan, which gave this work to SourceTrace (section 13.2). None of them calls the court, sends anything to SourceTrace or reads a note, a file remark, an internal document or a draft. This section explains how each works; Annexure E follows masked orders through them."));
  add(H3("Reading orders by rules"));
  add(P("The reading uses fixed rules, with no AI. Nothing it produces is sent anywhere."));
  add(P("**The order template.** Every order is printed from the court’s template. In order, the text has a page marker on each page (Page No. n/N), the case’s CNR, the court’s header, the case number, the cause title with the parties and their addresses, the advocates for each side with their counsel codes, an optional block of linked cases, the word BEFORE and the judges (or the Deputy Registrar for a registrar’s order), a heading (ORDER, JUDGMENT or JUDGMENT & ORDER), the date, numbered paragraphs, the judge’s sign-off and the line Comparing Assistant. On 3,000 orders from the development database, 98.0% followed this layout; the rest are kept whole as one body with a note. Variations seen in practice are also handled, for example a coram followed directly by the date, a heading spaced out as O R D E R, and an order date broken over two lines."));
  add(P("**The clean-up.** The reader removes the page markers, the stray word “undefined” and the trailer, and rejoins lines broken across pages, so the body is the court’s own words in paragraphs. It never edits the stored text. Every part it finds keeps its page and its start and end positions in that stored text, so any part can be found again exactly."));
  add(P("**The cross-checks.** The CNR, case number and date printed in the order are compared with what ASLMS holds from the court. A difference is shown to the Super Administrator on the data collection console, Problems and Fixes, Data Gaps, as Order Reading Checks. It lists identifiers and printed values only, never the order’s text, and nothing held is ever overwritten. An order printed once for several cases (a common order, shared by up to 64 cases in the development data) is labelled Common Order and is not an error."));
  add(P("**The tags.** Each order is tagged as an interim order, a final order or a judgment; as a registrar’s order or not; and as procedural (for example “List after four weeks”) or substantive. The tags are read from the order’s words and never change the form the court reported. Orders with the same body are recognised by a fingerprint so that later research can hold each once and rank routine orders low, while every order still counts fully in the case’s history."));
  add(P("**The facts.** For judgments and final orders, rules extract the outcome (allowed, partly allowed, dismissed, disposed of, withdrawn or closed), the directions to a named party with any time limit and the date it falls due, the acts and sections cited and the earlier judgments cited, each with its page. A judgment’s paragraphs are grouped into its parts (opening, facts, the petitioner’s submissions, the respondents’ submissions, issues, reasoning, conclusion) found by the court’s own headings and standard phrases; a part never cuts a paragraph, and an interim order’s short body is one unit."));
  add(P("**What the Order Says.** On the case page’s Orders tab, each order opens a reading: the cleaned order without the cause title and addresses, with the next-date sentence marked, the labels Procedural, Registrar Order, Judgment, Final Order and Common Order, and, for judgments and final orders, the outcome, directions, acts and judgments cited, with links that open the order’s PDF at the right page. Only a person who may open the case and its documents sees it."));
  add(P("**The chain of evidence.** Each reading keeps the order it came from, the stored PDF’s SHA-256 fingerprint, the fingerprint of the exact text read and the version of the rules. The order record holds the court’s answer verbatim, the PDF is the verbatim Show Order answer, and the order belongs to a case by its CNR, so any statement can be traced back to the court’s own record. When a PDF or its text changes, or the rules are improved, the order is read again; the old reading is marked replaced and kept, never deleted."));
  add(P("**Running it.** A job every 5 minutes reads new orders in batches, with no call to the court or SourceTrace and no priority over court work; a one-time catch-up reads the roughly 260,000 orders already held. An order that cannot be read is recorded as a failure and tried again after the others. Orders without a text layer (scanned) are not read until text recognition is available. Once a day, from 01:30, a full check looks for orders whose PDF or text changed since they were read, whose text has gone, or whose reading failed, and reads them again; a text extracted again with the same characters is not read again. The case page’s Orders tab says plainly why an order has no reading (not read yet, scanned, text could not be read, not read into parts), and a person who may not open the order’s PDF sees only the court’s next-date sentence."));

  add(H3("The meaning search"));
  add(P("A word search finds an order only when it uses the words of the question. Officers rarely know those words: “regularisation of contractual teachers” may be written in an order as “services of the petitioners engaged on contract be absorbed”. The meaning search finds such passages. It serves the Case Assistant’s All Court Orders and My Cases tabs and the related orders of other cases on a case’s Assistant tab; a case’s own orders on its tab are searched as before."));
  add(P("**Chunks that follow the order.** Each order body read by the rules above is cut into chunks along its own structure. An interim order’s body is one chunk. A final order or judgment is cut into runs of whole paragraphs inside one part (facts, submissions, issues, reasoning, conclusion), each run closed once it reaches about 1,000 characters or the part ends; a run never crosses a part. Only a paragraph longer than 5,120 characters is split, at a sentence end. Chunks do not overlap. Orders with exactly the same body, such as “List after four weeks.”, share one set of chunks. The cause title, addresses and advocates are never indexed."));
  add(P("**The case sheet.** Each case also has one short sheet written from its court-public details: case type, year and court, the court’s category, acts and sections, the petitioners and respondents, the status and disposal, and the short orders of its last five hearings. It never holds the CNR, the ASLMS reference, the next hearing, the owner or anything internal. The sheet carries the subject of a case into the search."));
  add(P("**From text to vector.** A local embedding model, embeddinggemma:300m, chosen by a test on 200 orders (owner, 23 November 2026), reads each chunk with a short line naming its form, part and paragraphs (for example “Judgment · Reasoning · paragraphs 14 to 16”) and returns a list of 768 numbers, its vector. Passages that mean similar things have vectors close together, whatever their words. The vectors are kept in the ASLMS database (PostgreSQL with the pgvector extension) with an index for fast nearest-neighbour search. Every vector records the model’s name and fingerprint; a different model or a re-downloaded one makes new vectors, and the old ones stop being used at once."));
  add(P("**Two lists, merged.** For each question ASLMS makes two ranked lists of up to 100 items: a **words list** from the database’s text search, which finds case numbers, citations and section numbers, and a **meaning list**, the chunks whose vectors are nearest to the question’s own vector. They are merged by reciprocal rank fusion: an item scores 1 ÷ (60 + its rank) in each list it appears in, and the scores are added, so an item high in both lists comes first. Procedural orders are then weighted down (× 0.5) and judgments and final orders up (× 1.2), so they still count but substantive orders rank first. At most two passages of one order are kept, so one long judgment cannot take every place. Orders whose text arrived in the last minutes, and are not yet indexed, are still found by the word search, and a matching case sheet brings that case’s court details as a source. If the question cannot be turned into a vector within 5 seconds, the answer is built from the words list alone; the question is never refused for that."));
  add(P("**What the model is given.** The model receives at most six numbered sources in the merged order. For each passage it gets a full heading built from the held data (order date, case number, the court’s category, the judge, the form, the part, the paragraphs and the pages), then the matched paragraphs and their neighbours from the same part, up to 4,000 characters. The search matches small and the model reads the surrounding part."));
  add(P("**The sentence checks.** Every local-model answer, in every scope, is checked by the server sentence by sentence before it is shown. A quotation in double quotes must appear in a cited source character for character. A sentence that states a fact must cite a source. Every date, number, case number or citation, name and outcome in a sentence must be found in the sources that sentence cites. A sentence that fails is removed, and one line under the answer says how many were removed and why. The whole answer is withheld, with a fixed line pointing to the sources, when its first sentence fails, when more than half fail, or when no cited sentence remains. Rules cannot catch a wrong reading of words quoted correctly, nor a missing “not”: the answer stays labelled as an AI answer and its sources stay shown beside it."));
  add(P("**The chain of evidence.** Each chunk keeps its part, paragraphs and exact place in the order’s text, the stored PDF’s fingerprint, the version of the rules and of the chunker, and the model of its vector. A passage is cited only while the order’s text still matches the reading it came from; if the text has changed, the passage is left out of the answer, and an older answer citing it shows “Text Has Changed”."));
  add(P("**Running it.** A job every 5 minutes cuts chunks for new readings and new case sheets and turns waiting chunks into vectors; a daily check at 01:45 puts right anything it missed. Indexing never calls the court, never uses the court-data queue and pauses while a person’s question is being answered. The first full build ran on 24 November 2026: 446,349 chunks (361,451 order passages and 84,898 case sheets), turned into vectors on the development machine’s graphics card in 5 hours 23 minutes, about 2.7 GB in the database. 58 chunks, the long cause titles of mass petitions, were refused by the model as too long; they are still found by the word search. The meaning search is switched on by the setting `RESEARCH_INDEX_ENABLED`; with it off, the Case Assistant answers from the word search as before."));

  add(H3("Similar cases"));
  add(P("**The case vector.** Each case has one vector of its own, worked out inside the database from vectors already held: the case sheet’s vector plus the average of the vectors of its substantive orders, scaled to one length. No model is called. It is kept current by the 5-minute job and checked in full every night."));
  add(P("**Similar Cases for a case.** The ten cases whose vectors are nearest to the case’s own, leaving out the case itself, merged cases and every case already linked to it (the main matter, appeals, contempt, connected cases). An interlocutory application is shown as its main case. Each result gives the case number, type, the court’s category, status and, for a disposed case, the outcome read by rule from its latest final order or judgment, with the passage of its orders nearest in meaning. The passage is court text, never AI text. Another department’s case shows only its court-public facts, and links to its case page only when the reader may open it."));
  add(P("**Find Cases Like This.** From a description in words on All Court Orders, ASLMS merges the description’s nearest case vectors with the meaning search of the orders, by the same rank fusion, and lists the ten best cases with their passages. The All Court Orders filters apply. Each search counts against the person’s hourly Case Assistant allowance and is audited with a fingerprint of the description, never its text. **Ask About Similar Cases** opens All Court Orders limited to those cases, so a question is answered from their orders only."));
  add(P("**Where they are seen.** Similar Cases is a tab of the case page and Find Cases Like This a part of All Court Orders (sections 4.5 and 4.11), in service since 17 December 2026; the server side was deployed on 6 December 2026."));

  add(H3("Case summaries"));
  add(P("**Two kinds.** A case summary covers the whole case; an order summary covers one judgment or final order and sits under What the Order Says. Both are written by the local chat model from court information only: the case’s stable court details (number, type, filing and registration, category, acts, parties, status and disposal; never the next hearing, the bench, the advocates or the CNR) and the bodies of its orders as read by the rules, never notes, filings, remarks or internal documents."));
  add(P("**What the model reads.** The court details come first, then every order, oldest first, within a budget of 36,000 characters. A judgment is given by its parts in a fixed order of value: the conclusion whole, the issues, the first passages of the facts, the last passages of the reasoning, then each side’s submissions. When everything does not fit, procedural orders are left out first, oldest first; the latest order is never left out, and each order left out is recorded with the reason. Nearly every case fits whole."));
  add(P("**What it writes.** The model fills fixed parts: for a case, What the Case Is About, What the Court Has Ordered (one sentence per important order), Where It Stands and Directions to the State; for an order, What the Court Decided, Main Reasons and Directions to the State. The headings are ASLMS’s, never the model’s. Each sentence comes back with its own list of sources, and ASLMS places the source marks at the end of the sentence itself. The summary passes the same sentence checks as an Assistant answer, and ASLMS stores with each kept sentence the page and paragraph of the order that backs it, so each statement opens at its page. A summary is labelled “AI Summary: Check Against the Orders” and never changes a court record, a date, a stage or an owner."));
  add(P("**Added sources and withheld summaries.** When a sentence cites at least one source but its quotation, date, number, case number or name is found only in another source given to the model, ASLMS adds that source (the lowest one, or at most two together) to the sentence, shown like any other source; it never adds a source to a sentence that cites none, nor for an outcome word. A sentence that still fails is removed and counted in the note under the summary. The whole summary is withheld when more than half its sentences are removed, when no cited sentence is left, or, for an order summary, when no sentence of What the Court Decided is left. Unlike an Assistant answer, a summary is not withheld because its first sentence fails: that sentence is removed like any other (owner, 20 December 2026; Annexure E.16 shows it)."));
  add(P("**Versions and Out of Date.** Every writing is a new version, kept for good; older versions stay in the history. Each version records the exact orders and fingerprints it was written from. When a new order arrives or a source changes, the summary of a claimed case shows “Out of Date, Refreshing” until the new version is written; any other case’s summary is marked out of date and refreshed when someone next opens it."));
  add(P("**Which cases, and when.** Every claimed case has a summary, refreshed when a new order arrives; the judgments and final orders of claimed cases get order summaries after that; any other case is written the first time someone opens its summary. A separate service, the summary writer, writes one subject at a time, a person’s request first. It works beside the court’s work and never waits for it, but gives way to people: it starts only when no Case Assistant question has been asked in the last minute and no precedent note is being written, and a summary under way stops within about half a second when a question or a note begins, to be taken again later. Each writing takes about 5 to 15 seconds on a graphics card. Every request and writing is audited, without the text."));
  add(P("**Orders still being read.** In the background, a case whose newest order is still waiting for its document, text or reading is left until that order is read, for at most 24 hours from its arrival (the setting SUMMARY_WAIT_HOURS); after that the order is left out with the reason that no text could be read from it. A person’s request is never held back: it is written at once from the orders already read, the newest order is listed as “Its text has not been read yet”, and the summary shows Out of Date until it is written again."));
  add(P("**In service.** Summaries were switched on by the owner on 18 December 2026 (setting SUMMARIES_ENABLED). The writing beside the court’s work and the sentences returned with their own sources followed on 19 December 2026, and the added sources, the summary’s own first-sentence rule and the holding of background cases in the queue on 21 December 2026 (prompt version 3). A summary withheld under an earlier prompt version is written again once the version changes; a written summary is written again only when an administrator asks for it."));

  add(H3("Precedent notes"));
  add(P("**What a note is.** An officer states an issue in words on All Court Orders and ASLMS writes a private note of what the courts decided on it: one entry for each case found, with the Holding, Reasoning in Brief and Directions to the State, every sentence cited to the order it comes from. It follows the owner’s case research plan of 12 November 2026 (local first, then SourceTrace) and is built and deployed; it is switched off (setting PRECEDENT_NOTES_ENABLED) until the owner’s check of the local model, and the button shows only when it is on."));
  add(P("**Finding the orders.** The meaning and word search described above, with the officer’s Search Filters, over substantive judgments and final orders only (interim orders only when the officer ticks them). One order is taken for each case, the case’s best match, up to 12 cases (the setting PRECEDENT_NOTE_CASES, 3 to 25; the officer may ask for fewer). An order whose text has changed since it was read is left out and counted."));
  add(P("**One model call per order.** Each chosen order gets its own call to the local chat model, given only that order’s parts, best first (its conclusion, its directions, the matched passages, its last reasoning, then its first facts), within 12,000 characters. The model sees one order at a time, so a holding can never be put against the wrong case, and a note stopped early keeps the entries already written. Each field passes the sentence checks: an entry whose holding fails is shown as Withheld by the Checks, with only the facts read by rule; reasoning or directions that fail are left out with a line saying so; an order the model reads as not deciding the issue is listed under Read and Left Out."));
  add(P("**The note.** ASLMS, not the model, puts the note together from the entries: grouped by year, then by the outcome read by rule (Allowed, Partly Allowed, Dismissed, Disposed Of, Withdrawn, Closed, Outcome Not Read), with a heading line counting what was read, written, left out and withheld. Each entry’s heading (case number, order and date, judge, outcome, and Against the State where the rule reads it so) is written from held data. Every citation names the order, its date and page and opens the exact passage; when an order’s text changes later the note says so and offers Write Again. Each Write Again is a new version; earlier versions are kept, and entries are never changed once written."));
  add(P("**Running it.** Notes are written in the background, one at a time, by a runner inside the application server, which gives way to people’s Case Assistant questions before every order (a question waits for one short call at most) and takes the local model ahead of the summary writer. A note has 300 seconds of its own working time (PRECEDENT_NOTE_SECONDS) and 60 seconds for each order (PRECEDENT_CALL_SECONDS). An officer may write one note at a time and 10 a day (PRECEDENT_NOTES_PER_DAY); at most 5 wait in all (PRECEDENT_QUEUE_MAX), beyond which the officer is asked to try again in a few minutes. A note stopped by its time, by a restart of ASLMS or by the model going away says Stopped Early, with how many orders were read; it is never resumed on its own. Notes never call the court and use no court-data queue."));
  add(P("**Privacy.** A note is built from court information only (the parts of court orders and the court-public facts of their cases), never from notes, custody remarks, uploads or internal documents. It is its officer’s own: any other person, the Super Administrator included, is told it is not one of theirs. The audit log records that a note was asked for and written, with counts only; the issue’s words are never written to the audit log, the page address, a confirmation message or another screen."));
}

function s7() {
  add(H1("7. System architecture"));
  add(H2("7.1 Layers"));
  add(table(["Layer", "Components"], [
    ["Delivery", "The web portal with its own server-side layer that keeps sign-in tokens in secure cookies; the reverse proxy for encryption in transit, host-name checks and throttling"],
    ["Application", "The application programming interface: cases and search, ownership and inbox, custody and notes, documents, alerts and calendar, Case Assistant, reports, administration and audit, with visibility applied to every request"],
    ["Processing", "The cause-list document reader, the matching engine, the case tracker, order text extraction, the order reader, next-date reading, the State Insights readings, the research index, the summary writer, the precedent note runner, alert generation and the e-mail dispatcher"],
    ["Integration", "The NAPIX gateway for the High Court and District Court APIs (encryption, token, retries, an allowance per court family, call log), the scheduler and the queue workers, the SourceTrace connector interface and the local model connection"],
    ["Data", "The PostgreSQL database with connection pooling, the document store, full-text search over cases, orders and documents, and the vectors of the meaning search"],
    ["Operations", "Backups with a weekly restore check, the virus scanner, monitoring, alerting and dashboards"],
  ], [2000, CW - 2000], { boldFirst: true }));
  add(H2("7.2 Technology"));
  add(table(["Component", "Technology"], [
    ["Web portal", "Next.js (React), server-side layer for sessions"],
    ["Application server", "Python 3.11+, FastAPI"],
    ["Background jobs and scheduling", "Celery with Redis; a dedicated queue worker for court data"],
    ["Database", "PostgreSQL 16 with the pgvector 0.8.7 extension for the meaning search, in the project’s own server image; PgBouncer for connection pooling in transaction mode"],
    ["Document store", "Server file storage, each file named by its content fingerprint and linked from the database"],
    ["Schema changes", "Alembic migrations, applied only through an explicit, backed-up upgrade step"],
    ["Virus scanning", "ClamAV"],
    ["Reverse proxy", "nginx, with TLS"],
    ["Monitoring", "Prometheus, Alertmanager, Grafana, Flower and exporters for the database, Redis, PgBouncer and ASLMS operations"],
    ["Deployment", "Docker containers with Docker Compose"],
    ["AI", "SourceTrace through its API when connected; until then, optionally, local models (Ollama) on the ASLMS host or a Government server: a chat model for answers, summaries and precedent notes and a small embedding model for the meaning search"],
  ], [3000, CW - 3000], { boldFirst: true }));
  add(H2("7.3 Services"));
  add(table(["Service", "Role"], [
    ["proxy", "The only published service: TLS, host-name check, body limits, per-address throttling"],
    ["web", "The portal"],
    ["api", "The application programming interface, and the precedent note runner (switched off until the owner’s check)"],
    ["worker", "The court data queue, every kind of item"],
    ["worker2", "The second slot of the court data queue: every kind except the daily status check"],
    ["scheduler", "The timed jobs (Annexure A)"],
    ["ai-writer", "The summary writer: one process writing one AI summary at a time through the local model, beside the court work and never waiting for it, giving way to Case Assistant questions and to a precedent note; idle only while summaries are switched off"],
    ["init", "Start-up checks, database role passwords and reference data; then exits"],
    ["migrate", "The explicit upgrade step, with a backup first"],
    ["backup", "Database dumps, the document store mirror, retention and the weekly restore check"],
    ["postgres, pgbouncer, redis", "Database (PostgreSQL 16.15 with pgvector), connection pooling, token and message store"],
    ["clamav", "Virus scanning of every upload"],
    ["monitoring services", "Prometheus, Alertmanager, Grafana, Flower and the exporters"],
  ], [2800, CW - 2800], { boldFirst: true }));
  add(H2("7.4 Network separation"));
  add(B("Only the reverse proxy is reachable from the office network, on ports 443 and 80 (80 only redirects to 443)."));
  add(B("The proxy can reach only the portal; it cannot reach the application server, the database or Redis."));
  add(B("The portal and the application server share a separate network; the application server trusts forwarded addresses only from the portal."));
  add(B("The database, pooler, Redis and virus scanner sit on an internal network with the back-end services."));
  add(B("Monitoring screens are published on the host’s loopback only and opened through a secure tunnel."));
  add(B("Outbound access is limited to the NAPIX gateway, the mail relay and the virus-signature servers."));
}

function s8() {
  add(H1("8. Data design"));
  add(H2("8.1 Principles"));
  add(B("Built new from an approved database standard and schema design; the database started empty and is filled only from the court’s official data, user actions and department discovery."));
  add(B("Every table has a time-ordered unique key; records people refer to carry a readable reference number."));
  add(B("Code sets (case types, stages, user types, functions and others) live in reference tables, not in code."));
  add(B("Legal records are never deleted; events and the audit log are append-only."));
  add(B("Every field the court returns has a defined home in the schema, and each answer is also kept as received."));
  add(B("Schema changes are made only through new, reviewed migrations; an applied migration is never edited."));
  add(H2("8.2 Data groups"));
  add(table(["Group", "Contents"], [
    ["Reference", "Code sets and reference-number sequences"],
    ["Organisation and sign-in", "Offices, designations, logins, memberships, user types, functions, grants, devices, sessions and sign-in codes"],
    ["Court masters", "States, districts, benches, case types and acts from the court"],
    ["Courts and forums", "One list of every court and forum: the Gauhati High Court and its benches, the District Court establishments of Assam from the court’s reference lists, and the forums the Super Administrator adds (the Supreme Court, tribunals, commissions), with each forum’s case types and the kinds of proceeding"],
    ["Cases", "Cases, parties, advocates, acts, hearings, applications, objections, transfers, writ details, links, lower-court details, status records and record versions"],
    ["Cause lists", "Lists by date, bench and version, and every entry as printed"],
    ["Ownership and matching", "Counsel codes, keywords, name patterns, watchlists, scoring settings and history, scores, recommendations, ownership, transfers and dismissals"],
    ["Manual entries", "Cases entered by hand: each entry with its versions, the look-ups made before saving, the court records found later and the holder’s decisions, uploaded court orders, the links between a case and its earlier or later proceedings, and the sheets of cases checked with their rows (never the sheet file itself)"],
    ["Workflow", "File movements, pending actions, stages, administrative tickets and general requests with their track"],
    ["Notes and documents", "Append-only notes with attachments, orders, uploaded documents, extracted text and visibility"],
    ["Next dates, alerts and notifications", "Next dates from orders, alerts, notifications and preferences"],
    ["Case Assistant", "Conversations, ingestion records and their status"],
    ["Order readings and research index", "Order readings by parts, Insights readings, the passages and case sheets of the meaning search with their vectors, case vectors, AI summaries and their versions; all derived from stored court text and rebuilt from it if lost. Precedent notes, their versions and their entries (entries append-only) are kept with them; they are the officers’ own work and are not rebuilt"],
    ["Events and audit", "Case timeline events and the permanent audit log"],
    ["Integration and operations", "The court call log, answers as received, the fetch queue, job runs, failures and the data-load state"],
  ], [3000, CW - 3000], { boldFirst: true }));
  add(H2("8.3 Identifiers"));
  add(table(["Identifier", "Example", "Source"], [
    ["CNR", "GAHC010031562021", "Always from the court; never made up"],
    ["ASLMS case reference", "ASLMS/GHC/CASE/2026/000280", "Given by ASLMS on the court’s code; year and running number"],
    ["Provisional case", "Case type, number and year only", "From a cause-list line until the court confirms the CNR"],
    ["District Court case reference", "ASLMS/ASKM01/CASE/2026/000001", "On the establishment’s own court code from the court’s reference lists, never made up"],
    ["Forum case reference", "ASLMS/SCI/CASE/2026/000001", "On the code the Super Administrator gave the forum (SCI for the Supreme Court)"],
    ["General request", "ASLMS/HOME/GRQ/2026/000012", "Given by ASLMS on the requester’s department code; GOA where there is no department"],
  ], [2600, 3438, 3600], { boldFirst: true }));
}

function s9() {
  add(H1("9. Security"));
  add(H2("9.1 Sign-in and sessions"));
  add(B("The sign-in form is on the public home page (section 4.16); the home page shows general words and sample pictures only, never a figure or a record."));
  add(B("Individual accounts only. Every sign-in needs the password and a six-digit code sent by e-mail, valid for 10 minutes, on every device."));
  add(B("Ten wrong passwords or codes lock the login for 15 minutes. Repeated attempts from one address are throttled at the proxy."));
  add(B("Passwords need at least 10 characters with a letter and a digit, and are stored only as a one-way hash (argon2id)."));
  add(B("At first sign-in the person must change the password and confirm their profile with a mobile number. A sign-in from a new device sends a notice."));
  add(B("Sign-in tokens are kept in secure, http-only cookies that page scripts cannot read; a person is signed out after 30 minutes without their own activity (clicks, typing, scrolling or moving between pages; background refreshes do not count), after a two-minute warning, and every session ends at most 12 hours after the code sign-in."));
  add(B("The server checks both limits on every request and every token renewal, so a session the server has ended cannot be continued from the browser; every session end, whether by sign-out, idle time or the 12-hour limit, writes an audit record."));
  add(B("Forgotten password: a code by e-mail; the answer is the same whether or not the address is registered."));
  add(B("Disabling a login ends its sessions; an administrator can sign a person out everywhere."));
  add(H2("9.2 Access control"));
  add(B("Role-based functions with per-person grants, and the State, department and directorate hierarchy, applied by the server to every request."));
  add(B("Per-note and per-document visibility; private records hidden from State-wide readers unless specifically granted."));
  add(B("A case a person may not see is answered as “not found”."));
  add(H2("9.3 Accountability"));
  add(B("An audit record for every significant action: sign-ins, ownership decisions, file movements, notes, uploads and downloads, user and access changes, configuration changes, court searches and exports."));
  add(B("Audit records and notes cannot be changed or deleted."));
  add(B("Every court call is logged with the person behind it, even when the call fails."));
  add(H2("9.4 Uploads"));
  add(B("Only PDF, Word and image files, checked by content; a 20 MB limit; a virus scan before anything is stored."));
  add(B("One exception, at the owner’s request: the Excel sheet of Enter From a Sheet (section 4.18), at most 5 MB and 500 rows, is virus-scanned, read in memory and never stored; only its fingerprint, its name and the rows read are kept."));
  add(H2("9.5 Secrets and configuration"));
  add(B("Court credentials and every other secret are kept only in the server’s protected configuration file; never in the code, the database, the logs or the source repository."));
  add(B("Required secrets are checked at start-up; the system refuses to start in production without them."));
  add(B("Court credentials are never sent to the browser."));
  add(H2("9.6 Infrastructure hardening"));
  add(B("TLS for all browser traffic, with an internal certificate authority; host-name checking and request body limits at the proxy."));
  add(B("Separate database roles for the application, read-only monitoring and administration, with passwords stored as SCRAM verifiers."));
  add(B("Containers run as an unprivileged user, with no new privileges and all Linux capabilities dropped for the application services; logs are rotated."));
  add(B("Redis is password-protected and memory-only. Monitoring screens are not exposed to the network."));
  add(H2("9.7 Data protection"));
  add(B("All data is kept on government infrastructure; no public cloud service is used."));
  add(B("No case data is sent to any cloud AI service; only court orders and court filings may go to the in-house SourceTrace service, and the local model on Government servers reads one case’s internal records only after the officer switches them on (section 6)."));
  add(B("The meaning search, similar cases and AI summaries run on the same local model service on Government servers; their vectors and summaries are kept in the ASLMS database and are built from court information only, never from notes or internal documents."));
  add(B("Precedent notes are written from court information only and are private to the officer who asked for them; the words of the issue are never written to the audit log or to any log."));
  add(B("E-mails never contain note text or document names."));
  add(H2("9.8 Security review"));
  add(P("Every change is reviewed against these rules before it is accepted, and the source repository is scanned for secrets on every change (section 12). An independent security audit of the whole application, with proof-of-concept tests and a findings report, is scheduled before the pilot."));
}

function s10() {
  add(H1("10. Non-functional characteristics"));
  add(table(["Area", "Characteristic"], [
    ["Availability of court data", "Daily cycle before court hours; evening and morning cause-list checks; automatic retries over 72 hours; nothing lost on failure"],
    ["Capacity", "About 1,000 High Court calls an hour shared fairly by priority, and a separate allowance of 1,000 District Court calls an hour; six simultaneous court searches; 30 court searches and 30 Case Assistant questions per person per hour"],
    ["Responsiveness", "Case pages, dashboards and lists read only the ASLMS database and never wait for the court"],
    ["Recoverability", "Backups every six hours with a weekly automatic restore test; worst-case loss about six hours of user work"],
    ["Observability", "Metrics, 17 tested alert rules and three dashboards; alerts e-mailed to the operations team"],
    ["Usability", "Plain-language labels; layouts checked at phone, tablet, small laptop and desktop widths (375, 768, 1024 and 1280 pixels); keyboard access; reduced motion respected"],
    ["Maintainability", "Layered design, reference data in tables, automated tests and continuous integration on every change"],
    ["Portability", "Docker containers; the same files serve a development machine and a State Data Centre virtual machine, including an offline host"],
  ], [2600, CW - 2600], { boldFirst: true }));
}

function s11() {
  add(H1("11. Deployment and operations"));
  add(H2("11.1 Host requirements"));
  add(table(["Resource", "Requirement"], [
    ["Processor and memory", "4 cores; at least 8 GB for the containers"],
    ["Disk", "200 GB free on SSD; backups on a second physical disk. On 9 December 2026 the database was about 10 GB, of which the research index was about 2.7 GB, and one database dump about 3.6 GB"],
    ["Graphics card", "Optional but advised for the local model: the meaning-search backfill of 446,349 passages took 5 hours 23 minutes on a laptop graphics card; on processors alone it takes several times longer"],
    ["Inbound", "Ports 443 and 80 to the proxy only, from the office network"],
    ["Outbound", "The NAPIX gateway (HTTPS), the government mail relay, the virus-signature servers (or an offline mirror)"],
  ], [2800, CW - 2800], { boldFirst: true }));
  add(H2("11.2 Installation and upgrade"));
  add(N("Prepare the host and the protected configuration file; run the start-up checks.", "inst"));
  add(N("Build or load the container images (an offline host loads saved images).", "inst"));
  add(N("Apply the database schema through the explicit upgrade step, which takes a backup first and refuses an image built from different code.", "inst"));
  add(N("Start the services, with court data collection switched on by the operator for that run.", "inst"));
  add(N("Check the services, the page checks and the monitoring targets, and check that the backup service is running.", "inst"));
  add(P("A release that changes the database stops the portal for about an hour on the present data: the backup taken before the upgrade took about 27 minutes on 9 December 2026 (a scheduled backup up to about 46 minutes), and grows with the data."));
  add(H2("11.3 Backups and restore"));
  add(B("A database dump and a copy of the document store every six hours (00:30, 06:30, 12:30 and 18:30), each with a manifest of counts and checksums."));
  add(B("Retention: everything for 48 hours, daily for 14 days, weekly for 8 weeks, monthly for 12 months, and the last five pre-upgrade backups."));
  add(B("Every Sunday the latest backup is restored into a scratch database and compared."));
  add(B("A weekly encrypted off-machine copy, or the State Data Centre’s backup service."));
  add(B("After every deployment the operator checks that the backup service is running, with its image built from the deployed code. It was found stopped from 25 October to 7 December 2026; after it was restarted, the 12:30 backup of 7 December and a restore check (0 differences) passed. This check is now a step of every deployment."));
  add(B("A restore needs the project’s own database server image with the pgvector extension, because the research index uses it."));
  add(H2("11.4 Monitoring"));
  add(P("Prometheus collects metrics every 30 seconds and keeps them for 30 days. Grafana shows the overview, the court data flow and the database. Alertmanager e-mails the operations team when a rule fires, for example the worker stopped, the court failing, the queue backing up, a backup missing, low disk, or the virus scanner down. Flower shows the scheduler’s tasks."));
  add(H2("11.5 Pilot go-live checklist"));
  add(B("Production start-up checks pass; only ports 443 and 80 reachable from another computer."));
  add(B("TLS checked from a pilot computer; throttling and the virus scanner checked through the proxy."));
  add(B("First backup and restore check passed, with the restore time recorded."));
  add(B("Connection pooling in the path and monitoring up, with a test alert received."));
  add(B("The summary writer running, and the AI summaries and precedent notes switches as the owner has set them."));
  add(B("Data load counts and a sample check of 20 cases against the court recorded."));
  add(B("The government mail relay checked with a real sign-in."));
  add(B("The pilot department’s mapping entered and the owner’s browser checks completed."));
  add(B("The independent security audit completed and its findings closed."));
}

function s12() {
  add(H1("12. Quality assurance"));
  add(H2("12.1 How changes are made"));
  add(P("Every change starts as a written design that the owner approves before any building begins. It is then built, tested, reviewed against the project’s rules and the database standard, documented in the decisions log, and merged only when every check passes. A failing test always stops a merge."));
  add(H2("12.2 Automated testing"));
  add(table(["Suite", "Size (13 December 2026)", "Covers"], [
    ["Application server", "About 5,400 tests", "Services, interfaces, visibility, audit records, migrations up and down, court gateway behaviour with a scripted court"],
    ["Portal", "About 3,100 tests", "Screens, dialogs, wording rules, accessibility of controls"],
    ["Layout check", "About 250 screens and states at four widths", "Browser checks of every screen and its main states at 375, 768, 1024 and 1280 pixels"],
    ["Page check", "Every page", "Each portal page answers after a deployment"],
  ], [2400, 2400, CW - 4800], { boldFirst: true }));
  add(P("Tests never call the court; the court’s behaviour is simulated from recorded, decrypted samples. Each test run uses its own temporary database."));
  add(H2("12.3 Continuous integration"));
  add(P("Every change pushed to the source repository runs the policy checks, the secret scan, the application and portal test suites and a container build. Database upgrades are applied only after these checks pass."));
  add(H2("12.4 Reference of the ASLMS interface"));
  add(P("The portal talks to the application server through ASLMS’s own interface of 275 operations. Their reference is written once, beside the code, and published in three forms in the repository: a machine-readable description (docs/api/openapi.json), a page that opens in any browser without a network (docs/api/ASLMS_API_Reference.html) and a Word copy (docs/ASLMS_API_Reference.docx). Each operation states who may use it, whether it calls the court, its errors and an example."));
  add(B("A new or changed operation must have its entry; the tests refuse a gap."));
  add(B("The interactive interface page of the server is available in development only, never in production."));
  add(B("The three copies are regenerated by one command (backend/tools/export_openapi.py), described in docs/api/README.md."));
}

function s13() {
  add(H1("13. Status, variations from the plan and planned enhancements"));
  add(H2("13.1 Status"));
  add(P("The core and workflow functions of the plan are built and running in development, with the historical load of court data from 1 January 2025 complete for cause lists and case records, and continuing for order documents. Deployment arrangements (proxy, backups, monitoring, connection pooling, continuous integration) are built and await the pilot checks."));
  add(P("On 9 December 2026 the cause lists of all 708 days in the collection period (from 1 January 2025) had been fetched; 86,626 cases had been found, 86,593 of them with their full court records; and 346,392 of 407,346 court orders (about 85 per cent) had been stored, with none failed and 11 not available at the court. Collection runs at about 280 High Court calls an hour, sharing the allowance with the daily cycle and the nightly refresh; at that pace every order is expected to be stored around 18 December 2026."));
  add(P("The District Court reference lists were loaded on 9 December 2026: 206 District Court establishments in 34 districts (the court’s state list read, Assam (18) kept) and 13,171 case types; the case types of the three outlying High Court benches added 655 more. Entering cases for every court (section 4.18) is built and deployed, screens included: the look-up at the High Court and at the district courts, the re-check and the link to a court record found later. Enter From a Sheet is in service since 15 December 2026 (database version 0047)."));
  add(P("Case research is in service through AI summaries (switched on 18 December 2026; the follow-ups of rows 326 and 327 deployed on 19 December 2026 and of row 329 on 21 December 2026), Similar Cases and Find Cases Like This (17 December 2026). Precedent notes are built and deployed (15 and 18 December 2026, database version 0048) and switched off until the owner’s check of the local model."));
  add(H2("13.2 Variations from the approved plan"));
  add(table(["Plan", "As built", "Reason"], [
    ["Migrate the data collected by the earlier system", "The database starts empty and is filled only from the official court interface, user actions and discovery", "Every record traceable to the official source; no inherited errors"],
    ["Search the database first, then the court automatically", "The person chooses to search the court; held cases are answered locally", "Court calls stay deliberate and within the hourly allowance"],
    ["Next dates read by SourceTrace", "Read by fixed rules and shown directly; a person enters a date only where the court gave none; SourceTrace to assist when connected", "SourceTrace API documentation awaited"],
    ["Court orders read by SourceTrace", "Read into their parts by fixed rules inside ASLMS, with no AI and no external call (section 6.5)", "Owner’s case research plan of 12 Nov 2026: local first; SourceTrace API documentation awaited"],
    ["A research index of court orders through SourceTrace", "The meaning search is built inside ASLMS: a small embedding model on the same local model service turns passages into vectors kept in the ASLMS database, searched together with the word search; SourceTrace may take this over when connected", "Owner’s case research plan of 12 Nov 2026 (local first); approved with the design on 23 Nov 2026"],
    ["Similar cases and summaries through SourceTrace", "Similar cases from case vectors in the ASLMS database, and AI summaries written by the local model, each checked against the record it cites (in service since 18 December 2026)", "Same plan; design approved 26 Nov 2026"],
    ["Precedent notes through SourceTrace", "Written by the local model inside ASLMS, each sentence checked and cited, private to the officer; switched off until the owner’s check", "Owner’s case research plan of 12 Nov 2026 (local first); design approved 26 Nov 2026"],
    ["District court cases through the NAPIX District Court API (phase 3)", "Every court and forum is in one list; any case, before any court, can be entered by hand and is looked up first in ASLMS and then, where the court publishes it, through NAPIX; District Court reference lists are loaded weekly", "Owner’s change of plan of 5 Dec 2026: departments also litigate before the Supreme Court and tribunals that NAPIX does not cover"],
    ["Uploads of PDF, Word and images only", "The Excel sheet of Enter From a Sheet is accepted as well: virus-scanned, read in memory and never stored (section 9.4)", "Owner’s decision of 5 Dec 2026: departments keep their case registers in Excel"],
    ["Requests between offices", "Sending the file with a pending action and a due date", "One simpler mechanism covering the same need"],
    ["SMS for high-priority alerts", "In-app and e-mail; SMS refused until a gateway is provided", "No SMS gateway available yet"],
    ["One-time password at sign-in", "Six-digit code by e-mail at every sign-in", "Uses the government mail relay"],
    ["Case Assistant in phase 3", "Screens and rules built; preview mode until SourceTrace is connected", "Built early so the connector is the only remaining step"],
    ["All AI through SourceTrace", "Case Assistant answers written by a local model (Ollama) on Government servers until SourceTrace is connected; no cloud AI", "SourceTrace not yet available; owner’s decision of 27 Oct 2026"],
    ["Case Assistant answers by the AI", "Six quick facts on a case (next hearing, parties, advocates, status, last order date, bench) are answered from the court record held for the case, without the AI, with the same reference", "Owner, 28 Oct 2026: crisp answers to specific questions"],
    ["Notes and internal documents never sent to the AI", "Unchanged for SourceTrace. By default the local model reads court information only; it reads one case’s internal records (never drafts) only after the officer presses Include This Case’s Internal Records in that case’s Assistant tab (recorded in the audit log), and only what the officer may open. The Assistant page’s My Work tab answers questions about the officer’s own pending actions, hearings, alerts and new orders, and the cases the officer or the department claimed and the cases waiting to be claimed, from the existing lists, never from note text; the count and list are written by ASLMS from the lists, the local model only chooses which list", "Owner’s decision of 27 Oct 2026: officers work on their own case’s notes"],
  ], [2800, 3638, 3200]));
  add(H2("13.3 Planned enhancements"));
  add(table(["Enhancement", "Description"], [
    ["Session time-out", "Sign-out after 30 minutes without activity, with a two-minute warning, and a 12-hour limit on any session, enforced on the server, with an audit record for every session end (in service)"],
    ["Next hearing highlighted", "One date badge for the next hearing on the case page, case lists and dashboards, coloured by how soon: today and tomorrow, within a week, later, passed, none (in service)"],
    ["Case Assistant with a local model", "The approved local-model alternative described in section 6.4, including questions about the officer’s own work from the Assistant page (My Work), in service; the owner’s live check of My Work is pending"],
    ["Data collection console", "Overview, Collect Now with requests carried out at once, Automatic Collection, and Problems and Fixes (in service)"],
    ["Update from the court", "Update a case and fetch its missing orders at once from the case page, the claim window and the inbox, at the top priority with live progress, behind a function held by the Super Administrator by default; stored orders never fetched again; audited"],
    ["Search and sort in lists", "First round in service: search and sort on the Department Mapping lists; Recommended From Cause Lists reading every unmapped counsel code in pages of 100; Search Words on the case lists. Searches and sorts run on the server and never widen what a person may see. Still to come (rounds 2 to 4): search and sort in the remaining lists"],
    ["Case Assistant polish", "Enter sends a question; six quick facts such as the next date and the parties answered from the court record; the sources of an answer shown in a dialog when a reference is clicked; fewer repeated answers (in service)"],
    ["Next hearing from the latest court order", "The next hearing shown directly from the latest court order: dates given by the court shown without confirmation and not editable by anyone; a Report Wrong Next Date function and a Correct Misread Next Date function; periods such as “list after three weeks” shown as an approximate date counted from the order (in service)"],
    ["Close Case", "A department closes a claimed case once the court has disposed of it, with a required remark kept as a permanent note and an audit record; closing ends the file’s movement. A case reopens by itself when the court record shows it active again, and the Super Administrator, department head and department administrator can reopen it with a reason; every reopening raises an alert"],
    ["Sign-in with an authenticator app", "An optional second way to sign in, for every login including the Super Administrator: a code from any standard authenticator app on the person’s phone (time-based codes, RFC 6238) in place of the e-mailed code. Once switched on it is always used; one recovery code is shown on screen and replaced after use; a lost phone is reset only by the Super Administrator on a ticket. SMS is provided for only as a later option, switched off, with no charges"],
    ["State Insights", "An Insights page under Oversight: the State’s or a department’s cases counted by kind, age, next hearing, subject, department (claimed, recommended and named, never added together) and post named, every chart narrowing the others, an accountability section and the case list with audited Excel and PDF export. The readings, counts and export, the page with Insights Groups and Names in Cause Titles, and the recommendation signal from the cause title are all in service"],
    ["Case research", "In service: court orders read into their parts, the meaning search with sentence checks, similar cases and AI summaries (section 6.5). Precedent notes are built and switched off until the owner’s check. Still to come: an opened passage for Find Cases Like This and the case numbers shown with the chosen cases (follow-ups of the reviews), and SourceTrace taking any of these over once connected"],
    ["SourceTrace connector", "The real connection for the Case Assistant and the ingestion of court orders and filings, when the API documentation is received"],
    ["Portal framework upgrade", "The web framework kept at its latest security release, Next.js 16.4.6 (in service)"],
    ["General requests", "Any officer raises a request to the Department Administrator, who resolves it or forwards it to the Super Administrator, on a track the requester sees (section 4.17, in service)"],
    ["Home page", "One public home page with the sign-in card on it (section 4.16, in service)"],
    ["Text recognition of scanned orders", "Reading scanned orders through SourceTrace"],
    ["Cases before every court", "Built (section 4.18 and Annexure F): entering a case for any court with its look-up, the re-check and the link to the court record, the case chain, and the Courts and Forums screen are in service, Enter From a Sheet since 15 December 2026. Still to come: a Court and Forum filter for the reports (backlog row 311) and the follow-ups of the reviews"],
    ["SMS", "High-priority alerts by SMS when a gateway is provided"],
  ], [3000, CW - 3000], { boldFirst: true }));
}

function annexA() {
  add(H1("Annexure A. Scheduled jobs"));
  add(table(["When (IST)", "Job", "What happens", "Calls the court"], [
    ["06:00 daily", "Court masters", "Refresh states, districts, benches, case types and acts", "Yes"],
    ["Sunday 04:45", "District Court masters", "Refresh the District Court state list, districts, court complexes, establishments and each establishment’s case types, only while the District Court allowance has room; and the case types of the outlying High Court benches (GAHC02 to GAHC04)", "Yes (District Court allowance; the High Court benches’ case types against the High Court allowance; the worker fetches)"],
    ["06:30 and 18:30 daily", "Cause lists", "Lists for yesterday, today and tomorrow; read each list document", "Yes"],
    ["18:30 (and 06:30 for today)", "Cause list re-check", "Ask again for lists held for today and tomorrow; keep a changed list as a new version", "Yes"],
    ["20:00 daily", "Status refresh", "Current status of every case not disposed, 250 per call; District Court cases through the District Court client", "Yes"],
    ["Every 5 minutes", "Order text", "Read the text of new orders and uploads", "No"],
    ["Every 5 minutes", "Next dates", "Read listing directions in order text", "No"],
    ["Every 5 minutes", "Order reading", "Read new court orders into their parts (header, body, outcome, directions, acts) by fixed rules; once a day from 01:30, look for changed documents and texts", "No"],
    ["Every 5 minutes", "Research index", "Cut new and changed order readings and case records into passages and case sheets, and turn them into vectors through the local model", "No (local model only)"],
    ["01:45 daily", "Research index check", "Find passages whose text has changed or gone, and the passages and case vectors still to be built", "No"],
    ["Every 5 minutes", "Alerts", "Turn new events into alerts", "No"],
    ["05:40 daily", "Re-checks of cases entered by hand", "Queue the re-checks due today, oldest first, within a daily number for each court family (section 4.18)", "No (the worker makes one court search each, in its family’s allowance)"],
    ["07:30 daily", "Enter What Happened", "Alert the holder of a case entered by hand whose hearing date passed with nothing recorded; close reminders no longer due", "No"],
    ["03:50 daily", "Sheets not applied", "Close a sheet of cases not applied within 7 days", "No"],
    ["Hourly at :10", "Date alerts", "Hearing reminders, due and overdue actions", "No"],
    ["Every 2 minutes", "E-mail", "Send alert e-mails", "No"],
    ["08:00 daily", "Digest", "Each person’s daily summary e-mail", "No"],
    ["Every 5 minutes", "Sessions", "End sessions idle for 30 minutes or older than 12 hours, with an audit record", "No"],
    ["05:20 daily", "General requests", "Close resolved requests not reopened within 14 days; alert the Head of Department about a request open for 30 days (moves nothing)", "No"],
    ["Every 2 minutes", "Search results", "Store the cases of large advocate searches in the background", "No"],
    ["Every 5 minutes", "SourceTrace ingestion", "Send new court orders and filings to SourceTrace; sends nothing until the real connector exists", "No"],
    ["Continuous", "Summary writer", "A separate service writing one AI summary at a time beside the court work, giving way to Case Assistant questions and to a precedent note; idle while summaries are switched off", "No (local model only)"],
    ["Continuous (in the application server)", "Precedent note runner", "Writes the precedent notes asked for, one at a time, giving way to Case Assistant questions; idle while precedent notes are switched off", "No (local model only)"],
    ["Every 15 minutes", "Rescore", "Recalculate recommendations after mapping or scoring changes", "No"],
    ["Every 10 minutes", "Insights readings", "Read again, by fixed rules, the cases changed since their last reading and follow mapping changes", "No"],
    ["04:45 daily", "Insights rebuild", "Read every case again for the Insights page", "No"],
    ["21:30 daily", "Hearing business", "End the asks of hearings older than 14 days with nothing recorded; find the new hearings the court’s own record names and queue the Show Business asks due today (days 1, 3, 7 and 14 after each hearing), oldest first, up to a nightly number", "No (the worker makes one Show Business call each, in its family’s allowance)"],
    ["22:00 daily", "Case refresh", "Full records of cases heard recently whose order has not arrived (3, 7, 14, 30 days after the hearing), then of every case not disposed last refreshed 7 days ago, claimed cases first; District Court cases under their own daily number", "Yes (the worker fetches overnight)"],
    ["02:30 daily", "Disposed cases", "Monthly refresh of cases disposed within a year, up to 1,000 a night", "Yes"],
    ["03:00 daily", "Duplicates", "Find and merge duplicate case records", "No"],
    ["03:45 daily", "Call log purge", "Remove call-log rows older than two years", "No"],
    ["04:15 daily", "Days not asked for", "Queue past days whose cause list no collection has asked for: the last 7 days with the daily lists, older days with the historical load", "No (the worker fetches them)"],
    ["Saturday 02:00", "Discovery", "Search the court by departments’ registered names", "Yes"],
    ["Sunday 02:00", "First fetches and missing orders", "Full record of every case never fully fetched; try again the order documents the court had not published", "Yes"],
    ["00:30, 06:30, 12:30, 18:30", "Backups", "Database dump and document store copy", "No"],
    ["Sunday 04:30", "Restore check", "Restore the latest backup into a scratch database and compare", "No"],
  ], [2200, 1800, 4238, 1400]));
}

function annexB() {
  add(H1("Annexure B. Functions"));
  add(P("The " + ref.functions.length + " functions that can be granted to user types and to individual people. The Super Administrator holds all of them."));
  const area = { access: "Access", admin: "Administration", alerts: "Alerts", assistant: "Case Assistant", audit: "Audit", cases: "Cases", custody: "File movement", dashboard: "Dashboard", documents: "Documents", insights: "Insights", next_dates: "Next dates", notes: "Notes", offices: "Offices", reports: "Reports", requests: "General requests", stages: "Stages", users: "Users" };
  add(table(["Area", "Function", "What it allows"], ref.functions.map((f) => [area[f.module] || f.module, f.label, f.description]), [1800, 2800, CW - 4600]));
}

function annexC() {
  add(H1("Annexure C. Court APIs"));
  add(table(["NAPIX API", "Used for", "When"], [
    ["Overview", "Connectivity check", "System health"],
    ["State, District and Bench masters", "Reference lists", "Daily at 06:00"],
    ["Case Type and Act masters", "Reference lists", "Daily at 06:00"],
    ["Cause List Bench", "Benches sitting on a date", "Daily, evening and morning"],
    ["Cause List Details", "The lists each bench published", "Daily, per bench"],
    ["Show Cause List", "The official list document, read entry by entry", "Daily, per list"],
    ["Search by CNR", "The full case record", "When first seen, at least weekly, after a hearing, on change, on request"],
    ["Current Status", "Next date, status and bench, 250 cases per call", "Daily at 20:00"],
    ["Show Order", "The order or judgment document", "When a new order appears"],
    ["Show Business", "What happened at each new hearing", "Daily at 21:30, and the system health test"],
    ["Search by Case Number", "Finding a case by type, number and year", "On a person’s search"],
    ["Search by Filing Number", "Finding a case by filing number", "On a person’s search"],
    ["Search by Party Name", "Finding cases by party name, one year per call", "On a person’s search; weekly discovery"],
    ["Search by Advocate Name", "Finding cases by advocate, one year per call", "On a person’s search"],
  ], [3000, 3838, 2800], { boldFirst: true }));
  add(P("The access token is obtained from the gateway’s token service. Seventeen High Court APIs in all are monitored on the system health screen."));
  add(P("District Court APIs, through the same gateway and token, counted against the separate District Court allowance:"));
  add(table(["NAPIX District Court API", "Used for", "When"], [
    ["Overview", "Connectivity check (counted against the District Court allowance)", "System health"],
    ["State, District, Court Complex and Court List", "Reference lists of the District Court establishments of Assam", "Weekly, Sunday 04:45"],
    ["Case Type Master", "Each establishment’s case types", "Weekly, Sunday 04:45"],
    ["Search by Case Number, Search by Filing Number, Search by CNR", "Finding a District Court case entered by hand", "When an officer checks the court record; at each re-check; the look-ups of a sheet of cases"],
    ["Search by CNR, Current Status, Show Order", "The record, status and orders of a District Court case ASLMS holds with its CNR", "After This Is Our Case; status daily at 20:00; the nightly refresh; new orders"],
    ["Show Business", "What happened at each new hearing of a District Court case ASLMS holds with its CNR", "Daily at 21:30, and the system health test"],
  ], [3000, 3838, 2800], { boldFirst: true }));
}

function annexD() {
  add(H1("Annexure D. Glossary"));
  add(table(["Term", "Meaning"], [
    ["ASLMS", "Assam State Litigation Management System"],
    ["NAPIX", "The National API Exchange through which eCourts publishes court data; ASLMS reads Gauhati High Court data through it"],
    ["CNR", "Case Number Record: the court’s unique 16-character case identifier"],
    ["Provisional case", "A case known only by its number, from a cause-list line, whose CNR the court has not yet confirmed"],
    ["Full court record", "The complete case data from Search by CNR: parties, advocates, acts, hearings, orders and more"],
    ["Cause list", "The court’s daily list of cases to be heard, per bench"],
    ["Recommendation", "The system’s suggestion, with a score, that a case belongs to a department"],
    ["Claim", "A department taking ownership of a case; only a person can do this"],
    ["Primary owner, watcher", "The department that owns a case, and other departments following it"],
    ["Assign", "Choosing the responsible unit and dealing officer for a claimed case inside the department"],
    ["File, custody", "Who currently holds the case to act on it"],
    ["Membership", "A person’s place in one office, with a designation and user type"],
    ["Function", "A single permission, such as “Claim Cases” or “Search the High Court”"],
    ["Counsel code", "The standing counsel code printed on a cause list, for example “SC, EDU”"],
    ["SourceTrace", "The Government’s in-house AI (retrieval-augmented generation) service for the Case Assistant"],
    ["Preview mode", "The Case Assistant’s development stand-in: text search over stored court records, with no AI; refused in production"],
    ["Ollama", "The software that serves the Case Assistant’s local AI model on the ASLMS host or a Government server, used until SourceTrace is connected"],
    ["Order reading", "ASLMS reading a stored court order into its parts and facts by fixed rules, with no AI, keeping the page and place of each part in the order’s text"],
    ["Hourly allowance", "The number of court calls ASLMS may make per hour: about 1,000 High Court calls, and separately 1,000 District Court calls"],
    ["Court family", "The High Court APIs or the District Court APIs of NAPIX; each family has its own hourly allowance"],
    ["Forum", "A court or tribunal that NAPIX does not cover, such as the Supreme Court or a tribunal, kept in ASLMS’s list of courts by the Super Administrator"],
    ["Manual Entry", "A case entered by hand whose record the court has not confirmed; it has the full workflow, and a typed CNR is never stored as the court’s CNR"],
    ["Entry Record", "The record of a case entered by hand: the values as entered and every version since (corrections, hearing updates, the link to the court record)"],
    ["Re-check", "ASLMS searching the court again for a case entered by hand: daily for 30 days, then weekly, for the High Court seats and the Assam district courts only"],
    ["Court Record Found", "The notice and alert that a court record may be a case entered by hand; the holder answers This Is Our Case or Not Our Case"],
    ["Case Chain", "The earlier and later stages of the same dispute, linked by officers: district court, High Court, Supreme Court"],
    ["Establishment", "One District Court as NAPIX lists it, with its own code (for example ASKM01), grouped by district and court complex"],
    ["Sheet of cases", "The Excel workbook of Enter From a Sheet: checked, looked up at the court, then applied; never stored"],
    ["General request", "A request from an officer to the Department Administrator or the Super Administrator, such as a new user or a correction, with a track the requester sees"],
    ["Meaning search", "Finding passages by what they mean rather than by their exact words, used together with the word search"],
    ["Passage (chunk)", "One part of an order, such as the reasoning, or a few paragraphs of it, cut by the order reading’s structure and searched as a unit"],
    ["Case sheet", "A short text of a case’s main facts from the court record (type, year, category, acts, parties, status, latest order) searched like a passage"],
    ["Vector (embedding)", "A list of 768 numbers that a small local model gives a text, so that texts with similar meaning have similar numbers"],
    ["Rank fusion", "Merging the word-search list and the meaning-search list into one order by the place each passage has in each list"],
    ["Sentence check", "ASLMS checking each sentence of a local-model answer against the source it cites; a sentence whose quote, date, number, case number, name or outcome is not in that source is removed and the removal noted"],
    ["Case vector", "One vector for a case, from its case sheet and its substantive orders, used to find similar cases"],
    ["AI summary", "A summary of a case or of a judgment written by the local model with a reference on every sentence, checked like an answer and kept as versions"],
    ["Added source", "A source ASLMS adds to a sentence of a summary when the sentence’s quote, date, number, case number or name is found in that source and not in the ones the sentence cites"],
    ["Withheld summary", "A summary not shown because the checks removed more than half its sentences, left none cited or, for an order summary, left no sentence of what the court decided"],
    ["Precedent note", "An officer’s private note of what the courts decided on an issue, written by the local model one court order at a time, every sentence checked and cited, grouped by year and outcome"],
  ], [2600, CW - 2600], { boldFirst: true }));
}

function annexE() {
  add(H1("Annexure E. Worked example: two orders from text to answer and summary"));
  add(P("This annexure follows one order through the order reading of section 6.5. It is a masked copy of a real Gauhati High Court final order of three pages. Every personal name (parties, advocates, judges and officers) and every address is replaced by a letter or by the word MASKED, and the digits of the CNR and the case number are replaced by X. The court, the case type, the year, the dates, the act and the rule are as printed. The reading shown below was produced by the system’s own rules on the masked text, so the page and position numbers are the ones the system keeps. Sections E.8 to E.13 carry the example on through the meaning search of section 6.5: a second, illustrative order (a made-up judgment from the system’s test material) is read the same way, both orders are cut into passages, a case sheet is written, one question is put through the word list and the meaning list, and an answer is checked sentence by sentence. The passages, the two lists, the merged order and the check result were produced by the system’s own code and the local embedding model; the answer itself is illustrative, written for this example, not a model’s answer. Sections E.14 to E.16 carry the first order on into an AI case summary (section 6.5): the sources the summary writer gives the model, a scripted reply prepared for this example, and what the system’s own checks did with each sentence. The reply is not a model’s; everything done to it was done by the system’s own code (prompt version 3) in a test database holding only this masked case."));
  add(H2("E.1 The order as stored"));
  add(P("Text extraction stores the order as one text of 1,628 characters, with a form feed between pages. Its parts, in order, with the position (start to end character) the system keeps for each:"));
  add(table(["Part", "As printed (masked)", "Position"], [
    ["Header", "Page marker, CNR GAHC01XXXXXX2024, the word undefined, the court’s name, “Case No. : WP(C)/XXXX/2024”", "0 to 171"],
    ["Cause title", "PETITIONER D, D/O PARENT D, R/O MASKED, DIST. MASKED, ASSAM, VERSUS THE STATE OF ASSAM AND 2 ORS, REP. BY THE COMMISSIONER AND SECRETARY TO THE GOVT. OF ASSAM, SECONDARY EDUCATION DEPARTMENT, DISPUR, GUWAHATI-6", "172 to 379"],
    ["Advocates", "Advocate for the Petitioner : MR. ADVOCATE G; Advocate for the Respondent : SC, SEC. EDU.", "380 to 472"],
    ["Coram", "BEFORE, HONOURABLE MRS. JUSTICE JUDGE C", "474 to 512"],
    ["Heading", "ORDER", "513 to 518"],
    ["Date", "Date : 10.03.2025", "519 to 537"],
    ["Body", "Six numbered paragraphs, over pages 1 and 2", "538 to 1601"],
    ["Sign-off", "JUDGE, then the trailer Comparing Assistant", "1603 to 1628"],
  ], [1700, CW - 3400, 1700], { boldFirst: true }));
  add(H2("E.2 The clean-up and the layout"));
  add(P("The reader removes the three page markers and the word “undefined”, rejoins paragraph 2, which runs across pages 1 and 2, and drops the trailer. The layout is template (the order follows the court’s template), so the cause title, addresses and advocates are kept out of the body. On a real order the CNR and case number are compared with the case held."));
  add(H2("E.3 The clean body, its paragraphs and parts"));
  add(table(["Paragraph", "Page", "Part", "Content (masked)"], [
    ["1", "1", "Opening", "Heard learned counsel for the petitioner and the Standing Counsel, Secondary Education Department."],
    ["2", "1 to 2", "Facts", "The petitioner was appointed as an Assistant Teacher; her salary from April, 2023 has not been released; a representation dated 12.08.2024 remains undisposed of."],
    ["3", "2", "Facts", "The petition is filed under Article 226 of the Constitution of India for release of the salary under Rule 3 of the Assam Secondary Education (Provincialised) Service Rules, 2004."],
    ["4", "2", "Reasoning", "The respondent No. 2 is directed to consider and dispose of the representation by a reasoned order within 30 (thirty) days from the date of this order."],
    ["5", "2", "Reasoning", "The respondents shall file an affidavit in the meantime, if so advised."],
    ["6", "2", "Conclusion", "With the above direction, the writ petition stands disposed of."],
  ], [1100, 900, 1500, CW - 3500]));
  add(H2("E.4 The tags"));
  add(table(["Tag", "Value", "Why"], [
    ["Form", "Final order", "An outcome of the main matter is read (the court disposed of the petition)"],
    ["Registrar order", "No", "The coram is a judge"],
    ["Procedural", "No", "The order decides the petition and gives a direction with a time limit"],
  ], [2200, 2200, CW - 4400], { boldFirst: true }));
  add(H2("E.5 The facts, each with its page and position"));
  add(table(["Fact", "Value", "Page", "Position"], [
    ["Outcome", "Disposed of (paragraph 6: “the writ petition stands disposed of”)", "2", "1514 to 1584"],
    ["Direction 1", "Kind: compliance. To the respondent No. 2: consider and dispose of the representation by a reasoned order within 30 days from the date of the order; due on 9 April 2025 (10 March 2025 plus 30 days)", "2", "1203 to 1434"],
    ["Direction 2", "Kind: procedural. The respondents shall file an affidavit in the meantime; no time limit", "2", "1435 to 1513"],
    ["Act cited 1", "Constitution of India, Article 226", "2", "1022 to 1062"],
    ["Act cited 2", "Assam Secondary Education (Provincialised) Service Rules, 2004, Rule 3", "2", "1125 to 1201"],
    ["Judgments cited", "None in this order. In a judgment, a citation such as “(2006) 4 SCC 1” is listed with its reporter, year and page", "", ""],
  ], [1700, CW - 4600, 700, 2200], { boldFirst: true }));
  add(P("Every position above is a place in the stored text: the characters from the start to the end position, counted from zero, are exactly the passage shown."));
  add(H2("E.6 What the Order Says on the case page"));
  add(P("The Orders tab shows this order with the label Final Order and the cleaned body of six paragraphs without the cause title. Above the body it shows the outcome (Disposed Of), the direction with its time limit and Due By date, the act and rule cited, and the parts Facts, Reasoning and Conclusion, each a link that opens the stored PDF on that part’s first page (page 1 for Facts, page 2 for Reasoning and Conclusion). A sentence naming the next date, if the order had one, would be marked in the body."));
  add(H2("E.7 The chain of evidence"));
  add(table(["Link", "What is kept"], [
    ["Reading", "The parts, tags and facts above, with the version of the rules (version 2 here) and the fingerprint of the exact text read"],
    ["Order", "The order record of the case, which holds the court’s answer verbatim"],
    ["Stored PDF", "The order’s PDF and its SHA-256 fingerprint, shown shortened, for example 656d2fcd5851 for the masked text of this example; in the system the PDF’s own fingerprint is kept beside the text’s"],
    ["Court answer", "The verbatim Show Order answer, kept in the answers store"],
    ["Case", "The case’s CNR, which ties the order to its case and to the full court record held for it"],
  ], [2200, CW - 2200], { boldFirst: true }));
  add(P("If the PDF or its text later changes, the order is read again, the old reading is marked replaced and kept, and nothing built on the old reading is cited as if it were current."));
  add(H2("E.8 A second order: an illustrative judgment"));
  add(P("The second order is an illustrative judgment, made up for the system’s tests and not a real order: a writ appeal (WA/XXX/2023) of the State against a single judge’s direction to release arrears of revised pay, pronounced on 25.03.2025 by a bench of two judges, Judge D and Judge E. Its names, the cited reports and the “Assam Services (Pay) Act, 2017” are made up for the example. The same rules read it as a judgment, outcome partly allowed, with nine paragraphs in seven parts:"));
  add(table(["Paragraphs", "Page", "Part", "Content (illustrative)"], [
    ["1", "2", "Opening", "Heard the Standing Counsel for the appellants and counsel for the respondent."],
    ["2", "2", "Facts", "The respondent, appointed in 2009, was denied the revised pay under the Assam Services (Pay) Act, 2017."],
    ["3", "2", "Petitioner’s submissions", "The appellants say the single judge directed the arrears without weighing the financial implications."],
    ["4", "2", "Respondent’s submissions", "The respondent says the claim is covered by earlier decisions."],
    ["5", "3", "Issues", "Whether the respondent is entitled to the revised pay from the date of appointment."],
    ["6 to 7", "3", "Reasoning", "The single judge rightly appreciated the facts; the benefit cannot be denied on the ground of financial burden alone."],
    ["8 to 9", "3", "Conclusion", "The appeal is partly allowed; arrears to be released within three months; no order as to costs."],
  ], [1300, 900, 2200, CW - 4400]));
  add(H2("E.9 The passages"));
  add(P("Each order is cut into passages along its parts: a passage is a run of whole paragraphs inside one part, closed once it reaches about 1,000 characters or at the end of the part, so it never runs from one part into the next. Only a single paragraph longer than the embedding model can take (5,120 characters) is split, at a sentence end. Every part of these two short orders is under 1,000 characters, so each part is one passage. A passage keeps the paragraphs and pages it covers and its position in the order’s clean body (from the start to the end character, counted from zero), so the passage view can show and highlight exactly that text. Before it is turned into a vector, each passage is preceded by a context line such as “Final Order · Reasoning · paragraphs 4 to 5”."));
  add(table(["Passage", "Order", "Part", "Paragraphs", "Page", "Position"], [
    ["A1", "Final order", "Opening", "1", "1", "0 to 145"],
    ["A2", "Final order", "Facts", "2 to 3", "1 to 2", "147 to 638"],
    ["A3", "Final order", "Reasoning", "4 to 5", "2", "640 to 943"],
    ["A4", "Final order", "Conclusion", "6", "2", "945 to 1011"],
    ["B1", "Judgment", "Opening", "1", "2", "0 to 124"],
    ["B2", "Judgment", "Facts", "2", "2", "126 to 347"],
    ["B3", "Judgment", "Petitioner’s submissions", "3", "2", "349 to 587"],
    ["B4", "Judgment", "Respondent’s submissions", "4", "2", "589 to 746"],
    ["B5", "Judgment", "Issues", "5", "3", "748 to 884"],
    ["B6", "Judgment", "Reasoning", "6 to 7", "3", "886 to 1309"],
    ["B7", "Judgment", "Conclusion", "8 to 9", "3", "1311 to 1584"],
  ], [1100, 1500, 2400, 1400, 1100, CW - 7500], { boldFirst: true }));
  add(H2("E.10 The case sheet"));
  add(P("Each case also has a case sheet, written by ASLMS from the court record it holds, searched like a passage. The case sheet of the first order’s case, with masked names:"));
  add(callout("Case sheet (masked)", [
    "Case details · WP(C) · 2024 · Gauhati High Court",
    "Category: SERVICE MATTER / SALARY",
    "Acts: Constitution of India, Article 226",
    "Petitioners: PETITIONER D",
    "Respondents: THE STATE OF ASSAM; THE COMMISSIONER AND SECRETARY, SECONDARY EDUCATION DEPARTMENT; RESPONDENT NO. 3",
    "Status: Disposed (Disposed Of)",
    "Order: Writ petition disposed of with a direction.",
    "Hearings: Notice issued. | Disposed of with a direction.",
  ]));
  add(H2("E.11 One question through the two lists"));
  add(P("The question is “reasoned order on the representation”. The word search finds only passages that contain every word of the question, in any form, so it lists only A3. The meaning search compares the question’s vector with the vector of every passage and of the case sheet, and lists all twelve by closeness (1 is identical in meaning). The two lists are merged by rank fusion: each list adds 1 ÷ (60 + the passage’s place in that list), and passages of a final order or judgment count 1.2 times. In the system each list takes up to 100 candidates from every order the person may open."));
  add(table(["Passage", "Place in the word list", "Closeness in the meaning list (place)", "Merged score", "Weighted score"], [
    ["A3", "1", "0.492 (1)", "0.03279", "0.03934"],
    ["B6", "–", "0.308 (2)", "0.01613", "0.01935"],
    ["B4", "–", "0.302 (3)", "0.01587", "0.01905"],
    ["A1", "–", "0.300 (4)", "0.01562", "0.01875"],
    ["A2", "–", "0.298 (5)", "0.01538", "0.01846"],
    ["A4", "–", "0.286 (6)", "0.01515", "0.01818"],
    ["B1", "–", "0.286 (7)", "0.01493", "0.01791"],
    ["B2", "–", "0.272 (8)", "0.01471", "0.01765"],
    ["B5", "–", "0.269 (9)", "0.01449", "0.01739"],
    ["B7", "–", "0.266 (10)", "0.01429", "0.01714"],
    ["B3", "–", "0.233 (11)", "0.01408", "0.01690"],
    ["Case sheet", "–", "0.217 (12)", "0.01389", "0.01389"],
  ], [1400, 1800, 2600, 1800, CW - 7600], { boldFirst: true }));
  add(P("A3, the paragraph with the direction to dispose of the representation by a reasoned order, is first in both lists. The meaning search also brings up the judgment’s reasoning (B6) although it does not contain the words of the question, so the word search alone would have missed it."));
  add(H2("E.12 The sources given to the model"));
  add(P("At most two passages are taken from any one order and at most six in all. Each source is given to the model with its label, and the model may cite only these labels:"));
  add(table(["Source", "Passage", "Label"], [
    ["S1", "A3", "Order dated 10.03.2025 · WP(C)/XXXX/2024 · SERVICE MATTER: SALARY · Hon’ble Mrs. Justice Judge C · Final Order · Reasoning · paragraphs 4 to 5 · page 2"],
    ["S2", "B6", "Judgment dated 25.03.2025 · WA/XXX/2023 · SERVICE MATTER: PAY · Hon’ble Judge D · Judgment · Reasoning · paragraphs 6 to 7 · page 3"],
    ["S3", "B4", "The judgment’s Respondent’s submissions, paragraph 4, page 2"],
    ["S4", "A1", "The final order’s Opening, paragraph 1, page 1"],
  ], [1000, 1100, CW - 2100], { boldFirst: true }));
  add(P("A2 is left out although its score is higher than B1’s, because the final order already has two sources. Each passage given to the model is widened to its whole part, up to 4,000 characters, so the model reads the sentence in its setting."));
  add(H2("E.13 An answer and its sentence check"));
  add(P("Suppose the model writes this answer of four sentences (illustrative). ASLMS then checks every sentence against the source it cites, with the system’s own checks:"));
  add(table(["Sentence (illustrative)", "Cites", "Check"], [
    ["The respondent No. 2 was directed to consider and dispose of the petitioner’s representation by passing a reasoned order within 30 days.", "S1", "Kept: 30 days and the respondent No. 2 are in S1"],
    ["The direction is in the order dated 10.03.2025 in WP(C)/XXXX/2024.", "S1", "Kept: the date and the case number are in S1’s label"],
    ["The respondents were allowed to file an affidavit within 60 days.", "S1", "Removed: the number 60 is not in S1 (the order sets no time for the affidavit)"],
    ["In another case, the court held that the appellants cannot deny the benefit to the respondent on the ground of financial burden alone.", "S2", "Kept: the words are in S2"],
  ], [CW - 4800, 900, 3900]));
  add(P("The check found four sentences, kept three and removed one for a number not found. The person sees the three kept sentences, each with its reference, and at the end the note: “Removed by ASLMS: 1 sentence whose quotes, dates, numbers, case numbers, names or outcomes were not found in the records they cite.” Had the first sentence failed, or more than half, or had no sentence cited a source, the whole answer would have been withheld: the person sees the line that nothing reliable was found, with the sources listed to read. The check’s counts are recorded with the answer, and the passages, their positions and the fingerprints of section E.7 tie every kept sentence back to the stored order and the court’s answer."));
  add(H2("E.14 The sources given to the summary writer"));
  add(P("For a case summary the summary writer gives the model the case’s stable court details first, then the parts of its orders as read by the rules, each with its label. The disposed case of the first order has one order, so the model is given four sources:"));
  add(table(["Source", "Label", "What it holds"], [
    ["S1", "Case Details (Court Record), WP(C)/XXXX/2024", "Case number, case type WP(C), year 2024, Gauhati High Court, Principal Seat at Guwahati; category SERVICE MATTER / SALARY; petitioner PETITIONER D; respondents THE STATE OF ASSAM AND 2 ORS; status Disposed, disposed on 10.03.2025, disposal DISPOSED OF"],
    ["S2", "Order dated 10.03.2025 · WP(C)/XXXX/2024 · SERVICE MATTER: SALARY · Final Order · Facts · paragraphs 2 to 3 · pages 1 to 2", "Paragraphs 2 and 3 of section E.3"],
    ["S3", "Order dated 10.03.2025 · WP(C)/XXXX/2024 · SERVICE MATTER: SALARY · Final Order · Reasoning · paragraphs 4 to 5 · page 2", "Paragraphs 4 and 5"],
    ["S4", "Order dated 10.03.2025 · WP(C)/XXXX/2024 · SERVICE MATTER: SALARY · Final Order · Conclusion · paragraph 6 · page 2", "Paragraph 6"],
  ], [900, 4000, CW - 4900], { boldFirst: true }));
  add(P("The next hearing, the bench, the advocates and the CNR are never given. The model must reply with four parts, about, history, position and directions, each a list of sentences, and each sentence an object with its text and the labels of the sources it rests on."));
  add(H2("E.15 A scripted reply and what the checks did"));
  add(P("The reply below was prepared for this example (it is not a model’s reply). It holds one deliberately wrong date and one sentence that lists only the Case Details although its rule and year are printed in the order:"));
  add(table(["Part", "Sentence of the scripted reply", "Sources listed", "Result"], [
    ["About", "The petitioner’s representation dated 12.08.2023 for her unpaid salary remained undisposed of.", "S2", "Removed: the date 12.08.2023 is not in S2 (the order prints 12.08.2024)"],
    ["About", "She sought her salary under Rule 3 of the Assam Secondary Education (Provincialised) Service Rules, 2004.", "S1", "Kept, source added: the rule and its year are not in S1 but are in S2, so ASLMS adds S2"],
    ["History", "On 10.03.2025 the court directed the respondent No. 2 to dispose of the representation by a reasoned order within 30 (thirty) days.", "S3", "Kept: the date is in S3’s label, the respondent No. 2 and 30 (thirty) days in its text"],
    ["Position", "The writ petition stands disposed of.", "S4", "Kept"],
    ["Directions", "The respondent No. 2 is to consider and dispose of the representation within 30 (thirty) days from the date of the order.", "S3", "Kept"],
  ], [1200, CW - 6000, 1300, 3500]));
  add(P("The check found five sentences, kept four, removed one for a date and added one source to one sentence. Its counts are stored with the summary’s version: 5 sentences, 4 kept, 1 removed for a date, 1 sentence given added sources, 1 source added, not withheld."));
  add(H2("E.16 The stored summary"));
  add(callout("AI Summary: Check Against the Orders (as stored, version 1)", [
    "What the Case Is About: She sought her salary under Rule 3 of the Assam Secondary Education (Provincialised) Service Rules, 2004 [S1] [S2].",
    "What the Court Has Ordered: On 10.03.2025 the court directed the respondent No. 2 to dispose of the representation by a reasoned order within 30 (thirty) days [S3].",
    "Where It Stands: The writ petition stands disposed of [S4].",
    "Directions to the State: The respondent No. 2 is to consider and dispose of the representation within 30 (thirty) days from the date of the order [S3].",
    "[Removed by ASLMS: 1 sentence whose quotes, dates, numbers, case numbers, names or outcomes were not found in the orders they cite.]",
  ]));
  add(P("ASLMS places the source marks itself, after each kept sentence, and the added source S2 is shown like any other. The removed sentence was the summary’s first. In an Assistant answer (section E.13) a failed first sentence withholds the whole answer; a summary has no such rule (section 6.5): the sentence is removed like any other and the summary is written, with the note. A summary is withheld only when more than half its sentences are removed, when no cited sentence is left or, for an order summary, when nothing of What the Court Decided is left."));
  add(P("Each kept sentence stores the page and the place in the stored text of the order that backs it, so a click opens the order at that page with the passage shown. The direction sentence points to page 2, characters 1203 to 1434, the same place as Direction 1 in section E.5; the position sentence to characters 1514 to 1584, the outcome. With the fingerprints of section E.7, every kept sentence leads back to the stored order and the court’s answer. A list of Similar Cases is not shown here: over a test database of one masked case it would say nothing true about the collection, and a list from the real database would carry real names; section 6.5 describes how it is made."));
}

function annexF() {
  add(H1("Annexure F. The court list"));
  add(P("ASLMS keeps one list of every court and forum before which a department may have a case. Courts covered by NAPIX are read from the court’s own reference lists and kept in step automatically; every other forum is added and kept by the Super Administrator. The list decides the case-number code of each case, the case types an officer chooses from, and whether ASLMS can look a case up at the court. The number of establishments and case types changes as the court’s lists change, so only their kind is given here; the Courts and Forums screen (F.3) shows the current list."));
  add(H2("F.1 What the list holds"));
  add(table(["Group", "Courts", "Where they come from", "Case-number code", "Looked up at the court"], [
    ["Gauhati High Court", "The four seats: the Principal Seat at Guwahati (GAHC01) and the Kohima, Aizawl and Itanagar Benches (GAHC02 to GAHC04)", "The court’s bench list", "GHC for all four seats", "Yes (High Court allowance)"],
    ["District courts of Assam", "Every court establishment NAPIX lists for Assam, about two hundred across all the districts, grouped by district and court complex, including the special courts and tribunals in those lists", "The District Court reference lists (state code 18), read every Sunday at 04:45", "The establishment’s own code, for example ASKM01", "Yes (District Court allowance)"],
    ["Supreme Court of India", "One forum, code SCI", "Reference data of ASLMS", "SCI", "No"],
    ["Other courts and forums", "Other High Courts, tribunals (for example the Central Administrative Tribunal, the Assam Administrative Tribunal or the National Green Tribunal), consumer commissions and any other forum", "Added by the Super Administrator", "The code the Super Administrator gives the forum", "No"],
  ], [1800, 2700, 2000, 1600, CW - 8100], { boldFirst: true }));
  add(P("Each court has a level (High Court, District Court, Supreme Court, Tribunal, or Other Court or Forum) and a source (NAPIX High Court, NAPIX District Court or Not NAPIX). A district court always comes from NAPIX; nobody can type one. A High Court other than Gauhati is a forum of level High Court that ASLMS cannot check."));

  add(H2("F.2 Case types of each court"));
  add(table(["Court", "Its case types", "Changed by"], [
    ["Gauhati High Court seats", "The court’s case-type list for each seat: the Principal Seat’s daily at 06:00 with the other court masters, the other three seats’ every Sunday at 04:45", "The court only; shown read-only"],
    ["District court establishments", "Each establishment’s own case-type list from NAPIX, every Sunday at 04:45; an establishment whose list is not loaded yet can still be entered by CNR, and the Super Administrator can queue its list with **Load Case Types**", "The court only; shown read-only"],
    ["Supreme Court and forums", "A list for each forum, empty at first. Officers choose from it; a missing type is asked for through a general request of the kind Add a Case Type", "The Super Administrator: Add Case Type (a short name of 1 to 60 characters and an optional full name), Edit, Deactivate and Reactivate"],
  ], [2400, 4638, 2600], { boldFirst: true }));
  add(P("A forum’s case types are placed in the kinds of case of the Insights page on the existing Insights Groups screen, so its cases are counted there."));

  add(H2("F.3 The Courts and Forums screen"));
  add(P("Under Administration, **Courts and Forums** is for the holder of the Courts and Forums function (the Super Administrator alone by default)."));
  add(B("**The list** searches by name, place, district or code and filters by Level, NAPIX or Not NAPIX, and Status (Active or Inactive). Its columns are Name, Level, Case Number Code, District or Place, Source (a NAPIX badge, or Kept Here for a forum), Case Types, Cases, Status and Actions."));
  add(B("**Add Forum** asks for the name, an optional short name, the level (High Court, Supreme Court, Tribunal, or Other Court or Forum), the **Case Number Code** (2 to 10 capitals or digits, beginning with a letter, different from every office and court code) and an optional place. The code becomes part of the ASLMS number of every case of the forum, so it cannot be changed once a case uses it."));
  add(B("**Edit**, **Deactivate** and **Reactivate** a forum, each with a reason where asked. A forum with entered cases that are still Open cannot be deactivated; the screen says how many and asks for them to be closed first. No new case can be entered for an inactive forum; its cases stay."));
  add(B("**Case Types** opens the court’s list. A NAPIX court’s list is read-only and offers **Load Case Types**, which only queues the court’s case-type list for the next run; a forum’s list offers Add Case Type, Edit, Deactivate and Reactivate."));
  add(P("Every change writes an audit record. Courts are deactivated, never deleted."));

  add(H2("F.4 Case numbers and identifiers"));
  add(table(["Court", "ASLMS number of a case", "CNR"], [
    ["Gauhati High Court (any seat)", "ASLMS/GHC/CASE/2026/000280", "From the court, beginning with the seat’s code (for example GAHC01…)"],
    ["A district court establishment", "ASLMS/ASKM01/CASE/2026/000001", "From the court, beginning with the establishment’s code"],
    ["Supreme Court of India", "ASLMS/SCI/CASE/2026/000001", "None"],
    ["A forum", "ASLMS/<forum code>/CASE/2026/000001", "None"],
  ], [3000, 3400, CW - 6400], { boldFirst: true }));
  add(P("A CNR is never made up: a case entered by hand carries the CNR only once the court has confirmed it (This Is Our Case). No establishment code is ever invented: an establishment whose code is already used by an office or by another court is left out of the list and reported."));

  add(H2("F.5 How the District Court lists are kept"));
  add(B("Every Sunday at 04:45 ASLMS reads the state list, the districts of Assam, each district’s court complexes and establishments, and each establishment’s case types, only while the District Court allowance has room. The operations team can also run the same read at once."));
  add(B("A district is joined to ASLMS’s own district only when the names are the same; otherwise the court’s district name is kept as given, never guessed. An establishment the court lists under two districts stays under the first and is reported."));
  add(B("An establishment the court no longer lists in its district is made inactive; its cases stay."));
}

documentControl(); s1(); s2(); s3(); s4(); s5(); s6(); s7(); s8(); s9(); s10(); s11(); s12(); s13();
annexA(); annexB(); annexC(); annexD(); annexE(); annexF();

// ---------- document ----------
const numberingCfg = (reference, format, text) => ({ reference, levels: [{ level: 0, format, text, alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 440, hanging: 300 } } } }, { level: 1, format: LevelFormat.BULLET, text: "–", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 880, hanging: 300 } } } }] });

const footer = new Footer({ children: [new Paragraph({
  border: { top: { style: BorderStyle.SINGLE, size: 4, color: LINE, space: 6 } },
  children: [
    new TextRun({ text: "ASLMS Software Documentation · Government of Assam · For official use", size: 16, color: MUTED, font: FONT }),
    new TextRun({ text: "\tPage ", size: 16, color: MUTED, font: FONT }),
    new TextRun({ children: [PageNumber.CURRENT], size: 16, color: MUTED, font: FONT }),
  ],
  tabStops: [{ type: "right", position: CW }],
})] });

const pageProps = { page: { size: { width: PAGE_W, height: PAGE_H, orientation: PageOrientation.PORTRAIT }, margin: { top: MARGIN, bottom: MARGIN, left: MARGIN, right: MARGIN } } };

const doc = new Document({
  creator: "Government of Assam",
  title: "ASLMS Software Documentation",
  description: "Assam State Litigation Management System: product overview, requirements and design, security and operations",
  styles: {
    default: { document: { run: { font: FONT, size: 21, color: INK } } },
    paragraphStyles: [
      { id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", quickFormat: true, run: { size: 34, bold: true, color: NAVY, font: FONT }, paragraph: { spacing: { before: 0, after: 240 }, outlineLevel: 0, border: { bottom: { style: BorderStyle.SINGLE, size: 12, color: GOLD, space: 6 } } } },
      { id: "Heading2", name: "Heading 2", basedOn: "Normal", next: "Normal", quickFormat: true, run: { size: 26, bold: true, color: TEAL, font: FONT }, paragraph: { spacing: { before: 280, after: 120 }, outlineLevel: 1, keepNext: true } },
      { id: "Heading3", name: "Heading 3", basedOn: "Normal", next: "Normal", quickFormat: true, run: { size: 22, bold: true, color: NAVY, font: FONT }, paragraph: { spacing: { before: 200, after: 80 }, outlineLevel: 2, keepNext: true } },
    ],
  },
  numbering: { config: [
    numberingCfg("bullets", LevelFormat.BULLET, "•"),
    numberingCfg("steps", LevelFormat.DECIMAL, "%1."),
    numberingCfg("obj", LevelFormat.DECIMAL, "%1."),
    numberingCfg("inst", LevelFormat.DECIMAL, "%1."),
  ] },
  sections: [
    { properties: pageProps, children: cover() },
    { properties: pageProps, footers: { default: footer }, children: [...brochure(), ...C] },
  ],
});

Packer.toBuffer(doc).then((buf) => { fs.writeFileSync(process.argv[2] || "ASLMS_Software_Documentation.docx", buf); console.log("written"); });
