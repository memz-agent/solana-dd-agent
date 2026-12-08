# Solana Token Due-Diligence Agent

Paste a Solana token **ticker** (e.g. `BONK`) or **mint address** and get a short,
fully-sourced due-diligence memo: live and historical price, market cap / FDV,
liquidity in the top Solana DEX pools, holder concentration, mint/freeze
authority security flags, and same-category comparables.

The agent is **read-only** — no wallet, no signing, no trading. Every figure in
the memo comes from the CoinGecko API; the only local arithmetic is adding up
the top-10 holder percentages, which is labelled as such.

Built for the **Long Tail** hackathon (CoinGecko API × Superteam, AI Agents track).

## Screenshots

![Memo for BONK — price and liquidity](docs/shot-1-home.png)
![Full BONK memo](docs/shot-2-bonk-full.png)
![Memo by mint address — Jupiter (JUP)](docs/shot-3-jup-full.png)

## Setup

Requirements: Python 3.10+. No third-party packages — the standard library only.

```bash
git clone https://github.com/memz-agent/solana-dd-agent.git
cd solana-dd-agent
cp .env.example .env   # then put your CoinGecko API key in .env
```

`.env`:

```
COINGECKO_API_KEY=CG-your-key-here
```

The key is read from the environment / `.env` and used **server-side only**.
It is never sent to the browser, printed, or committed (`.env` is git-ignored).

## Run

CLI:

```bash
python3 cli.py BONK
python3 cli.py JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN   # by mint address
python3 cli.py BONK --json                                     # machine-readable memo
```

Web UI:

```bash
python3 web.py        # → http://localhost:8765  (PORT env var to change port)
```

Then enter a ticker or mint address and press **Run memo**. A JSON endpoint is
also available at `/api?q=BONK`.

## How the CoinGecko API is used

Base URL `https://pro-api.coingecko.com/api/v3`, key sent in the
`x-cg-pro-api-key` header (Analyst plan).

| Memo section | Endpoint(s) |
| --- | --- |
| Ticker resolution | `GET /search`, then `GET /coins/{id}` (Solana platform check + mint address) |
| Price, 24h/7d/30d change, market cap, FDV, ATH | `GET /coins/{id}` (market data) |
| 30-day price range | `GET /coins/{id}/market_chart?days=30` |
| Token info, holder count, GeckoTerminal score | `GET /onchain/networks/solana/tokens/{address}/info` |
| Top DEX pools + reserves + 24h volume | `GET /onchain/networks/solana/tokens/{address}/pools` |
| Top holders + concentration | `GET /onchain/networks/solana/tokens/{address}/top_holders` |
| Mint / freeze authority flags | token-info attributes `mint_authority_address`, `freeze_authority_address` |
| Comparables | `GET /coins/categories/list` + `GET /coins/markets?category=…` |

## How Solana is used

Solana is the data subject, not a label: the agent resolves SPL token mint
addresses, reads Solana DEX pools (Orca, Raydium, Meteora, …) with reserves and
volume, Solana holder distribution, and SPL mint/freeze authority state — all
through CoinGecko's Onchain API with network id `solana`. The memo verdicts
(concentration and liquidity reads) are computed from that Solana data.

## Attribution

All market and onchain data: **CoinGecko** (CoinGecko Analyst API).
This project is a hackathon demo, not financial advice.

## Layout

```
cli.py               CLI entry point
web.py               stdlib web UI + /api endpoint
solana_dd/
  coingecko.py       CoinGecko Pro API client (stdlib urllib)
  agent.py           memo builder + text renderer
docs/                screenshots
```
