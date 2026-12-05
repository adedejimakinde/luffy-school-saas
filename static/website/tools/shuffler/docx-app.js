/* "Download as Word": a real .docx written in the browser, so a teacher can edit the papers (docs/website-tools.md).
   Each type's paper, each answer key and the marking sheet is a section of its own with its own footer: its page
   number and the credit line. The zip is `download-xlsx-app.js`'s,
   handed in by the page, so nothing is written twice. Loaded only when the button is pressed. No imports. */

const NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"';
const HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n';
const CREDIT = "Made with the free exam paper shuffler at www.classnode.co";
const PAGE_W = 11906, PAGE_H = 16838, MARGIN = 1000, TEXT_W = PAGE_W - 2 * MARGIN;

const esc = (s) => String(s ?? "").replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\uE000\uE001]/g, "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

/** A run of text: `o` = {b, size (half points), gray (hex), tab (a tab before it)}. */
const run = (text, o = {}) => `<w:r><w:rPr>${o.b ? "<w:b/>" : ""}${o.gray ? `<w:color w:val="${o.gray}"/>` : ""}${o.size ? `<w:sz w:val="${o.size}"/><w:szCs w:val="${o.size}"/>` : ""}</w:rPr>${o.tab ? "<w:tab/>" : ""}<w:t xml:space="preserve">${esc(text)}</w:t></w:r>`;
const tabRun = () => "<w:r><w:tab/></w:r>";

/** A paragraph. `o`: keepNext, border (box | bottom), tabs [{pos, val, leader}], after/before (twips), left/hanging/right, align, runs. */
function para(runs, o = {}) {
  const props = [
    o.keepNext ? "<w:keepNext/><w:keepLines/>" : "",
    o.border === "box" ? '<w:pBdr><w:top w:val="single" w:sz="18" w:space="4" w:color="000000"/><w:left w:val="single" w:sz="18" w:space="4" w:color="000000"/><w:bottom w:val="single" w:sz="18" w:space="4" w:color="000000"/><w:right w:val="single" w:sz="18" w:space="4" w:color="000000"/></w:pBdr>' : "",
    o.border === "bottom" ? '<w:pBdr><w:bottom w:val="single" w:sz="8" w:space="6" w:color="000000"/></w:pBdr>' : "",
    o.tabs ? `<w:tabs>${o.tabs.map((t) => `<w:tab w:val="${t.val || "left"}"${t.leader ? ` w:leader="${t.leader}"` : ""} w:pos="${t.pos}"/>`).join("")}</w:tabs>` : "",
    `<w:spacing w:before="${o.before ?? 0}" w:after="${o.after ?? 0}"/>`,
    o.left !== undefined || o.right !== undefined ? `<w:ind w:left="${o.left ?? 0}" w:right="${o.right ?? 0}"${o.hanging ? ` w:hanging="${o.hanging}"` : ""}/>` : "",
    o.align ? `<w:jc w:val="${o.align}"/>` : "",
  ].join("");
  return `<w:p><w:pPr>${props}</w:pPr>${runs}</w:p>`;
}

const FT = '<w:rPr><w:sz w:val="18"/><w:color w:val="404040"/></w:rPr>';
/** Word's own page number field: its code and the text shown until Word works it out. */
const pageNumber = () => `<w:r>${FT}<w:fldChar w:fldCharType="begin"/></w:r><w:r>${FT}<w:instrText xml:space="preserve"> PAGE </w:instrText></w:r><w:r>${FT}<w:fldChar w:fldCharType="separate"/></w:r><w:r>${FT}<w:t>1</w:t></w:r><w:r>${FT}<w:fldChar w:fldCharType="end"/></w:r>`;
const small = { size: 18, gray: "404040" };

/** A footer: "Type A, page 1", then the credit. Word breaks the pages itself and a teacher will edit them, so this file has
    page numbers but no "Turn over" (the PDF and Print, whose breaks are known, have both). */
function footer(label) {
  const line = para(run(`${label}, page `, small) + pageNumber());
  const credit = para(run(CREDIT, { size: 15, gray: "666666" }), { align: "center", before: 80 });
  return `${HEAD}<w:ftr ${NS}>${line}${credit}</w:ftr>`;
}

