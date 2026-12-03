/**
 * Print the exact messages sent to the model for questions in an existing experiment report.
 * Rebuilds the prompt from the report's contextIds (same order) so the context can be inspected.
 *   node show-prompt.mjs <report-label> Q03,Q04 [--out file.md]
 */
import { readdir, readFile, writeFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { join } from 'node:path';
import { buildMessages } from './shared/prompt.mjs';
import { detectAndCalculate, formatCalcForPrompt } from './shared/calc.mjs';

const root = fileURLToPath(new URL('.', import.meta.url));
const [label, ids] = process.argv.slice(2);
const outI = process.argv.indexOf('--out');
const dir = join(root, 'reports/experiments');
const file = (await readdir(dir)).filter((f) => f.endsWith(`-${label}.json`)).sort().at(-1);
if (!file) throw new Error(`실험을 찾지 못했습니다: ${label}`);
const report = JSON.parse(await readFile(join(dir, file), 'utf8'));
const chunks = JSON.parse(await readFile(join(root, 'public/moducon-docs.json'), 'utf8'));
const byId = Object.fromEntries(chunks.map((c) => [c.id, c]));
const parts = [];
for (const row of report.rows.filter((r) => !ids || ids.split(',').includes(r.id))) {
  const context = row.contextIds.map((id) => byId[id]);
  const calc = report.settings.calculator ? detectAndCalculate(row.question) : null;
  const msgs = buildMessages({ question: row.question, context, weak: row.weak, now: '(실행 시각)', calcText: calc ? formatCalcForPrompt(calc, row.contextIds) : null });
  const chars = msgs.reduce((s, m) => s + m.content.length, 0);
  parts.push(`# ${row.id} (${chars.toLocaleString()}자, 근거 ${context.length}개)\n\n${msgs.map((m) => `## ${m.role}\n\n${m.content}`).join('\n\n')}`);
}
const text = parts.join('\n\n---\n\n');
if (outI > 0) await writeFile(process.argv[outI + 1], text); else console.log(text);
