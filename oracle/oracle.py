#!/usr/bin/env python3
"""Read-only SaucerSwap pool versus independent oracle cross-check."""

import argparse
import datetime as dt
from decimal import Decimal
import json
import statistics
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT_DEFAULT = Path('/home/ubuntu/hubx')
MIRROR = 'https://mainnet.mirrornode.hedera.com/api/v1'
RPC = 'https://mainnet.hashio.io/api'
SUPRA = '0xD02cc7a670047b6b012556A88e275c685d25e0c9'
SUPRA_INDEX = {'HBAR': 432, 'USDC': 89,
               'SAUCE': 425, 'HBARX': 427, 'DOVU': 429}
SUPRA_HBAR_QUOTED = {'SAUCE', 'HBARX', 'DOVU'}
PYTH_IDS = {
    'HBAR': '3728e591097635310e6341af53db8b7ee42da9b3a8d918f9463ce9cca886dfbd',
    'USDC': 'eaa020c61cc479712813461ce153894a96a6c00b21ed0cfc2798d1f9a9e9c94a',
    'USDT0': 'cfc1303ea9f083b1b4f99e1369fb9d2611f3230d5ea33a6abf2f86071c089fdc',
}
CHAINLINK = {
    'HBAR': '0xAF685FB45C12b92b5054ccb9313e135525F9b5d5',
    'USDC': '0x2b358642c7C37b6e400911e4FE41770424a7349F',
    'HBARX': '0xA40687d48DdE2Be4B7c06FF2564E85D06de343b8',
}
COINGECKO = {'HBAR': 'hedera-hashgraph', 'USDC': 'usd-coin', 'USDT0': 'usdt0'}
STABLES = {'USDC', 'USDT0'}
MAX_AGE = 300
SUPRA_HEARTBEAT = 3600  # Supra's published Hedera push frequency
HEARTBEAT_MARGIN = 1.10
CHAINLINK_DIRECTORY = 'https://reference-data-directory.vercel.app/feeds-hedera-mainnet.json'
USER_AGENT = 'HubXOracle/1.0 (read-only)'