const sect = (id) => `<w:sectPr><w:footerReference w:type="default" r:id="${id}"/><w:pgSz w:w="${PAGE_W}" w:h="${PAGE_H}"/><w:pgMar w:top="${MARGIN}" w:right="${MARGIN}" w:bottom="1200" w:left="${MARGIN}" w:header="500" w:footer="500" w:gutter="0"/><w:pgNumType w:start="1"/></w:sectPr>`;

const border = '<w:top w:val="single" w:sz="4" w:color="808080"/><w:left w:val="single" w:sz="4" w:color="808080"/><w:bottom w:val="single" w:sz="4" w:color="808080"/><w:right w:val="single" w:sz="4" w:color="808080"/><w:insideH w:val="single" w:sz="4" w:color="808080"/><w:insideV w:val="single" w:sz="4" w:color="808080"/>';
/** A table of rows of cells: each cell {text, b, fill}; `widths` are twips. The first row repeats on every page when `header`. */
function table(rows, widths, header) {
  const grid = widths.map((w) => `<w:gridCol w:w="${w}"/>`).join("");
  const body = rows.map((row, r) => `<w:tr><w:trPr><w:cantSplit/>${header && r === 0 ? "<w:tblHeader/>" : ""}</w:trPr>${row.map((c, i) => `<w:tc><w:tcPr><w:tcW w:w="${widths[i]}" w:type="dxa"/>${c.fill ? `<w:shd w:val="clear" w:color="auto" w:fill="${c.fill}"/>` : ""}</w:tcPr>${para(run(c.text, { b: c.b, size: c.size || 22 }), { before: 40, after: 40, align: c.align })}</w:tc>`).join("")}</w:tr>`).join("");
  return `<w:tbl><w:tblPr><w:tblW w:w="${widths.reduce((a, b) => a + b, 0)}" w:type="dxa"/><w:tblBorders>${border}</w:tblBorders><w:tblLayout w:type="fixed"/></w:tblPr><w:tblGrid>${grid}</w:tblGrid>${body}</w:tbl>`;
}

/** The text of one question's lines: a stem, then its options (two to a line when they are short). */
function question(item) {
  const short = item.options.length >= 2 && item.options.every((o) => [...o.text].length <= 22);
  const out = [para(run(`${item.number}.`, { b: true }) + tabRun() + run(item.stem), { keepNext: true, left: 500, hanging: 500, tabs: [{ pos: 500 }], before: 160 })];
  const lines = [];
  if (short) {
    for (let i = 0; i < item.options.length; i += 2) lines.push(item.options.slice(i, i + 2));
  } else item.options.forEach((o) => lines.push([o]));
  const half = Math.floor((TEXT_W - 500) / 2);
  // One to a line: the letter at the indent, its text at the first tab. Two to a line: the second letter at the middle.
  const tabs = short ? [{ pos: 840 }, { pos: 500 + half }, { pos: 500 + half + 340 }] : [{ pos: 840 }];
  lines.forEach((pair, i) => {
    const runs = pair.map((o, c) => (c ? tabRun() : "") + run(`${o.letter}.`, { b: true }) + tabRun() + run(o.text)).join("");
    out.push(para(runs, { keepNext: i < lines.length - 1, left: 500, tabs }));
  });
  return out;
}

