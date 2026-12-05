#!/usr/bin/env python3
"""Read-only SaucerSwap pool versus independent oracle cross-check."""

import argparse
import datetime as dt
from decimal import Decimal
import json
import math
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
SUPRA_INDEX = {'HBAR': 432, 'USDC': 89, 'SAUCE': 425, 'HBARX': 427}
SUPRA_HBAR_QUOTED = {'SAUCE', 'HBARX'}
CHAINLINK = {
    'HBAR': '0xAF685FB45C12b92b5054ccb9313e135525F9b5d5',
    'USDC': '0x2b358642c7C37b6e400911e4FE41770424a7349F',
    'HBARX': '0xA40687d48DdE2Be4B7c06FF2564E85D06de343b8',
}
STABLES = {'USDC', 'USDT0'}
ANCHOR_TIGHT_PCT = 1.0  # Existing ordinary-token WARN boundary
VOL_CACHE_REFRESH_SECONDS = 3600
VOL_CACHE_MAX_SECONDS = 21600
VOL_LOOKBACK_SECONDS = 48 * 3600
MAX_LOG_PAGES = 120
MIN_ACTIVE_HOURS = 12
V2_SWAP_TOPIC = '0xc42079f94a6350d7e6235f29174924f928cc2ac818eb64fed8004e115fbcca67'
V1_SYNC_TOPIC = '0x1c411e9a96e071241c2f21f7726b17ae89e3cab4c78be50e062b03a9fffbbad1'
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
                 stale_limit_seconds=None, **extra):
    age = max(0, now - timestamp) if timestamp is not None else None
    if status is None:
        status = ('LIVE' if px is not None and age is not None
                  and stale_limit_seconds is not None and age <= stale_limit_seconds else 'STALE')
    return {'px': px, 'age_seconds': round(age, 1) if age is not None else None,
            'stale_limit_seconds': stale_limit_seconds,
            'status': status, 'detail': detail, **extra}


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
            if symbol in SUPRA_HBAR_QUOTED:
                raw[symbol]['raw_px'] = raw[symbol]['px']
                raw[symbol]['raw_age_seconds'] = raw[symbol]['age_seconds']
                raw[symbol]['raw_status'] = raw[symbol]['status']
                raw[symbol]['raw_quote'] = 'HBAR'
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
            if symbol == 'HBARX':
                result[symbol]['raw_px'] = result[symbol]['px']
                result[symbol]['raw_age_seconds'] = result[symbol]['age_seconds']
                result[symbol]['raw_status'] = result[symbol]['status']
                result[symbol]['raw_quote'] = 'HBAR'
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
        pools[pool_id] = {'id': pool_id, 'pair': pair,
                          'liquidity_usd': readings.get('liquidityUsd')}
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


