import fs from 'node:fs/promises';
import path from 'node:path';
import { Workbook, SpreadsheetFile } from '@oai/artifact-tool';

const [inputArg, outputArg] = process.argv.slice(2);
if (!inputArg || !outputArg) throw new Error('Usage: node tools/export_workbook.mjs INPUT_DIRECTORY OUTPUT.xlsx');
const input = path.resolve(inputArg);
const output = path.resolve(outputArg);
try { await fs.access(output); throw new Error('Output exists; choose a new workbook version'); }
catch (e) { if (e.code !== 'ENOENT') throw e; }
const data = JSON.parse(await fs.readFile(path.join(input, 'workbook_data.json'), 'utf8'));
let metadata;
try { metadata = JSON.parse(await fs.readFile(path.join(input, 'workbook_metadata.json'), 'utf8')); }
catch { metadata = { title: 'Architecture B saved evaluation', state: 'Saved experiment results', source: 'Saved scorer CSVs' }; }
const wb = Workbook.create();
const summary = wb.worksheets.add('Overview');
const sheets = [summary];
function base(sheet, rows, cols) {
  sheet.showGridLines = false;
  sheet.getRangeByIndexes(0, 0, rows, cols).format.font = { name: 'Arial', size: 11, color: '#17212B' };
  sheet.getRangeByIndexes(0, 0, rows, cols).format.verticalAlignment = 'center';
}
function table(sheet, matrix, row, col = 0) {
  const n = matrix.length, m = matrix[0].length;
  sheet.getRangeByIndexes(row, col, n, m).values = matrix;
  const header = sheet.getRangeByIndexes(row, col, 1, m);
  header.format = { fill: '#263C50', font: { name: 'Arial', size: 11, bold: true, color: '#FFFFFF' }, horizontalAlignment: 'center', verticalAlignment: 'center', rowHeight: 32, wrapText: true };
  if (n > 1) {
    const body = sheet.getRangeByIndexes(row + 1, col, n - 1, m);
    body.format.rowHeight = 26;
    body.setNumberFormat('#,##0');
  }
}
base(summary, 24, 6);
summary.getRange('A1:A24').format.columnWidth = 34;
summary.getRange('B1:B24').format.columnWidth = 24;
summary.getRange('C1:F24').format.columnWidth = 22;
summary.getRange('A2').values = [[metadata.title]];
summary.getRange('A2').format.font = { name: 'Arial', size: 16, bold: true };
summary.getRange('A4').values = [[metadata.state]];
summary.getRange('A4').format.font = { name: 'Arial', size: 11, bold: true, color: '#8A4B0B' };
summary.getRange('A6').values = [[`Source: ${metadata.source}`]];
summary.getRange('A6').format.font = { name: 'Arial', size: 11, italic: true };
if (data.Summary) {
  const rows = data.Summary.values;
  const headers = rows[0];
  const fields = ['window', 'retained_rows', 'excluded_rows_prior_users', 'date_min', 'date_max'];
  const compact = [['Window', 'Retained rows', 'Excluded rows', 'First posting date', 'Last posting date'], ...rows.slice(1).map(r => fields.map(f => f.startsWith('date_') ? new Date(`${r[headers.indexOf(f)]}T00:00:00Z`) : r[headers.indexOf(f)]))];
  table(summary, compact, 8);
  summary.getRange('D10:E12').setNumberFormat('yyyy-mm-dd');
  summary.getRange('D10:E12').format.horizontalAlignment = 'center';
  summary.getRange('A15').values = [['Dates describe review posting, used as an availability proxy.']];
  summary.getRange('A17').values = [['No real A3 accuracy or baseline score exists until actual inference is run.']];
  summary.getRange('A19').values = [['Synthetic arithmetic checks are software checks, not model performance.']];
} else {
  summary.getRange('A9').values = [['Full-sample metrics include every scheduled case.']];
  summary.getRange('A11').values = [['Abstentions and runtime errors remain in the denominator.']];
  summary.getRange('A13').values = [['Scoring does not certify explanation semantics or business impact.']];
}
for (const [name, entry] of Object.entries(data)) {
  if (name === 'Summary') continue;
  const sheet = wb.worksheets.add(name);
  sheets.push(sheet);
  const matrix = entry.values;
  const cols = matrix[0].length;
  base(sheet, matrix.length + 6, cols);
  sheet.getRange('A2').values = [[name === 'Cases' && matrix.length === 1 ? 'Evaluation cases: NOT RUN' : name]];
  sheet.getRange('A2').format.font = { name: 'Arial', size: 15, bold: true };
  sheet.getRange('A3').values = [[`Source: ${entry.source}`]];
  if (name === 'Confusion' && metadata.state.includes('NOT RUN')) sheet.getRange('A4').values = [['Blank counts are unavailable results, not zero.']];
  table(sheet, matrix, 5);
  for (let c = 0; c < cols; c++) {
    const h = matrix[0][c];
    let width = 26;
    if (['meaning', 'limitation', 'method', 'reference', 'expected', 'observed', 'artifact'].includes(h)) width = 46;
    if (['small', 'fit', 'large', 'abstained', 'error', 'count'].includes(h)) width = 16;
    if (['case_ref', 'stage', 'condition', 'check', 'metric'].includes(h)) width = 42;
    sheet.getRangeByIndexes(0, c, matrix.length + 6, 1).format.columnWidth = width;
    if (width === 46 && matrix.length > 1) {
      sheet.getRangeByIndexes(6, c, matrix.length - 1, 1).format.wrapText = true;
      for (let i = 1; i < matrix.length; i++) {
        const required = Math.max(26, 14 + 18 * Math.ceil(String(matrix[i][c] ?? '').length / 44));
        const rowRange = sheet.getRangeByIndexes(i + 5, 0, 1, cols);
        const current = rowRange.format.rowHeight;
        rowRange.format.rowHeight = Math.max(Number(current) || 26, required);
      }
    }
    if (['precision', 'recall', 'f1'].includes(h)) sheet.getRangeByIndexes(6, c, Math.max(matrix.length - 1, 1), 1).setNumberFormat('0.0%');
  }
  if (name === 'Metrics' && matrix.length > 1) {
    for (let i = 1; i < matrix.length; i++) {
      if (typeof matrix[i][1] === 'number') sheet.getCell(i + 5, 1).setNumberFormat(['scheduled', 'correct'].includes(matrix[i][0]) ? '#,##0' : '0.0%');
    }
  }
  if (matrix.length > 12) sheet.freezePanes.freezeRows(6);
}
wb.recalculate();
await fs.mkdir(path.dirname(output), { recursive: true });
const qaDir = path.join(path.dirname(output), 'workbook_qa');
await fs.mkdir(qaDir, { recursive: true });
for (const sheet of sheets) {
  const cols = sheet.getUsedRange().values[0].length;
  const last = String.fromCharCode(64 + Math.min(cols, 10));
  const range = sheet.name === 'Overview' ? 'A1:F21' : `A1:${last}${Math.min(sheet.getUsedRange().values.length, 14)}`;
  const preview = await wb.render({ sheetName: sheet.name, range, scale: 1, format: 'png' });
  await fs.writeFile(path.join(qaDir, `${sheet.name}.png`), new Uint8Array(await preview.arrayBuffer()));
}
const inspection = await wb.inspect({ kind: 'table', range: 'Overview!A8:E12', include: 'values,formulas', tableMaxRows: 6, tableMaxCols: 5 });
const errors = await wb.inspect({ kind: 'match', searchTerm: '#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A|#NUM!|#NULL!', options: { useRegex: true, maxResults: 50 }, summary: 'Final formula error scan' });
await fs.writeFile(path.join(qaDir, 'inspection.json'), JSON.stringify({ inspection, errors }, null, 2));
const xlsx = await SpreadsheetFile.exportXlsx(wb);
await xlsx.save(output);
console.log(JSON.stringify({ output, sheets: sheets.map(s => s.name), qa: qaDir }));
