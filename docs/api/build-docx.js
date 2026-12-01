// ASLMS API reference, the Word copy (design api-reference, decision 8). Text only.
// Run from docs/api after `npm ci`: node build-docx.js [out.docx]   (default ../ASLMS_API_Reference.docx)
// Built from openapi.json beside this script: a cover, the conventions, then each group with its operations
// (method, path, purpose, who may call it, court call, parameters, request and response fields, errors).
const fs = require("fs");
const path = require("path");
const {
  Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell, WidthType, ShadingType, AlignmentType,
  HeadingLevel, BorderStyle, Footer, PageNumber, LevelFormat, VerticalAlign, TableLayoutType, PageOrientation,
} = require("docx");

const HERE = __dirname;
const OUT = process.argv[2] || path.join(HERE, "..", "ASLMS_API_Reference.docx");
const spec = JSON.parse(fs.readFileSync(path.join(HERE, "openapi.json"), "utf8"));
const SCHEMAS = (spec.components || {}).schemas || {};

// ---------- palette and page (as docs/software-documentation/build.js) ----------
const NAVY = "15335A", TEAL = "0E7C7B", GOLD = "B8862B", INK = "1F2933", MUTED = "5B6770";
const PALE = "EEF3F8", PALE_GOLD = "FBF4E6", LINE = "C9D3DD", WHITE = "FFFFFF";
const FONT = "Calibri", MONO = "Consolas";
const PAGE_W = 11906, PAGE_H = 16838, MARGIN = 1134;
const CW = PAGE_W - 2 * MARGIN;

