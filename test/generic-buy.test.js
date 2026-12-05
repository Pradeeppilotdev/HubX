import assert from 'node:assert/strict';
import { test } from 'node:test';
import { decodePaymentSignatureHeader, encodePaymentRequiredHeader, encodePaymentResponseHeader } from '@x402/core/http';
import { buyX402Resource } from '../src/desk/generic-buy.js';

const offer = {
  scheme: 'exact',
  network: 'hedera:testnet',
  asset: '0.0.429274',
  amount: '3000',
  payTo: '0.0.11716689',
  maxTimeoutSeconds: 300,
  extra: { feePayer: '0.0.7162784' },
};

test('generic buyer pays a capped external x402 offer and sends the idempotency key', async () => {
  const seen = [];
  const result = await buyX402Resource({
    signer: {
      accountId: '0.0.500',
      async createPartiallySignedTransferTransaction(accepted) {
        assert.equal(accepted.amount, '3000');
        return 'fixture-transfer';
      },
    },
    url: 'https://api.rhizo.reza.dev/v1/chat/completions',
    method: 'POST',
    body: { model: 'm', messages: [{ role: 'user', content: 'hi' }] },
    maxAmountAtomic: '10000',
    idempotencyKey: 'test-key-1',
    async fetchImpl(url, options) {
      seen.push({ url: String(url), options });
      const headers = new Headers(options.headers);
      assert.equal(headers.get('idempotency-key'), 'test-key-1');
      if (seen.length === 1) {
        assert.equal(headers.get('payment-signature'), null);
        return new Response(null, {
          status: 402,
          headers: {
            'PAYMENT-REQUIRED': encodePaymentRequiredHeader({
              x402Version: 2,
              resource: { url: 'https://api.rhizo.reza.dev/v1/chat/completions' },
              accepts: [offer],
            }),
          },
        });
      }
      assert.equal(decodePaymentSignatureHeader(headers.get('payment-signature')).payload.transaction, 'fixture-transfer');
      assert.equal(options.body, JSON.stringify({ model: 'm', messages: [{ role: 'user', content: 'hi' }] }));
      return Response.json(
        { choices: [{ message: { content: 'because fees beat IL' } }] },
        {
          headers: {
            'PAYMENT-RESPONSE': encodePaymentResponseHeader({
              success: true,
              network: 'hedera:testnet',
              transaction: '0.0.7162784@1796400000.000000001',
              amount: '3000',
            }),
          },
        },
      );
    },
  });
  assert.equal(result.charged, true);
  assert.equal(result.amountAtomic, '3000');
  assert.equal(result.resource.choices[0].message.content, 'because fees beat IL');
  assert.equal(seen.length, 2);
});

test('generic buyer refuses offers above the spend cap before signing', async () => {
  let signerCalls = 0;
  await assert.rejects(buyX402Resource({
    signer: {
      accountId: '0.0.500',
      async createPartiallySignedTransferTransaction() { signerCalls++; return 'x'; },
    },
    url: 'https://api.rhizo.reza.dev/v1/chat/completions',
    method: 'POST',
    body: {},
    maxAmountAtomic: '1000',
    async fetchImpl() {
      return new Response(null, {
        status: 402,
        headers: {
          'PAYMENT-REQUIRED': encodePaymentRequiredHeader({
            x402Version: 2,
            resource: { url: 'https://api.rhizo.reza.dev/v1/chat/completions' },
            accepts: [offer],
          }),
        },
      });
    },
  }), /No acceptable/);
  assert.equal(signerCalls, 0);
});
