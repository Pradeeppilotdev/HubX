# Uniswap Trading API: build notes (HubX eth-trading)

Honest notes from wiring the Trading API into a read-only signal service: one 2-minute cycle, about 150 Ethereum
mainnet tokens, quotes only, nothing signed or sent. Written as we went, 2026-12-05.

## What we use it for

- `POST https://trade-api.gateway.uniswap.org/v1/quote`, header `x-api-key`, chain 1.
- `type: EXACT_INPUT`, native ETH in (`0x000…000`) or USDC in, the token out.
- `protocols: ["V2","V3","V4"]` and `routingPreference: "BEST_PRICE"`, so routing is always `CLASSIC`.
- For each tradeable token: $100 and $1,000 quotes, plus a bracket and bisection to find the largest buy under 2% price impact (4–8 calls). The size search reruns only every hour (HOT group) or 8 h (WAIT), or when fresh quotes cross its bracket; in between a refresh is 2 calls.
- Schedule: HOT / HOT_STRETCHED / COOLING every 2-minute cycle, WAIT every 30 min, any token at once when its verdict changes. Target under 15k calls/day, hard stop at 14,500 per UTC day.
- We store the route the API chose and compare it with the pool our own on-chain logic treats as the token's main (deepest verified) pool.

## What worked well

- **Getting started is quick.** One header, a JSON body, and a 200 in about 0.35 s. The first quote worked on the first try.
- **The route detail is excellent.** Each hop gives its pool type (`v2-pool` / `v3-pool` / `v4-pool`), its address (the PoolId for v4), its fee, and for v4 its `hooks`. Each path also gives its own `amountIn`/`amountOut`, and v3 hops include `sqrtRatioX96`, `liquidity` and `tickCurrent`. That let us:
  - compute each path's share of the input;
  - tell whether the route goes through our main pool;
  - flag routes that use a v4 pool with a custom hook.
- **Gas comes priced in USD** (`gasFeeUSD`), so the "$100 trade costs X% in gas and fees" warning needs no extra work.
- **Errors are clean JSON**, for example a 404 with `{"errorCode":"NoRouteFoundError","detail":"No route with sufficient liquidity was found for this pair."}`. They're easy to pass through as `quote_error`.
- **The `X-Universal-Router-Version` header** (2.1.2 here) and `swapTransaction.to` tell us which router a swap would use, without hard-coding it.
- **`isTokenApprovalApplicable`** answers "does this need an approval step?" directly.

## What was confusing or cost us time

1. **We couldn't reach the docs.** `api-docs.uniswap.org` didn't resolve (DNS ENOTFOUND), and `docs.uniswap.org/api/trading-api` 301-redirects to `developers.uniswap.org/api/trading-api`, which returned 404. We learned the request and response shapes by probing the live API with real calls.
2. **`priceImpact` isn't usable as a size measure.** For ETH→UNI it read:

   | Size | priceImpact |
   |---|---|
   | $0.47 | 0.52% |
   | $4.7 | 1.08% |
   | $47 | 1.82% |
   | $470 | 0.40% |
   | $4,700 | 0.33% |

   It isn't monotonic in size. It looks measured against whichever pool the route picked and seems to include that pool's fee tier: the $47 route used a 1%-fee pool. `priceDifference` returned the same values. We couldn't tell from the response what it's relative to, so we measure impact ourselves: our on-chain mid price against the quoted output, minus the fee tiers of the pools on the route.
3. **Tiny quotes take different routes.** A $0.47 quote went through a v4 fee-0 pool at a price 1.7% better than the market; larger sizes went through the real pools. Because of this, a small "reference" quote can't serve as the marginal price for impact math. A flag for "price-only, ignore gas" routing, or a returned mid/spot price for the route, would fix this.
4. **The rate limit has to be found by experiment.** Measured on our key, 2026-12-05:
   - Every response carries only `X-Ratelimit-Limit: 6` and `X-Ratelimit-Remaining`. There's no window, reset or `Retry-After` header, and nothing about a daily or monthly quota.
   - Sequential calls (about 0.35 s each) never hit a limit, across several thousand calls.
   - A parallel burst of 16 calls gave 7 × 200 and 9 × 429 `{"errorCode":"TooManyRequests","detail":"Rate limit exceeded"}`. Calls 1 s later succeeded again.
   - So the limit is about 6 requests per second, with a window of about one second. We couldn't find any daily cap. The developer dashboard needs the account owner's login, so we couldn't check quota there.
   - We pace at 4/s, back off on 429, and keep our own daily counter.
