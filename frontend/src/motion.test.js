import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

// No DOM runner here: pin the motion contract in the CSS source.
const css = readFileSync(new URL('./index.css', import.meta.url), 'utf8');
const motion = css.slice(css.indexOf('/* Motion: CSS only.'));

test('motion tokens', () => {
  assert.match(css, /--dur-1:\s*150ms/);
  assert.match(css, /--dur-2:\s*200ms/);
  assert.match(css, /--dur-3:\s*250ms/);
  assert.match(css, /--ease-out:\s*cubic-bezier\(\.2,\s*\.8,\s*\.2,\s*1\)/);
  assert.match(css, /--ease-in:\s*cubic-bezier\(\.4,\s*0,\s*1,\s*1\)/);
});

test('.tap uses --dur-1 and no 120ms remains in the Motion block', () => {
  assert.match(motion, /\.tap\s*\{[^}]*var\(--dur-1\)/);
  assert.doesNotMatch(motion, /120ms/);
});

test('every nt- keyframes animates only opacity and transform', () => {
  const re = /@keyframes nt-[\w-]+\s*\{((?:[^{}]|\{[^{}]*\})*)\}/g;
  let n = 0;
  for (const m of css.matchAll(re)) {
    n++;
    const props = [...m[1].matchAll(/([a-z-]+)\s*:/g)].map((p) => p[1]);
    for (const p of props) assert.ok(['opacity', 'transform'].includes(p), `${p} in ${m[0].slice(0, 30)}`);
  }
  assert.ok(n >= 6);
});

test('reduced motion also kills view transitions', () => {
  const rm = css.slice(css.lastIndexOf('@media (prefers-reduced-motion: reduce)'));
  assert.match(rm, /::view-transition-old/);
});

test('.bottom-sheet enters via @starting-style and exits via allow-discrete', () => {
  assert.match(motion, /@starting-style/);
  assert.match(motion, /allow-discrete/);
});

test('the sheet rules use .bottom-sheet, never the Tailwind `sheet` utility name; backdrop honours reduced motion', () => {
  assert.doesNotMatch(css, /^\s*\.sheet[\s[:{]/m);
  assert.match(css, /\.bottom-sheet\[open\]/);
  const rm = css.slice(css.lastIndexOf('@media (prefers-reduced-motion: reduce)'));
  assert.match(rm, /::backdrop/);
});
