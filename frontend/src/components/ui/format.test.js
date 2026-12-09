import { test } from 'node:test';
import assert from 'node:assert/strict';
import { inr, inrPaise, pct, tone, compactInr, points, productLabel } from './format.js';

test('inr groups the Indian way', () => {
  assert.equal(inr(409205), '₹4,09,205');
  assert.equal(inr(-1500, { sign: true }), '-₹1,500');
  assert.equal(inr(1500, { sign: true }), '+₹1,500');
  assert.equal(inr(null), '—');
});

test('compactInr uses L and Cr', () => {
  assert.equal(compactInr(409205), '₹4.09L');
  assert.equal(compactInr(12000000), '₹1.2Cr');
  assert.equal(compactInr(8500), '₹8,500');
  assert.equal(compactInr(18.64e12), '₹18.6 lakh Cr'); // a large company's market cap
});

test('pct and tone', () => {
  assert.equal(pct(0.0165, { sign: true }), '+1.65%');
  assert.equal(pct(-0.02), '-2.00%');
  assert.equal(pct(0.1, { dp: 0 }), '10%');
  assert.equal(tone(-1), 'loss');
  assert.equal(tone(2), 'gain');
  assert.equal(tone(0), 'neutral');
});

test('points: en-IN, up to 2 dp, optional sign', () => {
  assert.equal(points(24812.5, { sign: true }), '+24,812.5');
  assert.equal(points(-12.345), '-12.35');
  assert.equal(points(null), '—');
  assert.equal(points(0, { sign: true }), '0');
});

test('inrPaise: a share price move to the paise, signed', () => {
  assert.equal(inrPaise(1.9, { sign: true }), '+₹1.90');
  assert.equal(inrPaise(-1234.5, { sign: true }), '-₹1,234.50');
  assert.equal(inrPaise(0, { sign: true }), '₹0.00');
  assert.equal(inrPaise(null), '—');
});

test('productLabel names broker products', () => {
  assert.equal(productLabel('CNC'), 'Delivery');
  assert.equal(productLabel('MIS'), 'Intraday');
  assert.equal(productLabel('NRML'), 'Carry forward');
  assert.equal(productLabel('MTF'), 'Margin (MTF)');
  assert.equal(productLabel('XYZ'), 'XYZ');
  assert.equal(productLabel(null), '');
});
