import { createPublicClient, http } from 'viem';
import { sepolia } from 'viem/chains';
import { getEnsText } from 'viem/ens';
const client = createPublicClient({ chain: sepolia, transport: http('https://ethereum-sepolia-rpc.publicnode.com') });
const UR = '0xeEeEEEeE14D718C2B47D9923Deab1335E144EeEe';
console.log('paidby.api =', await getEnsText(client, { name: 'paidby.eth', key: 'paidby.api', universalResolverAddress: UR }));
console.log('hedera.account =', await getEnsText(client, { name: 'paidby.eth', key: 'hedera.account', universalResolverAddress: UR }));