// ---------- inline markup: **bold** and `code` ----------
function runs(text, o = {}) {
  const out = [];
  String(text ?? "").split(/(\*\*[^*]+\*\*|`[^`]+`)/).forEach((part) => {
    if (!part) return;
    if (part.startsWith("**") && part.endsWith("**")) {
      out.push(new TextRun({ text: part.slice(2, -2), bold: true, color: o.color, size: o.size, font: FONT }));
    } else if (part.startsWith("`") && part.endsWith("`") && part.length > 1) {
      out.push(new TextRun({ text: part.slice(1, -1), font: MONO, size: (o.size || 21) - 2, color: o.codeColor || o.color || NAVY }));
    } else {
      out.push(new TextRun({ text: part, bold: o.bold, color: o.color, size: o.size, italics: o.italics, font: FONT }));
    }
  });
  return out;
}

const P = (text, o = {}) => new Paragraph({ children: runs(text, o), spacing: { after: o.after ?? 120, before: o.before ?? 0, line: 276 }, alignment: o.align, keepNext: o.keepNext });
const H1 = (text) => new Paragraph({ heading: HeadingLevel.HEADING_1, pageBreakBefore: true, children: [new TextRun({ text, font: FONT })] });
const H2 = (text) => new Paragraph({ heading: HeadingLevel.HEADING_2, children: runs(text) });
const H3 = (text) => new Paragraph({ heading: HeadingLevel.HEADING_3, children: runs(text) });
const B = (text) => new Paragraph({ numbering: { reference: "bullets", level: 0 }, children: runs(text), spacing: { after: 60, line: 276 } });
const N = (text, ref) => new Paragraph({ numbering: { reference: ref, level: 0 }, children: runs(text), spacing: { after: 60, line: 276 } });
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
    margins: { top: o.pad ?? 60, bottom: o.pad ?? 60, left: 100, right: 100 },
    verticalAlign: o.valign ?? VerticalAlign.TOP,
  });
}

function table(headers, rows, widths) {
  const total = widths.reduce((a, b) => a + b, 0);
  const head = new TableRow({
    tableHeader: true,
    children: headers.map((h, i) => cell(new Paragraph({ children: runs(h, { bold: true, color: WHITE, size: 18 }), spacing: { after: 0 } }), widths[i], { fill: NAVY })),
  });
  const body = rows.map((r, ri) => new TableRow({
    cantSplit: true,
    children: r.map((c, i) => cell(
      String(c ?? "").split("\n").map((line) => new Paragraph({ children: runs(line, { size: 18, codeColor: NAVY }), spacing: { after: 20 } })),
      widths[i], { fill: ri % 2 ? PALE : WHITE })),
  }));
  return [new Table({ width: { size: total, type: WidthType.DXA }, columnWidths: widths, rows: [head, ...body], layout: TableLayoutType.FIXED }), spacer(120)];
}

function labelled(label, text, fill = PALE) {
  return [new Table({
    width: { size: CW, type: WidthType.DXA }, columnWidths: [1900, CW - 1900], layout: TableLayoutType.FIXED, borders: noBorders,
    rows: [new TableRow({ cantSplit: true, children: [
      cell(new Paragraph({ children: runs(label, { bold: true, color: NAVY, size: 19 }), spacing: { after: 0 } }), 1900, { fill, borders: { top: noBorder, bottom: noBorder, right: noBorder, left: { style: BorderStyle.SINGLE, size: 18, color: GOLD } } }),
      cell(String(text).split("\n\n").map((t) => new Paragraph({ children: runs(t, { size: 19 }), spacing: { after: 40, line: 264 } })), CW - 1900, { fill, borders: { top: noBorder, bottom: noBorder, left: noBorder, right: noBorder } }),
    ] })],
  }), spacer(80)];
}

// ---------- schema words ----------
function refName(ref) { return ref.split("/").pop(); }
function resolve(schema) {
  let s = schema || {};
  for (let i = 0; s.$ref && i < 10; i++) s = SCHEMAS[refName(s.$ref)] || {};
  return s;
}
function typeWords(schema) {
  const s = schema || {};
  if (s.$ref) return refName(s.$ref);
  for (const key of ["anyOf", "oneOf"]) {
    if (s[key]) {
      const parts = s[key].filter((o) => o.type !== "null").map(typeWords);
      const nullable = s[key].some((o) => o.type === "null");
      return parts.join(" or ") + (nullable ? " (or null)" : "");
    }
  }
  if (s.allOf) return s.allOf.map(typeWords).join(" and ");
  if (s.enum) return `one of ${s.enum.map((v) => "`" + v + "`").join(", ")}`;
  if (s.const !== undefined) return "`" + s.const + "`";
  if (s.type === "array") return `list of ${typeWords(s.items)}`;
  if (s.type === "string" && s.format) return `string (${s.format})`;
  if (s.type === "object" && s.additionalProperties) return "object (map)";
  return s.type || "any";
}
function limits(s) {
  const out = [];
  if (s.minLength !== undefined) out.push(`at least ${s.minLength} characters`);
  if (s.maxLength !== undefined) out.push(`at most ${s.maxLength} characters`);
  if (s.minimum !== undefined) out.push(`from ${s.minimum}`);
  if (s.maximum !== undefined) out.push(`up to ${s.maximum}`);
  if (s.default !== undefined && s.default !== null) out.push(`default ${JSON.stringify(s.default)}`);
  return out.join("; ");
}
function fieldRows(schema) {
  const s = resolve(schema);
  const props = s.properties || {};
  const required = new Set(s.required || []);
  return Object.entries(props).map(([name, p]) => {
    const words = [p.description, limits(p)].filter(Boolean).join(". ");
    return ["`" + name + "`", typeWords(p), required.has(name) ? "yes" : "no", words];
  });
}
function bodySections(schema, label) {
  const out = [];
  const s = resolve(schema);
  const variants = s.oneOf || (s.anyOf && s.anyOf.every((o) => resolve(o).properties) ? s.anyOf : null);
  if (variants) {
    variants.forEach((v) => {
      const r = resolve(v);
      out.push(P(`${label}: ${r.title || typeWords(v)}`, { bold: true, after: 60, keepNext: true }));
      out.push(...table(["Field", "Type", "Required", "Meaning"], fieldRows(v), [2000, 2300, 900, CW - 5200]));
    });
    return out;
  }
  if (s.type === "array") {
    out.push(P(`${label}: a list of ${typeWords(s.items)}.`, { after: 60, keepNext: true }));
    const rows = fieldRows(s.items);
    if (rows.length) out.push(...table(["Field", "Type", "Required", "Meaning"], rows, [2000, 2300, 900, CW - 5200]));
    return out;
  }
  const rows = fieldRows(s);
  if (rows.length) {
    out.push(P(`${label}${s.title ? ` (${s.title})` : ""}`, { bold: true, after: 60, keepNext: true }));
    out.push(...table(["Field", "Type", "Required", "Meaning"], rows, [2000, 2300, 900, CW - 5200]));
  } else {
    out.push(P(`${label}: ${typeWords(schema)}.`, { after: 80 }));
  }
  return out;
}

// ---------- the conventions (markdown subset of info.description) ----------
let listCount = 0;
const listRefs = [];
function markdown(text) {
  const out = [];
  const blocks = text.split(/\n\s*\n/);
  blocks.forEach((block) => {
    const lines = block.split("\n").filter((l) => l.trim() !== "");
    if (!lines.length) return;
    if (lines[0].startsWith("# ")) { out.push(H2(lines[0].slice(2))); lines.shift(); if (!lines.length) return; }
    if (lines[0].startsWith("|")) {
      const rows = lines.filter((l) => !/^\|\s*-/.test(l)).map((l) => l.replace(/^\||\|$/g, "").split("|").map((c) => c.trim()));
      out.push(...table(rows[0], rows.slice(1), [1500, CW - 1500]));
      return;
    }
    if (/^\d+\. /.test(lines[0])) {
      const ref = `steps${++listCount}`;
      listRefs.push(ref);
      lines.forEach((l) => out.push(N(l.replace(/^\d+\. /, ""), ref)));
      out.push(spacer(60));
      return;
    }
    if (lines[0].startsWith("- ")) {
      lines.forEach((l) => out.push(B(l.slice(2))));
      out.push(spacer(60));
      return;
    }
    out.push(P(lines.join(" ")));
  });
  return out;
}

// ---------- operations ----------
const METHODS = ["get", "post", "put", "patch", "delete"];
const byTag = {};
for (const [p, methods] of Object.entries(spec.paths)) {
  for (const m of METHODS) {
    const op = methods[m];
    if (!op) continue;
    const tag = (op.tags || ["other"])[0];
    (byTag[tag] = byTag[tag] || []).push({ method: m.toUpperCase(), path: p, op });
  }
}

function operation({ method, path: p, op }) {
  const out = [];
  out.push(H2(`${op.summary}`));
  out.push(P("`" + method + " " + p + "`", { after: 100, keepNext: true, size: 21 }));
  const parts = String(op.description || "").split("\n\n");
  const purpose = parts.filter((t) => !t.startsWith("**Who may call it.**") && !t.startsWith("**Court call.**"));
  const who = parts.find((t) => t.startsWith("**Who may call it.**"));
  const court = parts.find((t) => t.startsWith("**Court call.**"));
  out.push(...labelled("Purpose", purpose.join("\n\n")));
  const access = op["x-aslms-access"];
  const accessCode = Array.isArray(access) ? access.map((a) => "`" + a + "`").join(", ") : "`" + access + "`";
  out.push(...labelled("Who may call it", (who || "").replace("**Who may call it.** ", "") + `\n\nAccess: ${accessCode}`));
  out.push(...labelled("Court call", court ? court.replace("**Court call.** ", "") : "No. This operation never calls the court.", court ? PALE_GOLD : PALE));

  const params = (op.parameters || []).map((prm) => [
    "`" + prm.name + "`", prm.in, prm.required ? "yes" : "no", typeWords(prm.schema),
    [prm.description, limits(prm.schema || {})].filter(Boolean).join(". ") + (prm.deprecated ? " (kept for older clients)" : ""),
  ]);
  if (params.length) {
    out.push(H3("Parameters"));
    out.push(...table(["Name", "In", "Required", "Type", "Meaning"], params, [1900, 800, 900, 2000, CW - 5600]));
  }
  const body = op.requestBody;
  if (body && body.content) {
    const [media, content] = Object.entries(body.content)[0];
    out.push(H3("Request"));
    out.push(P(`Sent as \`${media}\`${body.required ? "" : " (optional)"}.`, { after: 60 }));
    out.push(...bodySections(content.schema, "Fields"));
  }
  const okCode = ["200", "201", "202", "204"].find((c) => op.responses && op.responses[c]);
  if (okCode) {
    const ok = op.responses[okCode];
    out.push(H3(`Answer (${okCode})`));
    const content = ok.content || {};
    const json = content["application/json"];
    const others = Object.keys(content).filter((k) => k !== "application/json");
    if (okCode === "204") out.push(P("No content.", { after: 80 }));
    else if (json && json.schema && Object.keys(json.schema).length) out.push(...bodySections(json.schema, "Fields"));
    else if (others.length) out.push(P(`A file: ${others.map((k) => "`" + k + "`").join(", ")}.`, { after: 80 }));
    else out.push(P(ok.description || "See the description.", { after: 80 }));
    if (json && others.length) out.push(P(`Also as a file: ${others.map((k) => "`" + k + "`").join(", ")}.`, { after: 80 }));
  }
  const errors = Object.entries(op.responses || {}).filter(([s]) => /^\d+$/.test(s) && Number(s) >= 400);
  if (errors.length) {
    out.push(H3("Errors"));
    out.push(...table(["Status", "Codes", "Meaning"], errors.map(([s, r]) => {
      const codes = (r["x-aslms-codes"] || []).map((c) => "`" + c + "`").join(", ");
      const meaning = String(r.description || "").replace(/ Codes: .*?\.(?= |$)/, "");
      return [s, codes || (r["x-aslms-plain-message"] ? "plain sentence" : "validation details"), meaning];
    }), [800, 3400, CW - 4200]));
  }
  return out;
}