5. **`swapper` is required even for an indicative quote.** We pass a fixed placeholder address. The response then carries a full `swapTransaction` (calldata, gas limit, fee caps) for that placeholder, which is a heavier payload than a read-only quote needs.
6. **There's no multi-amount quote.** Finding "largest buy under 2% impact" takes 4–8 sequential calls per token, which makes up most of our call budget. Either of these would cut our calls by about 5×:
   - an `amounts: [...]` array, returning outputs for several sizes;
   - a "max input for X% impact" helper.
7. **Auto slippage came back as 0.5% on all 68 tokens we quoted.** That includes a 1%-fee route, and a $1,000 quote into a $26k v2 pool that moved the price about 7%. It's unclear when auto slippage ever rises.
8. **Routes can include hooked v4 pools.** We saw a v4 hop with a non-zero `hooks` address. That's fine for the API, but integrators who only trust hook-free pools need a way to opt out, such as "exclude hooked pools" or a hooks allowlist. We now flag those routes.
9. **PancakeSwap isn't in scope.** For a token whose deepest pool is on PancakeSwap v3, the quote only covers Uniswap pools. That's understandable, but worth knowing when you compare against an aggregator view.

10. **Some costs are flat across sizes.** On a few tokens the quote costs the same amount above mid at every size ($5, $100 and $1,000): for example about 2.3% beyond the pool fee for a token whose security check couldn't run. That looks like a transfer tax. The response has no field for token taxes or fee-on-transfer behaviour, so we infer a "fixed offset" from a $5 quote on the same route and report it separately. A `feeOnTransfer` / tax field per token would make this explicit.
11. **The API often doesn't route through the deepest pool.** For 52 of 68 tokens the $1,000 route used our deepest verified pool; for the rest it picked a different fee tier or pool at a better price. That's expected from a router and is useful in itself: we now show where the route diverges from the pool we watch.

## Our call budget

Projection = HOT group × 2 calls × cycles/day + WAIT tokens × 2 calls × 48 + label changes + size searches (4–8 calls; hourly for the HOT group, every 8 h for WAIT).

- With the previous schedule (every tradeable token, full size search every 10 min) we used about 55k calls/day.
- Measured after the change, 16:00–16:30 UTC with about 78 WAIT and 2–3 HOT-group tokens: 267 calls in 12 cycles, about 22 per cycle. At 584 cycles/day that's about 13k/day; with the day's average HOT-group size (3.4 tokens) about 14k/day.
- A hard stop at 14,500 per UTC day keeps us under 15k on busy days; after it, actions keep the last quote with its timestamp.
- The biggest saving would be a multi-amount quote (feature request 1): the size search alone is 4–8 calls per token.

## Errors we hit

| When | Error |
|---|---|
| Docs | DNS ENOTFOUND for `api-docs.uniswap.org`; 404 at `developers.uniswap.org/api/trading-api` |
| A token with no route | 404 `NoRouteFoundError` |
| 429 | none at 4 calls/s over several thousand calls; a deliberate 16-call parallel burst gave 9 × 429 `TooManyRequests`, recovered within 1 s |

## Feature requests, in priority order

1. A multi-amount quote, or a "max size for X% impact" endpoint.
2. A documented `priceImpact` definition, and a returned spot/mid price for the chosen route.
3. A quote-only mode: no `swapper`, no `swapTransaction` in the response.
4. Rate-limit window, reset and daily-quota headers (or a documented quota).
5. A routing option to exclude hooked v4 pools, or to allowlist hooks.
6. Reachable docs. The documentation links we found were broken.