def hourly_pool_volatility(pool, pool_data, decimals, now):
    """Calculate hourly closes from V2 Swap or V1 Sync logs, with no price API."""
    pool_id = pool['id']
    is_v1 = pool_data['source'] == 'V1 reserves'
    topic = V1_SYNC_TOPIC if is_v1 else V2_SWAP_TOPIC
    last_completed_hour = int(now // 3600) - 1
    upper = (last_completed_hour + 1) * 3600 - 1
    lower = upper - VOL_LOOKBACK_SECONDS
    close_by_hour = {}
    pages = events = 0
    def event_ratio(event):
        values = words(event['data'][2:])
        if is_v1:
            if len(values) < 2 or values[0] <= 0 or values[1] <= 0:
                return None
            token1_per_token0 = (values[1] / values[0]) * 10 ** (
                decimals[pool_data['token0']] - decimals[pool_data['token1']])
        else:
            if len(values) < 3 or values[2] <= 0:
                return None
            token1_per_token0 = (values[2] / 2 ** 96) ** 2 * 10 ** (
                decimals[pool_data['token0']] - decimals[pool_data['token1']])
        historical = {**pool_data, 'token1_per_token0': token1_per_token0}
        return ratio_of(historical, *pool['pair'])

    base = MIRROR + '/contracts/' + pool_id + '/results/logs?'
    if pool_id == '0.0.3964804':
        # Deep pool: one latest event per hour avoids thousands of surplus swaps.
        mode = 'hourly_latest_event'
        for hour in range(last_completed_hour - 47, last_completed_hour + 1):
            params = [('order', 'desc'), ('limit', '1'), ('topic0', topic),
                      ('timestamp', 'gte:' + str(hour * 3600)),
                      ('timestamp', 'lte:' + str((hour + 1) * 3600 - 1))]
            data = get_json(base + urllib.parse.urlencode(params))
            pages += 1
            for event in data.get('logs', []):
                events += 1
                ratio = event_ratio(event)
                if ratio is not None:
                    close_by_hour[hour] = ratio
    else:
        mode = 'paginated_events'
        params = [('order', 'desc'), ('limit', '100'), ('topic0', topic),
                  ('timestamp', 'gte:' + str(lower)), ('timestamp', 'lte:' + str(upper))]
        url = base + urllib.parse.urlencode(params)
        while url and pages < MAX_LOG_PAGES:
            data = get_json(url)
            pages += 1
            for event in data.get('logs', []):
                events += 1
                hour = int(float(event['timestamp']) // 3600)
                if hour in close_by_hour:
                    continue  # Descending results: first event is that hour's close.
                ratio = event_ratio(event)
                if ratio is not None:
                    close_by_hour[hour] = ratio
            next_path = (data.get('links') or {}).get('next')
            if next_path and not next_path.startswith('/api/v1/contracts/' + pool_id + '/results/logs?'):
                raise ValueError('unexpected Mirror Node pagination path')
            url = 'https://mainnet.mirrornode.hedera.com' + next_path if next_path else None
        if url:
            raise ValueError(f'log scan exceeded {MAX_LOG_PAGES} pages')
    if len(close_by_hour) < MIN_ACTIVE_HOURS:
        raise ValueError(f'only {len(close_by_hour)} active hours in 48h')
    first_hour, final_hour = min(close_by_hour), max(close_by_hour)
    closes = []
    last_price = None
    for hour in range(first_hour, final_hour + 1):
        last_price = close_by_hour.get(hour, last_price)
        closes.append(last_price)
    returns = [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes))]
    if len(returns) < MIN_ACTIVE_HOURS - 1:
        raise ValueError('insufficient hourly returns')
    return {'volatility_1h_pct': statistics.stdev(returns) * 100,
            'hourly_returns': len(returns), 'active_hours': len(close_by_hour),
            'events_scanned': events, 'requests': pages, 'scan_mode': mode,
            'event': 'V1 Sync' if is_v1 else 'V2 Swap',
            'first_hour_unix': first_hour * 3600, 'last_hour_unix': final_hour * 3600}


def read_volatility(root, pools, pool_data, decimals, now, write_cache):
    """Bounded-memory hourly ratio volatility from the Hedera Mirror Node."""
    cache_path = root / 'oracle/out/onchain-volatility-cache.json'
    cache = None
    try:
        cache = json.loads(cache_path.read_text())
    except (OSError, ValueError):
        pass
    if cache and 0 <= now - cache.get('fetched_at', 0) <= VOL_CACHE_REFRESH_SECONDS:
        return cache
    result = {'fetched_at': now, 'source': 'Hedera Mirror Node contract logs',
              'method': 'sample standard deviation of 48h hourly close log returns; carry forward no-swap hours',
              'pools': {}}
    for pool in pools:
        pool_id = pool['id']
        if pool_id not in pool_data:
            result['pools'][pool_id] = {'status': 'UNAVAILABLE', 'detail': 'pool price read failed'}
            continue
        try:
            result['pools'][pool_id] = {'status': 'LIVE', **hourly_pool_volatility(
                pool, pool_data[pool_id], decimals, now)}
        except Exception as exc:
            prior = (cache or {}).get('pools', {}).get(pool_id)
            if prior and prior.get('volatility_1h_pct') is not None and 0 <= now - cache['fetched_at'] <= VOL_CACHE_MAX_SECONDS:
                result['pools'][pool_id] = {**prior, 'status': 'CACHED_AFTER_FETCH_FAILURE',
                                            'detail': short_error(exc)}
            else:
                result['pools'][pool_id] = {'status': 'UNAVAILABLE', 'detail': short_error(exc)}
    if write_cache:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = cache_path.with_suffix('.json.tmp')
        temporary.write_text(json.dumps(result, indent=2) + '\n')
        temporary.replace(cache_path)
    return result


def live_usd_records(feeds, symbol):
    return [(name, record) for name, source in feeds.items()
            if (record := source.get(symbol)) and record['status'] == 'LIVE'
            and record.get('px') is not None]