// ---------- cover ----------
function cover() {
  const tall = (text, size, color, o = {}) => new Paragraph({ spacing: { after: o.after ?? 120, before: o.before ?? 0 }, children: [new TextRun({ text, size, color, bold: o.bold, font: FONT, characterSpacing: o.cs })] });
  const opCount = Object.values(byTag).reduce((a, b) => a + b.length, 0);
  const block = new Table({
    width: { size: CW, type: WidthType.DXA }, columnWidths: [CW], layout: TableLayoutType.FIXED, borders: noBorders,
    rows: [new TableRow({ height: { value: 9200, rule: "atLeast" }, children: [cell([
      tall("GOVERNMENT OF ASSAM", 22, GOLD, { bold: true, cs: 60, before: 600, after: 1400 }),
      tall("ASLMS", 110, WHITE, { bold: true, after: 60 }),
      tall("Assam State Litigation Management System", 40, WHITE, { after: 500 }),
      tall("The programming interface of the portal:", 28, "DCE6F0", { after: 40 }),
      tall("every operation, who may call it and what it answers.", 28, "DCE6F0", { after: 1400 }),
      new Paragraph({ border: { top: { style: BorderStyle.SINGLE, size: 8, color: GOLD, space: 12 } }, children: [new TextRun({ text: "API Reference", size: 30, bold: true, color: WHITE, font: FONT })], spacing: { after: 60 } }),
      tall(`${opCount} operations in ${Object.keys(byTag).length} groups · Version ${spec.info.version}`, 21, "DCE6F0", { after: 0 }),
    ], CW, { fill: NAVY, pad: 600, borders: { top: noBorder, bottom: noBorder, left: noBorder, right: noBorder } })] })],
  });
  const meta = table(["Document", "Details"], [
    ["Title", "ASLMS API Reference"],
    ["Owner", "Government of Assam"],
    ["API version", spec.info.version],
    ["Source", "docs/api/openapi.json (the same document as the portal's contract)"],
    ["Classification", "For official use"],
  ], [2600, CW - 2600]);
  return [block, spacer(400), ...meta];
}

