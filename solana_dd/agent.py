"""Solana Token Due-Diligence Agent.

Input:  a Solana token ticker (e.g. "BONK") or a Solana contract (mint) address.
Output: a sourced due-diligence memo. Every figure comes from the CoinGecko
        Analyst (Pro) API — nothing is invented or estimated locally beyond
        simple, labelled arithmetic (percentage shares of the top holders).

Read-only agent: no wallet, no signing, no trading.
"""
import re
import time

from .coingecko import CoinGecko, CoinGeckoError

ADDRESS_RE = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")


def _fnum(x, digits=2):
    if x is None:
        return "n/a"
    try:
        x = float(x)
    except (TypeError, ValueError):
        return "n/a"
    if x != 0 and abs(x) < 0.01:
        s = f"{x:.10f}".rstrip("0").rstrip(".")
        return s if s else "0"
    return f"{x:,.{digits}f}"


def _pct(x, digits=2):
    if x is None:
        return "n/a"
    try:
        return f"{float(x):+.{digits}f}%"
    except (TypeError, ValueError):
        return "n/a"


class DueDiligenceAgent:
    def __init__(self, cg=None):
        self.cg = cg or CoinGecko()
        self._category_ids = None

    # ------------------------------------------------------------------
    def resolve(self, query):
        """Return (coin_id, address) for a ticker or a Solana mint address."""
        query = query.strip()
        if ADDRESS_RE.match(query):
            info = self.cg.onchain_token_info(query)
            attrs = (info.get("data") or {}).get("attributes") or {}
            coin_id = attrs.get("coingecko_coin_id")
            if not coin_id:
                raise CoinGeckoError(
                    f"CoinGecko has no coin id for Solana address {query}"
                )
            return coin_id, query
        # ticker / name search: prefer a Solana-platform coin, best market rank
        results = self.cg.search(query).get("coins", [])
        if not results:
            raise CoinGeckoError(f"No CoinGecko match for '{query}'")
        exact = [c for c in results if c.get("symbol", "").upper() == query.upper()]
        candidates = exact or results
        candidates.sort(key=lambda c: c.get("market_cap_rank") or 10**9)
        for cand in candidates[:5]:
            coin = self.cg.coin(cand["id"])
            if coin.get("asset_platform_id") == "solana":
                addr = (
                    (coin.get("detail_platforms") or {})
                    .get("solana", {})
                    .get("contract_address")
                ) or coin.get("contract_address")
                return cand["id"], addr
        raise CoinGeckoError(
            f"'{query}' matched CoinGecko coins, but none is a Solana token"
        )

    # ------------------------------------------------------------------
    def _category_id_for(self, name):
        if self._category_ids is None:
            self._category_ids = {
                c["name"].lower(): c["category_id"]
                for c in self.cg.categories_list()
            }
        return self._category_ids.get(name.lower())

    # ------------------------------------------------------------------
    def build_memo(self, query):
        coin_id, address = self.resolve(query)
        coin = self.cg.coin(coin_id)
        md = coin.get("market_data") or {}

        memo = {
            "query": query,
            "generated_at": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()),
            "name": coin.get("name"),
            "symbol": (coin.get("symbol") or "").upper(),
            "coin_id": coin_id,
            "address": address,
            "categories": coin.get("categories") or [],
            "source": "CoinGecko Analyst (Pro) API — pro-api.coingecko.com/api/v3",
        }

        # --- price & market -------------------------------------------
        memo["price"] = {
            "usd": (md.get("current_price") or {}).get("usd"),
            "change_24h_pct": md.get("price_change_percentage_24h"),
            "change_7d_pct": md.get("price_change_percentage_7d"),
            "change_30d_pct": md.get("price_change_percentage_30d"),
            "market_cap_usd": (md.get("market_cap") or {}).get("usd"),
            "fdv_usd": (md.get("fully_diluted_valuation") or {}).get("usd"),
            "total_volume_24h_usd": (md.get("total_volume") or {}).get("usd"),
            "ath_usd": (md.get("ath") or {}).get("usd"),
            "ath_change_pct": (md.get("ath_change_percentage") or {}).get("usd"),
            "circulating_supply": md.get("circulating_supply"),
            "total_supply": md.get("total_supply"),
            "max_supply": md.get("max_supply"),
        }
        try:
            chart = self.cg.market_chart(coin_id, days=30)
            prices = chart.get("prices") or []
            if prices:
                lo = min(p[1] for p in prices)
                hi = max(p[1] for p in prices)
                memo["history_30d"] = {
                    "low_usd": lo,
                    "high_usd": hi,
                    "points": len(prices),
                }
        except CoinGeckoError:
            memo["history_30d"] = None

        # --- onchain token info / security flags -----------------------
        flags = []
        token_info = None
        if address:
            try:
                raw = self.cg.onchain_token_info(address)
                token_info = ((raw.get("data") or {}).get("attributes")) or {}
            except CoinGeckoError:
                token_info = None
        if token_info:
            memo["onchain"] = {
                "price_usd": token_info.get("price_usd"),
                "fdv_usd": token_info.get("fdv_usd"),
                "market_cap_usd": token_info.get("market_cap_usd"),
                "total_supply": token_info.get("total_supply"),
                "holders_count": token_info.get("holders_count"),
                "gt_score": token_info.get("gt_score"),
            }
            mint = token_info.get("mint_authority_address")
            freeze = token_info.get("freeze_authority_address")
            flags.append(
                "Mint authority: "
                + ("STILL SET — new supply can be minted (risk)" if mint
                   else "renounced / not set (no new minting)")
            )
            flags.append(
                "Freeze authority: "
                + ("STILL SET — holder accounts can be frozen (risk)" if freeze
                   else "renounced / not set (accounts cannot be frozen)")
            )
        memo["security_flags"] = flags

        # --- liquidity: top Solana DEX pools ---------------------------
        pools = []
        if address:
            try:
                raw = self.cg.onchain_token_pools(address)
                for pool in (raw.get("data") or [])[:5]:
                    a = pool.get("attributes") or {}
                    rel = (pool.get("relationships") or {})
                    dex = ((rel.get("dex") or {}).get("data") or {}).get("id", "")
                    pools.append({
                        "name": a.get("name"),
                        "dex": dex,
                        "reserve_usd": a.get("reserve_in_usd"),
                        "volume_24h_usd": (a.get("volume_usd") or {}).get("h24"),
                    })
            except CoinGeckoError:
                pools = []
        memo["top_pools"] = pools
        memo["total_pool_reserve_usd"] = (
            sum(float(p["reserve_usd"]) for p in pools if p["reserve_usd"])
            if pools else None
        )

        # --- holder concentration --------------------------------------
        holders = {"count": (memo.get("onchain") or {}).get("holders_count"),
                   "top": [], "top10_share_pct": None, "top1_share_pct": None}
        if address:
            try:
                raw = self.cg.onchain_top_holders(address)
                attrs = ((raw.get("data") or {}).get("attributes")) or {}
                holders["count"] = attrs.get("count")
                items = attrs.get("holders") or []
                total_pct = 0.0
                for i, h in enumerate(items[:10]):
                    pct = h.get("percentage")
                    if pct is not None:
                        total_pct += float(pct)
                    holders["top"].append({
                        "rank": i + 1,
                        "address": h.get("address"),
                        "label": h.get("label"),
                        "percentage": pct,
                        "is_contract": h.get("is_contract"),
                    })
                if items:
                    holders["top10_share_pct"] = round(total_pct, 2)
                    holders["top1_share_pct"] = items[0].get("percentage")
            except CoinGeckoError:
                pass
        memo["holders"] = holders

        # --- comparables (same first category) --------------------------
        comparables = []
        cats = sorted(
            memo["categories"],
            key=lambda n: (0 if "solana" in n.lower() else
                           1 if "meme" in n.lower() else 2),
        )
        for cat_name in cats:
            cat_id = self._category_id_for(cat_name)
            if not cat_id:
                continue
            try:
                rows = self.cg.markets_by_category(cat_id)
            except CoinGeckoError:
                continue
            for r in rows:
                if r["id"] == coin_id:
                    continue
                comparables.append({
                    "name": r.get("name"),
                    "symbol": (r.get("symbol") or "").upper(),
                    "price_usd": r.get("current_price"),
                    "market_cap_usd": r.get("market_cap"),
                    "change_24h_pct": r.get("price_change_percentage_24h"),
                })
                if len(comparables) >= 4:
                    break
            if comparables:
                memo["comparables_category"] = cat_name
                break
        memo["comparables"] = comparables

        # --- verdict flags ----------------------------------------------
        verdicts = []
        t10 = holders["top10_share_pct"]
        if t10 is not None:
            if t10 >= 50:
                verdicts.append(f"High concentration: top 10 holders control {t10}% of supply.")
            elif t10 >= 25:
                verdicts.append(f"Moderate concentration: top 10 holders control {t10}% of supply.")
            else:
                verdicts.append(f"Spread out: top 10 holders control only {t10}% of supply.")
        reserve = memo["total_pool_reserve_usd"]
        if reserve is not None:
            if reserve < 100_000:
                verdicts.append(f"Thin liquidity: top pools hold only ${_fnum(reserve,0)} in reserves.")
            else:
                verdicts.append(f"Liquidity in top pools: ${_fnum(reserve,0)} in reserves.")
        memo["verdicts"] = verdicts
        return memo

    # ------------------------------------------------------------------
    @staticmethod
    def render_text(m):
        p = m["price"]
        lines = []
        lines.append(f"DUE-DILIGENCE MEMO — {m['name']} ({m['symbol']})")
        lines.append(f"Solana mint: {m['address']}")
        lines.append(f"Generated: {m['generated_at']} · Data: CoinGecko")
        lines.append("")
        lines.append("PRICE & MARKET")
        lines.append(f"  Price (USD):        ${_fnum(p['usd'], 6)}")
        lines.append(f"  24h / 7d / 30d:     {_pct(p['change_24h_pct'])} / {_pct(p['change_7d_pct'])} / {_pct(p['change_30d_pct'])}")
        lines.append(f"  Market cap:         ${_fnum(p['market_cap_usd'], 0)}")
        lines.append(f"  FDV:                ${_fnum(p['fdv_usd'], 0)}")
        lines.append(f"  24h volume:         ${_fnum(p['total_volume_24h_usd'], 0)}")
        lines.append(f"  ATH:                ${_fnum(p['ath_usd'], 6)} ({_pct(p['ath_change_pct'])} from ATH)")
        if m.get("history_30d"):
            h = m["history_30d"]
            lines.append(f"  30d range:          ${_fnum(h['low_usd'], 6)} – ${_fnum(h['high_usd'], 6)}")
        lines.append("")
        lines.append("LIQUIDITY — TOP SOLANA DEX POOLS")
        if m["top_pools"]:
            for pool in m["top_pools"]:
                lines.append(
                    f"  {pool['name']} ({pool['dex']}): reserve ${_fnum(pool['reserve_usd'], 0)}, 24h vol ${_fnum(pool['volume_24h_usd'], 0)}"
                )
            lines.append(f"  Total (top pools):  ${_fnum(m['total_pool_reserve_usd'], 0)}")
        else:
            lines.append("  No pool data returned.")
        lines.append("")
        lines.append("HOLDER CONCENTRATION")
        h = m["holders"]
        lines.append(f"  Holders tracked:    {h['count'] if h['count'] is not None else 'n/a'}")
        lines.append(f"  Top 1 share:        {_fnum(h['top1_share_pct'])}%")
        lines.append(f"  Top 10 share:       {_fnum(h['top10_share_pct'])}%")
        for t in h["top"][:5]:
            label = f" [{t['label']}]" if t.get("label") else ""
            lines.append(f"    #{t['rank']} {t['address']}{label}: {_fnum(t['percentage'])}%")
        lines.append("")
        lines.append("SECURITY FLAGS")
        for f in m["security_flags"] or ["  (authority data not exposed for this token)"]:
            lines.append(f"  - {f}")
        lines.append("")
        lines.append(f"COMPARABLES — category: {m.get('comparables_category', 'n/a')}")
        for c in m["comparables"]:
            lines.append(
                f"  {c['name']} ({c['symbol']}): ${_fnum(c['price_usd'], 4)}, mcap ${_fnum(c['market_cap_usd'], 0)}, 24h {_pct(c['change_24h_pct'])}"
            )
        lines.append("")
        lines.append("READ")
        for v in m["verdicts"]:
            lines.append(f"  * {v}")
        lines.append("")
        lines.append("Data: CoinGecko (CoinGecko Analyst API). Not financial advice.")
        return "\n".join(lines)
