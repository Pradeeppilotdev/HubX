# Uniswap Trading API feedback from HubX

The HubX ETH lane uses the Trading API for read-only quotes in its actions. Its watched market price and pool authority come from separately verified on-chain pools. The lane does not sign or submit Ethereum trades.

## What worked

- Quote requests were straightforward to integrate. Responses returned route hops, venue and pool identity, output amounts, estimated gas, router details, and approval applicability.
- The route detail let us compare the API's selected path with the pool our collector watches. A different route can be a legitimate better quote; the distinction is useful to agents.
- Structured errors made unavailable routes explicit instead of forcing an invented quote.

## What was difficult

- Documentation links were unavailable during integration, so the team had to validate request and response shapes against the live API.
- The response's price-impact field was hard to interpret across changing routes and fee tiers. We therefore publish our own context from observed pool prices alongside the quote.
- Very small indicative requests sometimes chose a different path from realistic trades. A tiny quote was not a reliable reference for larger requests.
- Quote requests require a swapper address and return a transaction payload even when the application only needs indicative, read-only data.
- Custom-hook routes and routes outside Uniswap's scope need explicit context before an agent treats the quote as an executable plan.

## Requests to the Uniswap team

1. A quote-only mode that omits transaction construction.
2. Clearer price-impact provenance and the reference spot price for the chosen route.
3. A way to request several input amounts together.
4. Explicit rate-limit and quota metadata.
5. A route option to exclude or allowlist custom hooks.

The implementation details and live observations are in the [`eth-trading` guide](README.md). HubX presents Trading API results as evidence for an agent, not as an instruction to trade.