/** `doc` as in `layout()` (output-app.js): {header, code, papers: [{type, items}]}; `zip` from download-xlsx-app.js. Returns the .docx bytes. */
export function buildDocx(doc, zip) {
  const { header } = doc;
  const sections = []; // {body: [xml], label, turnOver}
  const types = doc.papers.map((p) => p.type);

  const heading = () => {
    const out = [];
    if (header.school) out.push(para(run(header.school, { b: true, size: 32 }), { align: "center", after: 60 }));
    const subject = [header.subject, header.className].filter(Boolean).join(", ");
    if (subject) out.push(para(run(subject, { b: true, size: 25 }), { align: "center", after: 40 }));
    const when = [header.term, header.session].filter(Boolean).join(", ");
    if (when) out.push(para(run(when, { size: 22 }), { align: "center", after: 40 }));
    if (header.time) out.push(para(run(`Time allowed: ${header.time}`, { size: 22 }), { align: "center", after: 40 }));
    return out;
  };

  for (const { type, items } of doc.papers) {
    const body = [...heading()];
    body.push(para(run(`TYPE ${type}`, { b: true, size: 84 }), { align: "center", border: "box", before: 240, after: 240, left: 3000, right: 3000 }));
    body.push(para(run("Name:", { b: true }) + tabRun() + run("   Class:", { b: true }) + tabRun(), { after: 120, tabs: [{ pos: 6400, leader: "underscore" }, { pos: TEXT_W, leader: "underscore" }] }));
    if (header.instructions) body.push(para(run("Instructions: ", { b: true, size: 21 }) + run(header.instructions, { size: 21 }), { border: "bottom", after: 120 }));
    for (const item of items) body.push(...question(item));
    sections.push({ body, label: `Type ${type}`, });
  }
  for (const { type, items } of doc.papers) {
    const body = [...heading()];
    body.push(para(run(`TYPE ${type}: Answer key`, { b: true, size: 40 }), { before: 200, after: 40 }));
    body.push(para(run(`Paper code ${doc.code}. For the teacher: do not hand this page out.`, { size: 20, gray: "404040" }), { after: 160 }));
    const rows = [];
    for (let i = 0; i < items.length; i += 5) rows.push(items.slice(i, i + 5));
    const w = Math.floor(TEXT_W / 5);
    const cells = rows.map((r) => Array.from({ length: 5 }, (_, c) => ({ text: r[c] ? `${r[c].number}.  ${r[c].answer}` : "", b: true, size: 26 })));
    body.push(table(cells, Array(5).fill(w), false));
    sections.push({ body, label: `Type ${type} answer key`, });
  }
  {
    const body = [...heading()];
    body.push(para(run("Marking sheet", { b: true, size: 40 }), { before: 200, after: 40 }));
    body.push(para(run(`Paper code ${doc.code}. The answer to each question in every type, as numbered on that paper. For the teacher: do not hand this page out.`, { size: 20, gray: "404040" }), { after: 160 }));
    const head = [{ text: "No.", b: true, fill: "E6E6E6" }, ...types.map((t) => ({ text: `Type ${t}`, b: true, fill: "E6E6E6", align: "center" }))];
    const rows = doc.papers[0].items.map((_, n) => [{ text: String(n + 1) }, ...doc.papers.map((p) => ({ text: p.items[n].answer, b: true, align: "center" }))]);
    const first = 900, w = Math.floor((TEXT_W - first) / types.length);
    body.push(table([head, ...rows], [first, ...types.map(() => w)], true));
    sections.push({ body, label: "Marking sheet", });
  }

  // The last paragraph of each section carries its section break; a table gets a small paragraph after it.
  const parts = sections.map((s, i) => {
    const body = s.body.slice();
    if (body[body.length - 1].startsWith("<w:tbl>")) body.push(para("", { after: 0 }));
    const last = body[body.length - 1];
    body[body.length - 1] = i === sections.length - 1 ? last : last.replace("</w:pPr>", `${sect(`rId${i + 1}`)}</w:pPr>`);
    return body.join("");
  });
  const document = `${HEAD}<w:document ${NS}><w:body>${parts.join("")}${sect(`rId${sections.length}`)}</w:body></w:document>`;

  const rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships";
  const footers = sections.map((s, i) => ({ name: `word/footer${i + 1}.xml`, text: footer(s.label) }));
  return zip([
    { name: "[Content_Types].xml", text: `${HEAD}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/><Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>${footers.map((f) => `<Override PartName="/${f.name}" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/>`).join("")}</Types>` },
    { name: "_rels/.rels", text: `${HEAD}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="${rel}/officeDocument" Target="word/document.xml"/></Relationships>` },
    { name: "word/_rels/document.xml.rels", text: `${HEAD}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rIdStyles" Type="${rel}/styles" Target="styles.xml"/>${footers.map((f, i) => `<Relationship Id="rId${i + 1}" Type="${rel}/footer" Target="footer${i + 1}.xml"/>`).join("")}</Relationships>` },
    { name: "word/styles.xml", text: `${HEAD}<w:styles ${NS}><w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:cs="Arial" w:eastAsia="Arial"/><w:sz w:val="22"/><w:szCs w:val="22"/><w:lang w:val="en-NG"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after="0" w:line="260" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults><w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style></w:styles>` },
    { name: "word/document.xml", text: document },
    ...footers,
  ]);
}
