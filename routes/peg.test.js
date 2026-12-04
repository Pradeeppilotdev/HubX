import assert from 'node:assert/strict';
import test from 'node:test';
import { pegReading } from './peg.js';

test('stablecoin peg thresholds include their boundary values on either side of $1', () => {
  for (const price of [1.0029, 0.9971]) assert.equal(pegReading({ priceUsd: price }).status, 'OK');
  for (const price of [1.003, 0.997, 1.0049, 0.9951]) assert.equal(pegReading({ priceUsd: price }).status, 'WARNING');
  for (const price of [1.005, 0.995]) assert.equal(pegReading({ priceUsd: price }).status, 'BLOCK');
  assert.equal(pegReading({ priceUsd: null }).status, 'UNRESOLVED');
});
