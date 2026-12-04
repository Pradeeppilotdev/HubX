const POOL_EVENTS = {
  v1: {
    // Swap(address,uint256,uint256,uint256,uint256,address)
    '0xd78ad95fa46c994b6551d0da85fc275fe613ce37657fb8d5e3d130840159d822': 'swap',
    // Mint(address,uint256,uint256)
    '0x4c209b5fc8ad50758f13e2e1088ba56a560dff690a1c6fef26394f4c03821c4f': 'mint',
    // Burn(address,uint256,uint256,address)
    '0xdccd412f0b1252819cb1fd330b93224ca42612892bb3f4f789976e6d81936496': 'burn',
  },
  v2: {
    // Swap(address,address,int256,int256,uint160,uint128,int24)
    '0xc42079f94a6350d7e6235f29174924f928cc2ac818eb64fed8004e115fbcca67': 'swap',
    // Mint(address,address,int24,int24,uint128,uint256,uint256)
    '0x7a53080ba414158be7ec69b987b5fb7d07dee101fe85488f0853ae16239d0bde': 'mint',
    // Burn(address,int24,int24,uint128,uint256,uint256)
    '0x0c396cd989a39f4459b5fa1aed6a9a8dcdbc45908acfd67e028cd568da98982c': 'burn',
  },
};

function decodeAmounts(version, type, words) {
  if (version === 'v1' && type === 'swap') {
    const [inA, inB, outA, outB] = words;
    return [inA - outA, inB - outB];
  }
  if (type === 'swap') {
    return words.slice(0, 2).map((word) => BigInt.asIntN(256, word));
  }
  const offset = version === 'v1' ? 0 : type === 'mint' ? 2 : 1;
  const amounts = words.slice(offset, offset + 2);
  return type === 'burn' ? amounts.map((amount) => -amount) : amounts;
}

export function decodePoolLog(pool, log) {
  const type = POOL_EVENTS[pool.version][log.topics?.[0]?.toLowerCase()];
  if (!type) return null;

  const wordCount = pool.version === 'v1'
    ? { swap: 4, mint: 2, burn: 2 }[type]
    : { swap: 5, mint: 4, burn: 3 }[type];
  const data = log.data?.match(/^0x([a-f\d]+)$/i)?.[1];
  if (data?.length !== wordCount * 64) {
    throw new Error(`Invalid ${pool.version} ${type} log from pool ${pool.contractId} at ${log.timestamp}`);
  }
  const words = data.match(/.{64}/g).map((word) => BigInt(`0x${word}`));
  const [deltaA, deltaB] = decodeAmounts(pool.version, type, words);
  const sold = deltaA > 0n && deltaB < 0n ? pool.tokenA : deltaB > 0n && deltaA < 0n ? pool.tokenB : null;
  const bought = sold === pool.tokenA ? pool.tokenB : sold === pool.tokenB ? pool.tokenA : null;
  const soldAmount = sold === pool.tokenA ? deltaA : deltaB;

  return {
    type,
    timestamp: log.timestamp,
    logIndex: log.index,
    transactionHash: log.transaction_hash ?? null,
    deltaA: deltaA.toString(),
    deltaB: deltaB.toString(),
    ...(type === 'swap' && {
      soldTokenId: sold?.id ?? null,
      boughtTokenId: bought?.id ?? null,
      notionalUsdAtSnapshotPrice: sold?.priceUsd == null
        ? null
        : (Number(soldAmount) / 10 ** sold.decimals) * sold.priceUsd,
    }),
  };
}
