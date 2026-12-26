/**
 * The rules of the Title Case guard over `T` (design portal-ui-polish-2, decision 4), read by `labels.test.ts`.
 *
 * - **Label paths** must pass `isTitleCase`: `nav.**`, `tabs.**`, `crumbs.**`, `crumbPaths.**`, `audit.actionNames.**`; a last key such as
 *   `title`, `label`, `button` or ending in `Title`, `Label`, `Button`…; a parent key such as `cols`, `fields`,
 *   `badges`, `statuses`.
 * - **Sentence paths** (hints, help, placeholders, descriptions, notes, empty states, messages…) are not checked.
 * - **Everything else** is unclassified: a short string that looks like a label (6 words or fewer, no final
 *   `. ? ! :`, no `{` or `%`) must pass `isTitleCase` unless its path is listed in `SENTENCE_EXCEPTIONS` with a reason.
 * - **Functions** under label paths are called with the arguments in `LABEL_FUNCTIONS` and the result is checked.
 */

export type PathKind = "label" | "sentence" | "unclassified";

const LABEL_ROOTS = ["nav", "tabs", "crumbs", "crumbPaths"];
const LABEL_LAST = /^(title|heading|label|button|tab|badge|chip|column|col|field|section)$/;
const LABEL_SUFFIXES = ["Title", "Heading", "Label", "Button", "Tab", "Badge", "Chip", "Col", "Column", "Field", "Section"];
const LABEL_PARENTS = new Set([
  "cols",
  "columns",
  "fields",
  "buttons",
  "badges",
  "statuses",
  "tabs",
  "headings",
  "labels",
  "titles",
]);
export const SENTENCE_KEY =
  /(hint|help|placeholder|description|desc|note|notice|empty|body|message|error|confirm|intro|subtitle|tooltip|aria|explain|why|detail)/i;
const SENTENCE_START = /^(no|none|nothing)([A-Z0-9_]|$)/;

/** Label paths whose keys contain dots (design portal-names-and-labels, decision 21: the audit action names). */
const LABEL_PREFIXES = ["audit.actionNames."];

export function isLabelPath(path: string): boolean {
  if (LABEL_PREFIXES.some((p) => path.startsWith(p))) return true;
  const keys = path.split(".");
  if (LABEL_ROOTS.includes(keys[0] ?? "")) return true;
  const last = keys[keys.length - 1] ?? "";
  if (LABEL_LAST.test(last) || LABEL_SUFFIXES.some((s) => last.endsWith(s))) return true;
  return keys.length > 1 && LABEL_PARENTS.has(keys[keys.length - 2] ?? "");
}

export function isSentencePath(path: string): boolean {
  const keys = path.split(".");
  const last = keys[keys.length - 1] ?? "";
  return SENTENCE_KEY.test(last) || SENTENCE_START.test(last);
}

export function classify(path: string): PathKind {
  if (isLabelPath(path)) return "label";
  if (isSentencePath(path)) return "sentence";
  return "unclassified";
}

