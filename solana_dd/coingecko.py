"""Minimal CoinGecko Pro API client (stdlib only).

The API key is read from the COINGECKO_API_KEY environment variable and is
only ever used server-side. It is never printed, logged, or sent to a browser.
"""
import json
import os
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://pro-api.coingecko.com/api/v3"


class CoinGeckoError(Exception):
    pass


class CoinGecko:
    def __init__(self, api_key=None):
        self.api_key = api_key or os.environ.get("COINGECKO_API_KEY", "")
        if not self.api_key:
            raise CoinGeckoError(
                "COINGECKO_API_KEY is not set. Copy .env.example to .env and add your key."
            )

    def get(self, path, params=None):
        url = BASE + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(
            url,
            headers={
                "x-cg-pro-api-key": self.api_key,
                "accept": "application/json",
                "user-agent": "solana-dd-agent/1.0",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")[:300]
            raise CoinGeckoError(f"CoinGecko API {e.code} on {path}: {body}")
        except urllib.error.URLError as e:
            raise CoinGeckoError(f"CoinGecko API unreachable on {path}: {e.reason}")

    # --- lookup ---------------------------------------------------------
    def search(self, query):
        return self.get("/search", {"query": query})

    def coin(self, coin_id):
        return self.get(
            f"/coins/{coin_id}",
            {
                "localization": "false",
                "tickers": "false",
                "market_data": "true",
                "community_data": "false",
                "developer_data": "false",
                "sparkline": "false",
            },
        )

    def market_chart(self, coin_id, days=30):
        return self.get(
            f"/coins/{coin_id}/market_chart",
            {"vs_currency": "usd", "days": days},
        )

    def markets_by_category(self, category_id, per_page=6):
        return self.get(
            "/coins/markets",
            {
                "vs_currency": "usd",
                "category": category_id,
                "order": "market_cap_desc",
                "per_page": per_page,
                "page": 1,
                "price_change_percentage": "24h",
            },
        )

    def categories_list(self):
        return self.get("/coins/categories/list")

    # --- onchain (Solana) ------------------------------------------------
    def onchain_token_info(self, address):
        return self.get(f"/onchain/networks/solana/tokens/{address}/info")

    def onchain_token_pools(self, address, per_page=5):
        return self.get(
            f"/onchain/networks/solana/tokens/{address}/pools",
            {"per_page": per_page, "sort": "h24_volume_usd_desc"},
        )

    def onchain_top_holders(self, address):
        return self.get(f"/onchain/networks/solana/tokens/{address}/top_holders")