def get_json(url, data=None):
    req = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None,
                                 headers={'User-Agent': USER_AGENT, 'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=15) as response:
        return json.load(response)


def call(to, selector, arg=None):
    payload = selector + (format(arg, '064x') if arg is not None else '')
    result = get_json(RPC, {'jsonrpc': '2.0', 'method': 'eth_call',
                            'params': [{'to': to, 'data': payload}, 'latest'], 'id': 1})
    if 'error' in result or not result.get('result') or result['result'] == '0x':
        raise ValueError(str(result.get('error', 'empty contract result')))
    return result['result'][2:]


def words(hexdata):
    return [int(hexdata[i:i + 64], 16) for i in range(0, len(hexdata), 64)]


def short_error(exc):
    return str(exc).splitlines()[0][:180]


def heartbeat_limit(seconds):
    return seconds * 11 // 10


def price_record(px=None, timestamp=None, now=None, status=None, detail=None,
                 stale_limit_seconds=MAX_AGE, **extra):
    age = max(0, now - timestamp) if timestamp is not None else None
    if status is None:
        status = ('LIVE' if px is not None and age is not None
                  and age <= stale_limit_seconds else 'STALE')
    return {'px': px, 'age_seconds': round(age, 1) if age is not None else None,
            'stale_limit_seconds': stale_limit_seconds,
            'status': status, 'detail': detail, **extra}


def read_pyth(now):
    # Hermes listing is free, but the live-price endpoint may demand an API key.
    result = {}
    for symbol, feed_id in PYTH_IDS.items():
        try:
            listing = get_json('https://hermes.pyth.network/v2/price_feeds?query=' + symbol)
            exists = any(x.get('id') == feed_id for x in listing)
            if not exists:
                result[symbol] = price_record(now=now, status='NOT_LISTED')
                continue
            url = 'https://hermes.pyth.network/v2/updates/price/latest?' + urllib.parse.urlencode({'ids[]': feed_id})
            parsed = get_json(url)['parsed'][0]['price']
            px = int(parsed['price']) * 10 ** int(parsed['expo'])
            conf = int(parsed['conf']) * 10 ** int(parsed['expo'])
            ts = int(parsed['publish_time'])
            status = 'UNRELIABLE_CONFIDENCE' if px <= 0 or conf / px > 0.01 else None
            result[symbol] = price_record(px, ts, now, status, confidence=conf,
                                          confidence_pct=100 * conf / px if px > 0 else None,
                                          feed_id=feed_id)
        except Exception as exc:
            result[symbol] = price_record(now=now, status='UNAVAILABLE',
                                          detail=short_error(exc), feed_id=feed_id)
    return result


def read_supra(now):
    raw = {}
    for symbol, index in SUPRA_INDEX.items():
        try:
            w = words(call(SUPRA, '0x89b94ea2', index))
            if len(w) < 4 or w[2] == 0 or w[3] == 0 or w[1] > 30:
                raise ValueError('feed returned no usable price')
            ts = w[2] / 1000 if w[2] > 10 ** 11 else w[2]
            raw[symbol] = price_record(w[3] / 10 ** w[1], ts, now,
                                       stale_limit_seconds=heartbeat_limit(SUPRA_HEARTBEAT),
                                       heartbeat_seconds=SUPRA_HEARTBEAT, index=index,
                                       quote='HBAR' if symbol in SUPRA_HBAR_QUOTED else 'USD')
        except Exception as exc:
            raw[symbol] = price_record(now=now, status='UNAVAILABLE',
                                       detail=short_error(exc), index=index,
                                       stale_limit_seconds=heartbeat_limit(SUPRA_HEARTBEAT),
                                       heartbeat_seconds=SUPRA_HEARTBEAT)
    for symbol in SUPRA_HBAR_QUOTED:
        feed, hbar = raw[symbol], raw['HBAR']
        if feed['status'] == 'LIVE' and hbar['status'] == 'LIVE':
            feed['px'] *= hbar['px']
            feed['age_seconds'] = max(feed['age_seconds'], hbar['age_seconds'])
            feed['quote'] = 'USD (same-provider HBAR/USD conversion)'
        else:
            feed['raw_px'] = feed['px']
            feed['raw_quote'] = 'HBAR'
            feed['px'] = None
            if feed['status'] == 'LIVE':
                feed['status'] = 'ANCHOR_UNAVAILABLE'
            feed['detail'] = 'Supra HBAR/USD anchor is not fresh' if hbar['status'] != 'LIVE' else feed['detail']
    return raw


def read_chainlink(now):
    result = {}
    try:
        directory = get_json(CHAINLINK_DIRECTORY)
        heartbeats = {item['proxyAddress'].lower(): int(item['heartbeat']) for item in directory
                      if item.get('proxyAddress') and item.get('heartbeat')}
    except Exception as exc:
        return {symbol: price_record(now=now, status='UNAVAILABLE', address=address,
                                     detail='Chainlink heartbeat directory unavailable: ' + short_error(exc))
                for symbol, address in CHAINLINK.items()}
    for symbol, address in CHAINLINK.items():
        try:
            heartbeat = heartbeats.get(address.lower())
            if not heartbeat:
                raise ValueError('feed heartbeat missing from Chainlink directory')
            decimal = words(call(address, '0x313ce567'))[0]
            round_data = words(call(address, '0xfeaf968c'))
            answer = round_data[1]
            if answer >= 2 ** 255:
                answer -= 2 ** 256
            if answer <= 0 or round_data[3] == 0 or decimal > 30:
                raise ValueError('invalid round data')
            result[symbol] = price_record(answer / 10 ** decimal, round_data[3], now,
                                          address=address,
                                          stale_limit_seconds=heartbeat_limit(heartbeat),
                                          heartbeat_seconds=heartbeat,
                                          quote='HBAR' if symbol == 'HBARX' else 'USD')
        except Exception as exc:
            result[symbol] = price_record(now=now, status='UNAVAILABLE',
                                          detail=short_error(exc), address=address,
                                          stale_limit_seconds=(heartbeat_limit(heartbeat)
                                                               if heartbeat else None),
                                          heartbeat_seconds=heartbeat)
    feed, hbar = result['HBARX'], result['HBAR']
    if feed['status'] == 'LIVE' and hbar['status'] == 'LIVE':
        feed['px'] *= hbar['px']
        feed['age_seconds'] = max(feed['age_seconds'], hbar['age_seconds'])
        feed['quote'] = 'USD (same-provider HBAR/USD conversion)'
    else:
        feed['raw_px'] = feed['px']
        feed['raw_quote'] = 'HBAR'
        feed['px'] = None
        if feed['status'] == 'LIVE':
            feed['status'] = 'ANCHOR_UNAVAILABLE'
        if hbar['status'] != 'LIVE':
            feed['detail'] = 'Chainlink HBAR/USD anchor is not fresh'
    return result


def read_coingecko(now):
    result = {}
    try:
        ids = ','.join(COINGECKO.values())
        data = get_json('https://api.coingecko.com/api/v3/simple/price?' +
                        urllib.parse.urlencode({'ids': ids, 'vs_currencies': 'usd',
                                                'include_last_updated_at': 'true'}))
        for symbol, coin_id in COINGECKO.items():
            item = data.get(coin_id, {})
            if not item.get('usd') or not item.get('last_updated_at'):
                result[symbol] = price_record(now=now, status='UNAVAILABLE', detail='coin not returned')
            else:
                result[symbol] = price_record(item['usd'], item['last_updated_at'], now,
                                              coin_id=coin_id)
    except Exception as exc:
        for symbol in COINGECKO:
            result[symbol] = price_record(now=now, status='UNAVAILABLE', detail=short_error(exc))
    return result


def discover(root):
    routes = json.loads((root / 'routes/out/routes.json').read_text())
    memes = json.loads((root / 'meme-hedera/out/verdicts.json').read_text())
    pools = {}
    token_ids = {}
    for entry in routes:
        readings = entry.get('readings') or {}
        pool_id = readings.get('poolId')
        pair = entry.get('asset', '').split('/')
        if not pool_id or len(pair) != 2:
            continue
        for symbol, risk in (readings.get('tokenRisks') or {}).items():
            if risk.get('tokenId'):
                token_ids[symbol] = risk['tokenId']
        pools[pool_id] = {'id': pool_id, 'pair': pair}
    meme_symbols = {entry.get('asset') for entry in memes if entry.get('asset')}
    return list(pools.values()), token_ids, meme_symbols


def pool_ratio(pool, token_ids, decimals, evm_addresses):
    pool_id = pool['id']
    address = get_json(MIRROR + '/contracts/' + pool_id).get('evm_address')
    if not address:
        raise ValueError('pool has no EVM address')
    t0 = '0x' + format(words(call(address, '0x0dfe1681'))[0], '040x')
    t1 = '0x' + format(words(call(address, '0xd21220a7'))[0], '040x')
    symbols = pool['pair']
    by_evm = {evm_addresses[s].lower(): s for s in symbols}
    if t0.lower() not in by_evm or t1.lower() not in by_evm:
        raise ValueError(f'pool token addresses do not match route pair: {t0}, {t1}')
    s0, s1 = by_evm[t0.lower()], by_evm[t1.lower()]
    try:
        sqrt = words(call(address, '0x3850c7bd'))[0]
        if sqrt == 0:
            raise ValueError('zero sqrtPriceX96')
        ratio = (sqrt / 2 ** 96) ** 2 * 10 ** (decimals[s0] - decimals[s1])
        version = 'V2 slot0'
    except Exception:
        reserve = words(call(address, '0x0902f1ac'))
        if len(reserve) < 2 or reserve[0] == 0 or reserve[1] == 0:
            raise ValueError('zero V1 reserves')
        ratio = (reserve[1] / reserve[0]) * 10 ** (decimals[s0] - decimals[s1])
        version = 'V1 reserves'
    return {'token0': s0, 'token1': s1, 'token1_per_token0': ratio, 'source': version,
            'address': address}


def ratio_of(pool_data, base, quote):
    if pool_data['token0'] == base and pool_data['token1'] == quote:
        return pool_data['token1_per_token0']
    if pool_data['token1'] == base and pool_data['token0'] == quote:
        return 1 / pool_data['token1_per_token0']
    raise ValueError('pair mismatch')


def median_oracle(feeds, symbol):
    usable = [feed[symbol]['px'] for feed in feeds.values()
              if symbol in feed and feed[symbol]['status'] == 'LIVE' and feed[symbol]['px'] is not None]
    return statistics.median(usable) if usable else None


def check(root):
    now = time.time()
    pools, token_ids, meme_symbols = discover(root)
    feeds = {'pyth': read_pyth(now), 'supra': read_supra(now),
             'chainlink': read_chainlink(now), 'coingecko': read_coingecko(now)}
    symbols = set(token_ids) | set(meme_symbols)
    oracle_medians = {symbol: median_oracle(feeds, symbol) for symbol in symbols}
    decimals, evm_addresses = {}, {}
    for symbol, token_id in token_ids.items():
        meta = get_json(MIRROR + '/tokens/' + token_id)
        decimals[symbol] = int(meta['decimals'])
        evm_addresses[symbol] = '0x' + format(int(token_id.split('.')[-1]), '040x')
    rows, pool_errors = [], []
    for pool in pools:
        a, b = pool['pair']
        try:
            p = pool_ratio(pool, token_ids, decimals, evm_addresses)
        except Exception as exc:
            pool_errors.append({'pool_id': pool['id'], 'error': short_error(exc)})
            for symbol in (a, b):
                rows.append(make_row(symbol, token_ids.get(symbol), pool['id'], None, None,
                                     feeds, oracle_medians, reason='Pool read failed: ' + short_error(exc)))
            continue
        # Price each side only when its opposite asset has an independent USD anchor.
        for symbol, quote in ((a, b), (b, a)):
            anchor = oracle_medians.get(quote)
            px = ratio_of(p, symbol, quote) * anchor if anchor is not None else None
            reason = None if px is not None else f'No fresh independent {quote}/USD anchor'
            rows.append(make_row(symbol, token_ids.get(symbol), pool['id'], px, p['source'],
                                 feeds, oracle_medians, reason=reason))
    for symbol in sorted(meme_symbols - set(token_ids)):
        rows.append(make_row(symbol, None, None, None, None, feeds, oracle_medians,
                             reason='Meme verdict has no pool or token ID'))
    rows.sort(key=lambda r: (r['symbol'], r['pool_id'] or ''))
    return {'generated_at': dt.datetime.now(dt.timezone.utc).isoformat(),
            'thresholds_pct': {'normal_warn': 1.0, 'normal_block': 3.0,
                               'stable_warn': 0.3, 'stable_block': 0.5},
            'continuous_source_max_age_seconds': MAX_AGE,
            'heartbeat_margin': HEARTBEAT_MARGIN,
            'coverage': {symbol: {source: feeds[source].get(symbol, {'status': 'NOT_LISTED'})
                                 for source in feeds} for symbol in sorted(symbols)},
            'pool_errors': pool_errors, 'tokens': rows}


def make_row(symbol, token_id, pool_id, px, pool_source, feeds, medians, reason=None):
    oracle = medians.get(symbol)
    divergence_exact = ((Decimal(str(px)) / Decimal(str(oracle)) - 1) * 100
                        if px is not None and oracle else None)
    divergence = float(divergence_exact) if divergence_exact is not None else None
    if divergence is None:
        flag = 'NONE'
        reason = reason or ('No fresh independent oracle' if oracle is None else 'Pool price unavailable')
    else:
        magnitude = abs(divergence_exact)
        block = Decimal('0.5') if symbol in STABLES else Decimal('3.0')
        warn = Decimal('0.3') if symbol in STABLES else Decimal('1.0')
        if magnitude >= block:
            flag = 'BLOCK_SUGGESTED'
            reason = "pool price unreliable: don't trade/LP until it re-aligns"
        elif magnitude >= warn:
            flag = 'WARN'
            reason = f'pool off oracle by {magnitude:.2f}%'
        else:
            flag = 'OK'
            reason = f'Pool within {warn:.2f}% of oracle'
    return {'token_id': token_id, 'symbol': symbol, 'pool_id': pool_id,
            'pool_px': px, 'pool_source': pool_source,
            'oracles': {name: data.get(symbol, {'status': 'NOT_LISTED', 'px': None,
                                               'age_seconds': None}) for name, data in feeds.items()},
            'oracle': 'none' if oracle is None else 'median', 'oracle_px': oracle,
            'divergence_pct': divergence, 'flag': flag, 'reason': reason}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, default=ROOT_DEFAULT)
    parser.add_argument('--stdout', action='store_true', help='print JSON instead of writing output')
    args = parser.parse_args()
    output = check(args.root)
    rendered = json.dumps(output, indent=2, allow_nan=False) + '\n'
    if args.stdout:
        sys.stdout.write(rendered)
    else:
        destination = args.root / 'oracle/out/oracle.json'
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_suffix('.json.tmp')
        temporary.write_text(rendered)
        temporary.replace(destination)
        print(f'{destination}: {len(output["tokens"])} token/pool checks', file=sys.stderr)


if __name__ == '__main__':
    main()