// ---------- assemble ----------
const tags = spec.tags || [];
const tagName = Object.fromEntries(tags.map((t) => [t.name, t]));
const groups = spec["x-tagGroups"] || [{ name: "Operations", tags: tags.map((t) => t.name) }];

const C = [];
C.push(H1("Contents"));
groups.forEach((g) => {
  C.push(P(`**${g.name}**`, { after: 40 }));
  g.tags.forEach((t) => C.push(B(`${tagName[t]["x-displayName"] || t} (${(byTag[t] || []).length})`)));
  C.push(spacer(60));
});
C.push(H1("Conventions"));
C.push(...markdown(spec.info.description || ""));
groups.forEach((g) => {
  g.tags.forEach((t) => {
    const tag = tagName[t];
    C.push(H1(tag["x-displayName"] || t));
    C.push(P(tag.description || "", { color: MUTED }));
    C.push(...table(["Operation", "Method and path"], (byTag[t] || []).map(({ method, path: p, op }) => [op.summary, "`" + method + " " + p + "`"]), [4300, CW - 4300]));
    (byTag[t] || []).forEach((o) => C.push(...operation(o)));
  });
});

const footer = new Footer({ children: [new Paragraph({
  border: { top: { style: BorderStyle.SINGLE, size: 4, color: LINE, space: 6 } },
  children: [
    new TextRun({ text: "ASLMS API Reference · Government of Assam · For official use", size: 16, color: MUTED, font: FONT }),
    new TextRun({ text: "\tPage ", size: 16, color: MUTED, font: FONT }),
    new TextRun({ children: [PageNumber.CURRENT], size: 16, color: MUTED, font: FONT }),
  ],
  tabStops: [{ type: "right", position: CW }],
})] });