def oracle_pair_ratio(a, b, feeds):
    """Return a single comparable b-per-a ratio and source ages."""
    if 'HBAR' in (a, b):
        other = b if a == 'HBAR' else a
        direct = []
        for name in ('supra', 'chainlink'):
            record = feeds[name].get(other, {})
            if (record.get('raw_status') == 'LIVE' and record.get('raw_px')
                    and record.get('raw_quote') == 'HBAR'):
                ratio = record['raw_px'] if a == other else 1 / record['raw_px']
                direct.append({'source': name, 'ratio': ratio,
                               'age_seconds': record['raw_age_seconds']})
        if direct:
            return {'ratio': statistics.median(x['ratio'] for x in direct),
                    'age_seconds': max(x['age_seconds'] for x in direct),
                    'sources': direct, 'attributed_token': other}
    if 'DOVU' in (a, b) or 'BONZO' in (a, b) or 'gib' in (a, b):
        return None  # These tokens have no approved independent oracle.
    a_records = live_usd_records(feeds, a)
    b_records = live_usd_records(feeds, b)
    if a == 'HBAR':
        a_records = [('chainlink', feeds['chainlink']['HBAR'])] if feeds['chainlink']['HBAR']['status'] == 'LIVE' else []
    if b == 'HBAR':
        b_records = [('chainlink', feeds['chainlink']['HBAR'])] if feeds['chainlink']['HBAR']['status'] == 'LIVE' else []
    if not a_records or not b_records:
        return None
    a_usd = statistics.median(record['px'] for _, record in a_records)
    b_usd = statistics.median(record['px'] for _, record in b_records)
    return {'ratio': a_usd / b_usd,
            'age_seconds': max(record['age_seconds'] for _, record in a_records + b_records),
            'sources': [{'source': name, 'asset': symbol, 'px_usd': record['px'],
                         'age_seconds': record['age_seconds']}
                        for symbol, records in ((a, a_records), (b, b_records))
                        for name, record in records],
            'attributed_token': None if set((a, b)) == STABLES else (b if a == 'HBAR' else a)}


def divergence_pct(pool_ratio_value, reference_ratio):
    return float((Decimal(str(pool_ratio_value)) / Decimal(str(reference_ratio)) - 1) * 100)


def make_pool_row(pool, pool_data, oracle, anchor, volatility):
    a, b = pool['pair']
    ratio = ratio_of(pool_data, a, b) if pool_data else None
    sample = volatility.get('pools', {}).get(pool['id'], {})
    row = {'pool_id': pool['id'], 'pair': f'{a}/{b}', 'token_ids': pool.get('token_ids'),
           'pool_ratio_b_per_a': ratio, 'pool_source': pool_data['source'] if pool_data else None,
           'oracle': 'none' if oracle is None else oracle,
           'oracle_ratio_b_per_a': oracle['ratio'] if oracle else None,
           'divergence_pct': divergence_pct(ratio, oracle['ratio']) if ratio and oracle else None,
           'attributed_token': None, 'volatility_1h_pct': sample.get('volatility_1h_pct'),
           'allowed_warn_pct': None, 'allowed_block_pct': None,
           'flag': 'NONE', 'reason': 'No independent oracle or comparable second pool'}
    if ratio is None:
        row['reason'] = 'Pool contract read failed'
        return row
    if oracle is None:
        return row
    if pool['id'] == '0.0.3964804':
        row['reason'] = 'Deep USDC/HBAR pool cross-checks the Chainlink HBAR anchor'
        row['flag'] = 'OK' if anchor['status'] == 'TIGHT' else 'ANCHOR_UNRESOLVED'
        return row
    if 'HBAR' in (a, b) and anchor['status'] != 'TIGHT':
        row['flag'] = 'UNATTRIBUTED'
        row['reason'] = 'HBAR anchor is not fresh and tight; token attribution withheld'
        return row
    row['attributed_token'] = oracle['attributed_token']
    stable_pair = a in STABLES and b in STABLES
    if stable_pair:
        warn, block = Decimal('0.30'), Decimal('0.50')
    else:
        vol_1h = sample.get('volatility_1h_pct')
        if vol_1h is None:
            row['reason'] = 'Measured 1-hour volatility unavailable; flag withheld'
            return row
        move = Decimal(str(vol_1h)) * Decimal(str(math.sqrt(oracle['age_seconds'] / 3600)))
        warn, block = Decimal('1.0') + move, Decimal('3.0') + move
    row['allowed_warn_pct'], row['allowed_block_pct'] = float(warn), float(block)
    magnitude = abs((Decimal(str(ratio)) / Decimal(str(oracle['ratio'])) - 1) * 100)
    if magnitude >= block:
        row['flag'] = 'BLOCK_SUGGESTED'
        row['reason'] = "pool ratio unreliable: don't trade/LP until it re-aligns"
    elif magnitude >= warn:
        row['flag'] = 'WARN'
        row['reason'] = f'Pool ratio off oracle by {magnitude:.2f}%'
    else:
        row['flag'] = 'OK'
        row['reason'] = f'Pool ratio within {warn:.2f}% age-adjusted allowance'
    return row


