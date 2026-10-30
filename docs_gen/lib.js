// Shared styling for the RRXP communicator documents.
const { Paragraph, TextRun, Table, TableRow, TableCell, AlignmentType, LevelFormat,
        BorderStyle, WidthType, ShadingType, HeadingLevel, Header, Footer, PageNumber,
        VerticalAlign } = require('docx');
const BLUE = "1F4E79", TEXT = "243447", GREY = "6B7785", CODEBG = "F2F2F2", NOTEBG = "EAF1F8";
const W = 9026;
const thin = { style: BorderStyle.SINGLE, size: 4, color: "BFBFBF" };
const borders = { top: thin, bottom: thin, left: thin, right: thin };
const none = { style: BorderStyle.NONE, size: 0, color: "FFFFFF" };
const styles = {
  default: { document: { run: { font: "Arial", size: 21, color: "222222" } } },
  paragraphStyles: [
    { id: "Title", name: "Title", basedOn: "Normal", next: "Normal",
      run: { size: 44, bold: true, color: BLUE, font: "Arial" }, paragraph: { spacing: { after: 80 } } },
    { id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", quickFormat: true,
      run: { size: 30, bold: true, color: BLUE, font: "Arial" },
      paragraph: { spacing: { before: 320, after: 140 }, outlineLevel: 0 } },
    { id: "Heading2", name: "Heading 2", basedOn: "Normal", next: "Normal", quickFormat: true,
      run: { size: 24, bold: true, color: BLUE, font: "Arial" },
      paragraph: { spacing: { before: 220, after: 100 }, outlineLevel: 1 } },
  ],
};
const numbering = { config: [
  { reference: "bullets", levels: [{ level: 0, format: LevelFormat.BULLET, text: "\u2022",
    alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 720, hanging: 360 } } } }] },
  ...Array.from({ length: 40 }, (_, i) => ({ reference: `steps${i}`, levels: [{ level: 0,
    format: LevelFormat.DECIMAL, text: "%1.", alignment: AlignmentType.LEFT,
    style: { paragraph: { indent: { left: 720, hanging: 360 } } } }] })) ] };
function runs(text, base = {}) {
  const out = []; const re = /(`[^`]+`|\*\*[^*]+\*\*)/g; let last = 0, m;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(new TextRun({ text: text.slice(last, m.index), ...base }));
    const t = m[0];
    if (t.startsWith("`")) out.push(new TextRun({ text: t.slice(1, -1), font: "Consolas", size: 19, ...base }));
    else out.push(new TextRun({ text: t.slice(2, -2), bold: true, ...base }));
    last = m.index + t.length;
  }
  if (last < text.length) out.push(new TextRun({ text: text.slice(last), ...base }));
  return out;
}
const p = (t, o = {}) => new Paragraph({ spacing: { after: 100 }, ...o, children: runs(t) });
const h1 = t => new Paragraph({ heading: HeadingLevel.HEADING_1, keepNext: true, children: [new TextRun(t)] });
const h2 = t => new Paragraph({ heading: HeadingLevel.HEADING_2, keepNext: true, children: [new TextRun(t)] });
const bullets = items => items.map(t => new Paragraph({ numbering: { reference: "bullets", level: 0 },
  spacing: { after: 60 }, children: runs(t) }));
let stepRef = 0;
const steps = items => { const ref = `steps${stepRef++}`;
  return items.map(t => new Paragraph({ numbering: { reference: ref, level: 0 }, spacing: { after: 60 }, children: runs(t) })); };
function box(children, fill, leftColor) {
  return new Table({ width: { size: W, type: WidthType.DXA }, columnWidths: [W],
    rows: [new TableRow({ children: [new TableCell({ width: { size: W, type: WidthType.DXA },
      shading: { fill, type: ShadingType.CLEAR }, margins: { top: 100, bottom: 100, left: 160, right: 160 },
      borders: { top: none, bottom: none, right: none, left: { style: BorderStyle.SINGLE, size: 24, color: leftColor } },
      children })] })] });
}
const spacer = () => new Paragraph({ spacing: { after: 60 }, children: [] });
function code(lines) {
  return [box(lines.map(l => new Paragraph({ spacing: { after: 0 },
    children: [new TextRun({ text: l === "" ? " " : l, font: "Consolas", size: 18, color: "1F1F1F" })] })),
    CODEBG, "A6A6A6"), spacer()];
}
function note(title, text) {
  return [box([new Paragraph({ spacing: { after: 0 }, children: [
    new TextRun({ text: title + "  ", bold: true, color: BLUE }), ...runs(text, { color: TEXT })] })], NOTEBG, BLUE), spacer()];
}
function table(headers, rows, widths) {
  const cell = (t, i, head) => new TableCell({ borders, width: { size: widths[i], type: WidthType.DXA },
    verticalAlign: VerticalAlign.CENTER,
    shading: { fill: head ? BLUE : (i === 0 ? "F7F9FC" : "FFFFFF"), type: ShadingType.CLEAR },
    margins: { top: 70, bottom: 70, left: 110, right: 110 },
    children: [new Paragraph({ spacing: { after: 0 }, children: head
      ? [new TextRun({ text: t, bold: true, color: "FFFFFF" })]
      : runs(t, i === 0 ? { bold: true, color: TEXT } : { color: TEXT }) })] });
  return [new Table({ width: { size: W, type: WidthType.DXA }, columnWidths: widths,
    rows: [new TableRow({ tableHeader: true, cantSplit: true, children: headers.map((h, i) => cell(h, i, true)) }),
           ...rows.map(r => new TableRow({ cantSplit: true, children: r.map((c, i) => cell(c, i, false)) }))] }), spacer()];
}
function headerFooter(title, pageWord = "Page") {
  return {
    headers: { default: new Header({ children: [new Paragraph({ alignment: AlignmentType.RIGHT,
      children: [new TextRun({ text: title, size: 16, color: GREY })] })] }) },
    footers: { default: new Footer({ children: [new Paragraph({ alignment: AlignmentType.CENTER,
      children: [new TextRun({ text: pageWord + " ", size: 16, color: GREY }),
                 new TextRun({ children: [PageNumber.CURRENT], size: 16, color: GREY })] })] }) },
  };
}
const page = { size: { width: 11906, height: 16838 }, margin: { top: 1440, right: 1440, bottom: 1440, left: 1440 } };
module.exports = { styles, numbering, p, h1, h2, bullets, steps, code, note, table, headerFooter, page, runs, BLUE, GREY, TEXT, W };