const pageProps = { page: { size: { width: PAGE_W, height: PAGE_H, orientation: PageOrientation.PORTRAIT }, margin: { top: MARGIN, bottom: MARGIN, left: MARGIN, right: MARGIN } } };
const level = (format, text) => ({ level: 0, format, text, alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 540, hanging: 300 } } } });

const doc = new Document({
  creator: "Government of Assam",
  title: "ASLMS API Reference",
  description: "Assam State Litigation Management System: the API reference",
  styles: {
    default: { document: { run: { font: FONT, size: 21, color: INK } } },
    paragraphStyles: [
      { id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", quickFormat: true, run: { size: 34, bold: true, color: NAVY, font: FONT }, paragraph: { spacing: { before: 0, after: 240 }, outlineLevel: 0, border: { bottom: { style: BorderStyle.SINGLE, size: 12, color: GOLD, space: 6 } } } },
      { id: "Heading2", name: "Heading 2", basedOn: "Normal", next: "Normal", quickFormat: true, run: { size: 26, bold: true, color: TEAL, font: FONT }, paragraph: { spacing: { before: 320, after: 80 }, outlineLevel: 1, keepNext: true } },
      { id: "Heading3", name: "Heading 3", basedOn: "Normal", next: "Normal", quickFormat: true, run: { size: 21, bold: true, color: NAVY, font: FONT }, paragraph: { spacing: { before: 160, after: 60 }, outlineLevel: 2, keepNext: true } },
    ],
  },
  numbering: { config: [
    { reference: "bullets", levels: [level(LevelFormat.BULLET, "•")] },
    ...listRefs.map((reference) => ({ reference, levels: [level(LevelFormat.DECIMAL, "%1.")] })),
  ] },
  sections: [
    { properties: pageProps, children: cover() },
    { properties: pageProps, footers: { default: footer }, children: C },
  ],
});

Packer.toBuffer(doc).then((buf) => {
  fs.writeFileSync(OUT, buf);
  console.log(`wrote ${OUT} (${Math.round(buf.length / 1024)} KB)`);
});
