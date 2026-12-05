import { writeFile } from 'node:fs/promises';
import { parseArgs } from 'node:util';
import { Client, ContractCallQuery, ContractExecuteTransaction, ContractFunctionParameters, Hbar, PrivateKey } from '@hiero-ledger/sdk';
import { idToEvm } from './agent.js';
import { HEDERA_ENTITY_ID } from './brief.js';
import { agentIdFromLogs, buildRegistrationFile, REGISTRY_EVM, REGISTRY_ID, toDataUri } from './erc8004.js';

const MIRROR = 'https://testnet.mirrornode.hedera.com/api/v1';
const REPO_URL = 'https://github.com/Pradeeppilotdev/HubX';

async function callBalanceOf(client, evm) {
  const params = new ContractFunctionParameters().addAddress(evm);
  const result = await new ContractCallQuery()
    .setContractId(REGISTRY_ID)
    .setGas(100_000)
    .setFunction('balanceOf', params)
    .execute(client);
  return Number(result.getUint256(0));
}

async function logsForTransaction(client, transactionId) {
  for (let attempt = 0; attempt < 15; attempt++) {
    const resultResponse = await fetch(`${MIRROR}/contracts/results/${encodeURIComponent(transactionId)}`);
    if (resultResponse.ok) {
      const resultBody = await resultResponse.json();
      if (resultBody.logs?.length) return resultBody.logs;
      // Fallback: register() returns the agentId as its call_result word.
      if (/^0x[0-9a-fA-F]{64}$/.test(resultBody.call_result ?? '')) {
        return [{ topics: [null, resultBody.call_result, null], fromCallResult: true }];
      }
    }
    await new Promise((resolve) => setTimeout(resolve, 2000));
  }
  throw new Error('Mirror Node did not return logs for the registration transaction');
}

try {
  const { values } = parseArgs({
    options: { 'dry-run': { type: 'boolean', default: false }, help: { type: 'boolean', short: 'h' } },
  });
  if (values.help) {
    console.log('Usage: npm run desk:register-agent [-- --dry-run]');
    console.log('Registers/updates the HubX trader agent in the ERC-8004 IdentityRegistry on Hedera testnet.');
  } else {
    const buyerId = process.env.HEDERA_BUYER_ID;
    if (!HEDERA_ENTITY_ID.test(buyerId)) throw new Error('Set HEDERA_BUYER_ID to the trader testnet account');
    if (!process.env.HEDERA_BUYER_KEY) throw new Error('Set HEDERA_BUYER_KEY');
    let buyerKey;
    try {
      buyerKey = PrivateKey.fromString(process.env.HEDERA_BUYER_KEY);
    } catch {
      throw new Error('Set HEDERA_BUYER_KEY to a valid testnet DER private key');
    }
    const evm = idToEvm(buyerId);
    const baseUrl = process.env.HUBX_PUBLIC_ORIGIN ?? process.env.HUBX_DESK_URL ?? REPO_URL;
    const common = {
      evmAddress: evm,
      baseUrl,
      ensName: process.env.HUBX_ENS_NAME || null,
      ledgerTopicId: HEDERA_ENTITY_ID.test(process.env.HEDERA_HCS_TOPIC_ID) ? process.env.HEDERA_HCS_TOPIC_ID : null,
    };

    const client = Client.forTestnet().setOperator(buyerId, buyerKey);
    try {
      const held = await callBalanceOf(client, evm);
      const uri0 = toDataUri(buildRegistrationFile(common));
      console.log(JSON.stringify({ registry: REGISTRY_EVM, chainId: 296, trader: buyerId, evm, heldAgentIds: held, dryRun: values['dry-run'], agentUriBytes: Buffer.byteLength(uri0) }, null, 2));
      if (values['dry-run']) {
        console.log('Dry run only; nothing sent.');
      } else {
        const txs = [];
        let agentId = process.env.HUBX_AGENT_ID ?? null;
        if (held === 0) {
          const params = new ContractFunctionParameters().addString(uri0);
          const tx = await new ContractExecuteTransaction()
            .setContractId(REGISTRY_ID)
            .setGas(3_000_000)
            .setMaxTransactionFee(Hbar.fromTinybars(300_000_000))
            .setFunction('register', params)
            .execute(client);
          const receipt = await tx.getReceipt(client);
          if (receipt.status.toString() !== 'SUCCESS') throw new Error(`register failed: ${receipt.status}`);
          const transactionId = tx.transactionId.toString();
          const logs = await logsForTransaction(client, transactionId);
          agentId = logs[0]?.fromCallResult ? BigInt(logs[0].topics[1]).toString() : agentIdFromLogs(logs, evm);
          txs.push({ call: 'register', transactionId, agentId });
          console.log(`Registered agentId ${agentId} (${transactionId})`);
        }
        if (!agentId) throw new Error('Trader owns an agentId but HUBX_AGENT_ID is not set; set it and rerun to update the URI');
        const uri1 = toDataUri(buildRegistrationFile({ ...common, agentId }));
        const params = new ContractFunctionParameters().addUint256(agentId).addString(uri1);
        const tx2 = await new ContractExecuteTransaction()
          .setContractId(REGISTRY_ID)
          .setGas(3_000_000)
          .setMaxTransactionFee(Hbar.fromTinybars(300_000_000))
          .setFunction('setAgentURI', params)
          .execute(client);
        const receipt2 = await tx2.getReceipt(client);
        if (receipt2.status.toString() !== 'SUCCESS') throw new Error(`setAgentURI failed: ${receipt2.status}`);
        txs.push({ call: 'setAgentURI', transactionId: tx2.transactionId.toString() });
        console.log(`Updated agentURI (${tx2.transactionId.toString()})`);

        const record = { registry: REGISTRY_EVM, contractId: REGISTRY_ID, chainId: 296, agentId, trader: buyerId, evm, baseUrl, txs, at: new Date().toISOString() };
        await writeFile(new URL('../../agent-registration.json', import.meta.url), `${JSON.stringify(record, null, 2)}\n`);
        console.log(JSON.stringify(record, null, 2));
      }
    } finally {
      client.close();
    }
  }
} catch (error) {
  console.error(`HubX ERC-8004 registration: ${error.message}`);
  process.exitCode = 1;
}