def check(root, write_cache=True):
    now = time.time()
    pools, token_ids, meme_symbols = discover(root)
    feeds = {'supra': read_supra(now), 'chainlink': read_chainlink(now)}
    symbols = set(token_ids) | set(meme_symbols)
    decimals, evm_addresses = {}, {}
    for symbol, token_id in token_ids.items():
        meta = get_json(MIRROR + '/tokens/' + token_id)
        decimals[symbol] = int(meta['decimals'])
        evm_addresses[symbol] = '0x' + format(int(token_id.split('.')[-1]), '040x')
    pool_data, pool_errors = {}, []
    for pool in pools:
        try:
            pool_data[pool['id']] = pool_ratio(pool, token_ids, decimals, evm_addresses)
        except Exception as exc:
            pool_errors.append({'pool_id': pool['id'], 'error': short_error(exc)})
    volatility = read_volatility(root, pools, pool_data, decimals, now, write_cache)
    deep = pool_data.get('0.0.3964804')
    hbar_feed = feeds['chainlink'].get('HBAR', {})
    usdc_oracle = median_oracle(feeds, 'USDC')
    anchor = {'status': 'UNRESOLVED', 'chainlink_hbar_usd': hbar_feed.get('px'),
              'chainlink_age_seconds': hbar_feed.get('age_seconds'),
              'deep_pool_id': '0.0.3964804', 'deep_pool_hbar_usd': None,
              'divergence_pct': None, 'tight_limit_pct': ANCHOR_TIGHT_PCT}
    if deep and hbar_feed.get('status') == 'LIVE' and usdc_oracle:
        implied = ratio_of(deep, 'HBAR', 'USDC') * usdc_oracle
        difference = divergence_pct(implied, hbar_feed['px'])
        anchor.update(deep_pool_hbar_usd=implied, divergence_pct=difference,
                      status='TIGHT' if abs(difference) < ANCHOR_TIGHT_PCT else 'LOOSE')
    rows = []
    for pool in pools:
        pool['token_ids'] = {symbol: token_ids.get(symbol) for symbol in pool['pair']}
        oracle = oracle_pair_ratio(*pool['pair'], feeds)
        rows.append(make_pool_row(pool, pool_data.get(pool['id']), oracle, anchor, volatility))
    # An unpriced token may be compared only with another pool for that same pair.
    for row in rows:
        if row['oracle'] != 'none' or row['pool_ratio_b_per_a'] is None:
            continue
        own_pool = next(pool for pool in pools if pool['id'] == row['pool_id'])
        peers = [p for p in pools if set(p['pair']) == set(own_pool['pair'])
                 and p['id'] in pool_data]
        peers = [p for p in peers if isinstance(p.get('liquidity_usd'), (int, float))
                 and p['liquidity_usd'] > 0]
        if len(peers) < 2:
            continue
        reference = max(peers, key=lambda p: p['liquidity_usd'])
        if reference['id'] == row['pool_id']:
            row['reason'] = 'Most-liquid pool is the peer reference; no independent oracle'
            continue
        reference_ratio = ratio_of(pool_data[reference['id']], *own_pool['pair'])
        row['oracle'] = 'none'
        row['reference_pool_id'] = reference['id']
        row['reference_pool_ratio_b_per_a'] = reference_ratio
        row['divergence_pct'] = divergence_pct(row['pool_ratio_b_per_a'], reference_ratio)
        row['allowed_warn_pct'], row['allowed_block_pct'] = 1.0, 3.0
        magnitude = abs(row['divergence_pct'])
        row['flag'] = ('BLOCK_SUGGESTED' if magnitude >= 3 else
                       'WARN' if magnitude >= 1 else 'OK')
        row['reason'] = f'Pool ratio differs from {reference["id"]} by {magnitude:.2f}%'
    rows.sort(key=lambda row: row['pool_id'])
    return {'generated_at': dt.datetime.now(dt.timezone.utc).isoformat(),
            'thresholds_pct': {'normal_warn': 1.0, 'normal_block': 3.0,
                               'stable_warn': 0.3, 'stable_block': 0.5},
            'heartbeat_margin': HEARTBEAT_MARGIN,
            'hbar_anchor': anchor, 'volatility': volatility,
            'coverage': {symbol: {source: feeds[source].get(symbol, {'status': 'NOT_LISTED'})
                                 for source in feeds} for symbol in sorted(symbols)},
            'pool_errors': pool_errors, 'pools': rows}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, default=ROOT_DEFAULT)
    parser.add_argument('--stdout', action='store_true', help='print JSON instead of writing output')
    args = parser.parse_args()
    output = check(args.root, write_cache=not args.stdout)
    rendered = json.dumps(output, indent=2, allow_nan=False) + '\n'
    if args.stdout:
        sys.stdout.write(rendered)
    else:
        destination = args.root / 'oracle/out/oracle.json'
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_suffix('.json.tmp')
        temporary.write_text(rendered)
        temporary.replace(destination)
        print(f'{destination}: {len(output["pools"])} pool checks', file=sys.stderr)


if __name__ == '__main__':
    main()