/** An unclassified string that reads like a label: 6 words or fewer, no final `. ? ! :`, no `{` or `%`. */
export function looksLikeLabel(text: string): boolean {
  const trimmed = text.trim();
  if (!trimmed || /[{%]/.test(trimmed) || /[.?!:]$/.test(trimmed)) return false;
  return trimmed.split(/\s+/).length <= 6;
}

/**
 * Unclassified short strings that are sentences or values, not labels (path → one-line reason). A new short string
 * must either be Title Case or declare itself here.
 */
export const SENTENCE_EXCEPTIONS: Record<string, string> = {
  // design data-collection-redesign, decision 51: the state of an order with no stored PDF, the design's words
  "case.courtUpdate.notFetchedYet": "a muted state line beside an order, in the words the design gives",
  "case.courtUpdate.notAvailable": "a muted state line beside an order, in the words the design gives",
  // design system-health-tabs, decisions 8 and 14d: a muted line under Send, and the words under the ring's figure
  "system.allowance.dc": "a muted line under the Send button, read as a sentence",
  "system.allowance.hc": "a muted line under the Send button, read as a sentence",
  "system.ringWord": "words read after the percentage inside the ring",
  // design precedent-notes-portal: sentence parts read inside a notice ("Stopped after 3 of 12 orders: …", "Version 2 is
  // being written: …")
  "precedent.newerSearching": "words read inside the newer-version notice",
  "precedent.stopReasons.interrupted": "words read after the stopped-early notice's colon",
  "precedent.stopReasons.model_unavailable": "words read after the stopped-early notice's colon",
  "precedent.stopReasonOther": "words read after the stopped-early notice's colon",
  // design research-index-portal: a field error, a list note, and the removal reasons read after a number
  "assistant.filters.tooLong": "a field error, read as a sentence",
  "assistant.filters.minimum": "a note in the suggestions list, read as a sentence",
  "assistant.removedReasons.uncited": "words read after a number in the removal block",
  "assistant.removedReasons.quote": "words read after a number in the removal block",
  "assistant.removedReasons.date": "words read after a number in the removal block",
  "assistant.removedReasons.number": "words read after a number in the removal block",
  "assistant.removedReasons.case_no": "words read after a number in the removal block",
  "assistant.removedReasons.name": "words read after a number in the removal block",
  "assistant.removedReasons.outcome": "words read after a number in the removal block",
  "assistant.removedPlurals.quote": "a noun read after a number in the removal block",
  "assistant.removedPlurals.date": "a noun read after a number in the removal block",
  "assistant.removedPlurals.number": "a noun read after a number in the removal block",
  "assistant.removedPlurals.case_no": "a noun read after a number in the removal block",
  "assistant.removedPlurals.name": "a noun read after a number in the removal block",
  "assistant.removedPlurals.outcome": "a noun read after a number in the removal block",
  // design list-search: nouns read after a number in a count ("12 of 340 codes"), and order names read after "Order:"
  "mapping.codesNoun": "a noun read after a number in a count",
  "mapping.codesNotMapped": "words read after a number in a count",
  "mapping.rulesNoun": "a noun read after a number in a count",
  "mapping.casesNoun": "a noun read after a number in a count",
  "mapping.namesNoun": "a noun read after a number in a count",
  "inbox.casesNoun": "a noun read after a number in a count",
  "inbox.caseNoun": "a noun read after a number in a count",
  // design general-requests, decision 25: the queue's count ("12 requests")
  "requests.requestsNoun": "a noun read after a number in a count",
  "requests.requestNoun": "a noun read after a number in a count",
  // design similar-and-summaries-portal: the Similar Cases count ("10 cases")
  "similar.casesNoun": "a noun read after a number in a count",
  "similar.caseNoun": "a noun read after a number in a count",
  "mapping.codeNoun": "a noun read after a number in a count",
  "mapping.codeNotMapped": "words read after a number in a count",
  "mapping.ruleNoun": "a noun read after a number in a count",
  "mapping.caseNoun": "a noun read after a number in a count",
  "mapping.nameNoun": "a noun read after a number in a count",
  // design state-insights, decision 26: the words before an office name in who has the case ("Claimed by Education")
  "insights.who.claimedBy": "the start of a sentence that ends with an office name",
  "insights.who.recommendedTo": "the start of a sentence that ends with an office name",
  // design list-search, round 3: nouns read after a number in a count ("12 of 340 offices"), and an order name
  "list.admin.users.noun": "a noun read after a number in a count",
  "list.admin.users.nounOne": "a noun read after a number in a count",
  "list.admin.designations.noun": "a noun read after a number in a count",
  "list.admin.designations.nounOne": "a noun read after a number in a count",
  "list.admin.offices.noun": "a noun read after a number in a count",
  "list.admin.offices.nounOne": "a noun read after a number in a count",
  "list.admin.tickets.noun": "a noun read after a number in a count",
  "list.admin.tickets.nounOne": "a noun read after a number in a count",
  "list.admin.functions.noun": "a noun read after a number in a count",
  "list.admin.functions.nounOne": "a noun read after a number in a count",
  "list.admin.conversations.noun": "a noun read after a number in a count",
  "list.admin.conversations.nounOne": "a noun read after a number in a count",
  "list.admin.hearings.noun": "a noun read after a number in a count",
  "list.admin.hearings.nounOne": "a noun read after a number in a count",
  "list.admin.tracking.departmentsNoun": "a noun read after a number in a count",
  "list.admin.tracking.departmentNoun": "a noun read after a number in a count",
  "list.admin.tracking.holdersNoun": "a noun read after a number in a count",
  "list.admin.tracking.holderNoun": "a noun read after a number in a count",
  "list.admin.byDepartment.noun": "a noun read after a number in a count",
  "list.admin.byDepartment.nounOne": "a noun read after a number in a count",
  "list.admin.entries.noun": "a noun read after a number in a count",
  "list.admin.entries.nounOne": "a noun read after a number in a count",
  "list.admin.court.noun": "a noun read after a number in a count",
  "list.admin.court.nounOne": "a noun read after a number in a count",
  "list.admin.reports.noun": "a noun read after a number in a count",
  "list.admin.reports.nounOne": "a noun read after a number in a count",
  "list.admin.duplicates.noun": "a noun read after a number in a count",
  "list.admin.duplicates.nounOne": "a noun read after a number in a count",
  "list.admin.items.noun": "a noun read after a number in a count",
  "list.admin.items.nounOne": "a noun read after a number in a count",
  "list.casePage.parties.noun": "a noun read after a number in a count",
  "list.casePage.parties.nounOne": "a noun read after a number in a count",
  "list.casePage.hearings.noun": "a noun read after a number in a count",
  "list.casePage.hearings.nounOne": "a noun read after a number in a count",
  "list.casePage.listings.noun": "a noun read after a number in a count",
  "list.casePage.listings.nounOne": "a noun read after a number in a count",
  "list.casePage.orders.noun": "a noun read after a number in a count",
  "list.casePage.orders.nounOne": "a noun read after a number in a count",
  "list.casePage.documents.noun": "a noun read after a number in a count",
  "list.casePage.documents.nounOne": "a noun read after a number in a count",
  "list.casePage.notes.noun": "a noun read after a number in a count",
  "list.casePage.notes.nounOne": "a noun read after a number in a count",
  "list.casePage.remarks.noun": "a noun read after a number in a count",
  "list.casePage.remarks.nounOne": "a noun read after a number in a count",
  "list.casePage.timeline.noun": "a noun read after a number in a count",
  "list.casePage.timeline.nounOne": "a noun read after a number in a count",
  "list.admin.users.defaultOrder": "an order name, a column then its direction words, read after Order:",
  "mapping.codesDefault": "an order name, a column then its direction words, read after Order:",
  "discovery.namesDefault": "an order name, a column then its direction words, read after Order:",
  // design data-collection-redesign: reasons read inside an estimate sentence ("no date, the court connection is off")
  "dc.reasons.connection_off": "a reason read inside the estimate sentence",
  "dc.reasons.paused": "a reason read inside the estimate sentence",
  "dc.notMeasured": "a value read inside a sentence of the estimate inputs",
  // design data-collection-redesign, round 2: reasons read inside the Court Connection line and the call log's result
  "pf.families.NapixNotFound": "a reason read inside a sentence",
  "pf.unknownReason": "a reason read inside a sentence",
  // design portal-screen-fixes-oversight, decision 2
  "search.ownedBy": "a fragment before an office name",
  "system.kpiSub.median": "a unit under a figure",
  "system.kpiSub.leftUnknown": "a value read in a sentence under a figure",
  "system.ms": "a unit abbreviation, written after a number",
  "system.avgMs": "a column header ending in the unit abbreviation ms",
  "system.testing": "a progress sentence with a unit abbreviation",
  "system.console.sending": "a progress sentence with a unit abbreviation",
  "system.console.source.settings": "a fragment after a field value",
  "system.console.source.held": "a fragment after a field value",
  "system.console.source.typed": "a fragment after a field value",
  "system.console.mandatory": "a fragment after a field name",
  "system.console.optional": "a fragment after a field name",
  "system.console.yourSend": "a fragment inside a history line",
  "system.console.aPerson": "a fragment inside a history line",
  "system.console.background": "a fragment inside a history line",
  "system.console.held": "a fragment inside a sentence",
  "system.console.edited": "a fragment inside a history line",
  "system.console.signatureWords.verified": "a value inside a sentence",
  "system.token.notYet": "a value shown in place of a time",
  "system.token.acceptedNo": "a value sentence in a facts list",
  "system.docs.listed": "a fragment after a count",
  "vs": "the word between two parties",
  "access.on": "a state word inside an accessible description",
  "access.off": "a state word inside an accessible description",
  "offices.outgoingOfficer": "a fragment completing a choice sentence",
  "offices.outgoingEnd": "a fragment completing a choice sentence",
  "mapping.changedMark": "a marker inside parentheses",
  "officePicker.subMarker": "a marker beside an office code",
  "causelist.versus": "the word between two parties",
  "causelist.provisional": "a value shown in place of a CNR",
  "causelist.connectedFallback": "a fragment completing a sentence",
  "filters.nouns.cases": "a noun inside a count sentence",
  "filters.nouns.alerts": "a noun inside a count sentence",
  "filters.nouns.files": "a noun inside a count sentence",
  "filters.nouns.transfers": "a noun inside a count sentence",
  "filters.nouns.documents": "a noun inside a count sentence",
  "filters.nouns.items": "a noun inside a count sentence",
  "case.notPublished": "a value inside an order line",
  "case.fetchPending": "a value inside an order line",
  "case.former": "a marker inside parentheses",
  "case.bases.state": "a part of the comma-joined line of access bases",
  "case.bases.owner": "a part of the comma-joined line of access bases",
  "case.bases.recommended": "a part of the comma-joined line of access bases",
  "case.bases.transfer_in": "a part of the comma-joined line of access bases",
  "case.bases.pool": "a part of the comma-joined line of access bases",
  "case.bases.allotted": "a part of the comma-joined line of access bases",
  "case.bases.counsel": "a part of the comma-joined line of access bases",
  "case.responsibleUnit": "a part of the ownership card line (design claim-assign-wording, decision 4)",
  "case.dealingOfficer": "a part of the ownership card line (design claim-assign-wording, decision 4)",
  "discovery.notYetSearched": "a value shown in place of a date",
  "reports.inactive": "a marker after an office name",
  "reports.withFiles": "a fragment completing a sentence",
  "data.notVisible": "a fragment completing a sentence",
  "alerts.unreadHidden": "a visually hidden word after an alert",
  "mycal.counts.hearing.0": "a noun after a count",
  "mycal.counts.hearing.1": "a noun after a count",
  "mycal.counts.action_due.0": "a noun after a count",
  "mycal.counts.action_due.1": "a noun after a count",
  "mycal.counts.confirm.0": "a noun after a count",
  "mycal.counts.confirm.1": "a noun after a count",
  "mycal.overdue": "a marker after a line",
  "wf.currentMark": "a marker inside parentheses",
  "wf.currentMarkShort": "a marker inside parentheses",
  "nd.noun": "a noun inside a count sentence",
  "case.correctsEarlier": "a muted sentence under a note's head (design portal-screen-fixes-work, decision 14)",
  "case.correctedByLater": "a sentence inside a badge under a note's head (design portal-screen-fixes-work, decision 14)",
  "nd.fixedInThis": "a muted origin line under a date, a sentence like nd.fixedIn (design portal-screen-fixes-work)",
  "nd.countedFromThis": "a muted origin line under a date, a sentence like nd.countedFrom (design portal-screen-fixes-work)",
  "nd.reading.period": "a fragment after a period of days",
  // design next-date-direct: muted lines and reasons written as sentences in a row of the list or under a badge
  "hearing.basis.court": "a muted sentence under the next hearing badge",
  "nd.reasons.unclear": "a sentence saying why an order asks for the next date",
  "nd.enterNeeded": "a sentence saying why an order asks for the next date",
  "assistant.suggested.research.0": "a suggested question typed for the person",
  "assistant.includedHere": "a line marking a point in the conversation (design assistant-ollama, decision 14)",
  "assistant.usesInternal": "a sentence under an answer (design assistant-ollama, decision 14)",
  // design manual-case-entry, decision 53: the reason of an unavailable court check, read inside a sentence
  "entry.reasons.napix_off": "a reason read inside the Unavailable notice",
  "entry.reasons.napix_busy": "a reason read inside the Unavailable notice",
  "entry.reasons.timeout": "a reason read inside the Unavailable notice",
  "entry.reasonUnknown": "a reason read inside the Unavailable notice",
};

/** Functions under label paths, with the sample arguments their result is checked with (path → args). */
export const LABEL_FUNCTIONS: Record<string, unknown[]> = {
  "users.moreFiltersButton": [1],
  "kit.moreButton": [2],
  "nav.count": ["Case Inbox", "3"],
  "score.badge": ["Strong Recommendation", "0.91"],
  "own.decideTitle": [true],
  "causelist.courtHeading": [null],
  "remarks.remarksTab": [3],
  "remarks.notesTab": [null],
  "remarks.sentHeading": ["Under Secretary", "Section Officer"],
  "remarks.recalledHeading": ["Under Secretary"],
  "remarks.otherHeading": ["Hand-over", "Under Secretary", "Section Officer"],
  "system.ringLabel": ["80%"],
  "assistant.courtRecordTitle": ["WP(C) 12/2026"],
  "assistant.sourceTitle": ["S1"],
  "assistant.sourcesButton": [3],
  "hearing.badges.inDays": [3],
  "list.showMoreButton": [100],
  "dc.requestWhat.cases": [12],
  "due.overdueBy": [12],
  "inbox.requestedCell": ["Anita Sharma Baruah", "21 Oct 2026"],
  "nd.readingLine": ["14 Nov 2026", "From the Cause List", true],
  // design manual-case-entry, decision 55
  "entry.groupDistrict": ["Kamrup (Metro)"],
  "entry.recommendedBadge": ["high"],
  "courtsAdmin.typesTitle": ["Supreme Court of India"],
};
