import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const read = (p) => readFileSync(new URL(p, import.meta.url), 'utf8');
const page = read('./Ideas.jsx');
const list = read('../components/ideas/PickList.jsx');
const hero = read('../components/ideas/PickHero.jsx');
const pickBar = read('../components/ideas/PickBar.jsx');
const detail = read('./IdeaDetail.jsx');
const hold = read('../components/ideas/HoldingActions.jsx');
const ideas = read('../utils/ideas.js');

test('one page, two lanes: holdings first, then new picks; no sub-tabs', () => {
  assert.doesNotMatch(page, /<Tabs\b/);
  assert.ok(page.indexOf('title="Decide on your holdings"') < page.indexOf('title="New picks"'));
  assert.match(page, /<Lane id="holdings"/);
  assert.match(page, /<Lane id="picks"/);
});

test('the Hero is the picks forward record, labelled paper and not advice', () => {
  assert.match(page, /<Hero\b[\s\S]*label="Picks that beat NIFTY"/);
  assert.match(page, /rec\.beat_nifty_rate/);
  assert.match(page, /of \{FORWARD_NEEDED\}/);
  assert.match(page, /Paper record · not advice/);
  assert.match(page, /kind="paper"/);
});

test('both lanes keep loading, error and empty states, and the admin gate is kept', () => {
  assert.match(page, /Could not load your holdings alerts\./);
  assert.match(page, /Could not load ideas\./);
  assert.match(page, /<Empty[^>]*action=/);
  assert.match(hold, /You're clear\./);
  assert.match(page, /role === 'admin'/);
});

test('top pick card, compact rows that open in place with the plan and the actions', () => {
  assert.match(list, /<PickHero idea=\{hero\}/);
  assert.match(list, /statusOf\(i\)\?\.kind !== 'alert'/);
  assert.match(list, /pickStatus\(idea, \{ news: news\?\.\[key\], results: results\?\.\[key\] \}\)/);
  assert.match(list, /aria-expanded=\{open\}/);
  assert.match(hero, /idea\.side/);
  assert.match(hero, /% up/);
  assert.match(hero, /<LevelsLine /);
  assert.match(hero, /<PickBar [^>]*broken=/);
  assert.match(hero, /to=\{ideaPath\(idea\.id\)\}/);
  assert.match(page, /onChanged=\{fresh\.reload\}/);
});

test('picks best first, C folded behind a toggle, the hold rule stated once', () => {
  assert.match(list, /rankPicks\(items\)/);
  assert.match(list, /aria-expanded=\{showUnproven\}/);
  assert.match(list, /C: no edge yet/);
  assert.match(list, /No proven setup has fired right now/);
  assert.match(list, /hold to the due date/);
});

test('a pick already under its stop says so before anything else', () => {
  assert.match(ideas, /idea\.priceNow < idea\.stop\) return \{ label: 'Below stop', kind: 'alert' \}/);
  assert.match(ideas, /priceNow: typeof p\.price_now === 'number'/);
});

test('holdings lane: one row per stock with the stamp; a tap opens signals, Later and the row\'s own dismiss', () => {
  assert.match(hold, /triageHoldings\(actions\)/);
  assert.match(hold, /<Stamp side=\{b\.primary\.label\}/);
  assert.match(hold, /aria-expanded=\{open\}/);
  assert.match(hold, /const b = holdingButtons\(lead\)/);
  assert.match(hold, /\{b\.dismiss\}/);
  assert.match(hold, /`\$\{b\.later\}: hide for 7 days`/);
  assert.match(hold, /<ReadLink action=\{a\.action\} \/>/);
  assert.match(hold, /for your information/);
});

test('Skip / Buy live on the idea page', () => {
  assert.match(detail, /<PickBar idea=\{idea\} onDone=\{done\} broken=/);
});

test('PickBar: Skip dismisses, Buy opens the order ticket at the pick levels', () => {
  assert.match(pickBar, /api\.post\(endpoints\.picks\.dismiss\(parseIdeaId\(idea\.id\)\.key\)\)/);
  assert.match(pickBar, /<OrderTicket symbol=\{idea\.symbol\} side="BUY" lastPrice=\{idea\.priceNow \?\? idea\.entry\} limitPrice=\{broken \? undefined : idea\.entryZone\?\.\[1\]\}/);
  assert.match(pickBar, /disabled=\{busy\}>Buy<\/Button>/);
  assert.match(pickBar, /variant=\{broken \? 'secondary' : 'primary'\}/); // quieter once the stop broke
});

test('the Experimental label stays on both lanes and the pick rows rise', () => {
  assert.equal((page.match(/<Experimental/g) || []).length, 2);
  assert.match(list, /className="rise /);
  assert.match(list, /'--i': index/);
});
