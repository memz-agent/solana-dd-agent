#!/usr/bin/env python3
"""Web UI: python3 web.py  →  http://localhost:8765

Stdlib-only HTTP server. The CoinGecko key stays server-side; the browser
only ever receives the finished memo.
"""
import html
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from cli import load_dotenv  # noqa: E402
from solana_dd.agent import DueDiligenceAgent, _fnum, _pct  # noqa: E402
from solana_dd.coingecko import CoinGeckoError  # noqa: E402

PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Solana Token Due-Diligence Agent</title>
<style>
 body{font-family:system-ui,sans-serif;background:#0b1020;color:#e8ecf8;margin:0}
 main{max-width:860px;margin:0 auto;padding:28px 18px 60px}
 h1{font-size:26px;margin:0 0 4px} .sub{color:#9fb0d8;margin:0 0 22px}
 form{display:flex;gap:8px;margin-bottom:22px}
 input{flex:1;padding:12px;border-radius:10px;border:1px solid #334;background:#131a30;color:#fff;font-size:16px}
 button{padding:12px 20px;border:0;border-radius:10px;background:#6c4df6;color:#fff;font-size:16px;cursor:pointer}
 .card{background:#131a30;border:1px solid #26305a;border-radius:14px;padding:18px 20px;margin-bottom:16px}
 .card h2{font-size:15px;letter-spacing:.08em;color:#9fb0d8;margin:0 0 12px;text-transform:uppercase}
 table{width:100%;border-collapse:collapse} td{padding:5px 0;vertical-align:top}
 td.k{color:#9fb0d8;width:220px} .flag{margin:6px 0} .read li{margin:6px 0}
 .err{background:#3a1420;border:1px solid #7a2438;color:#ffb9c6;padding:14px;border-radius:10px}
 footer{color:#7787ad;font-size:13px;margin-top:26px}
 .addr{font-family:ui-monospace,monospace;font-size:13px;word-break:break-all}
</style></head><body><main>
<h1>🔍 Solana Token Due-Diligence Agent</h1>
<p class="sub">Paste a Solana token ticker or mint address — get a sourced due-diligence memo. Read-only: no wallet, no trading.</p>
<form method="get" action="/">
 <input name="q" placeholder="e.g. BONK or DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263" value="{q}">
 <button type="submit">Run memo</button>
</form>
{body}
<footer>Data: <b>CoinGecko</b> (CoinGecko Analyst API) · Onchain data: Solana network via CoinGecko Onchain API · Not financial advice.</footer>
</main></body></html>"""


def memo_html(m):
    p = m["price"]
    h = m["holders"]
    rows = [
        ("Price (USD)", f"${_fnum(p['usd'], 6)}"),
        ("24h / 7d / 30d change", f"{_pct(p['change_24h_pct'])} / {_pct(p['change_7d_pct'])} / {_pct(p['change_30d_pct'])}"),
        ("Market cap", f"${_fnum(p['market_cap_usd'], 0)}"),
        ("FDV", f"${_fnum(p['fdv_usd'], 0)}"),
        ("24h volume", f"${_fnum(p['total_volume_24h_usd'], 0)}"),
        ("All-time high", f"${_fnum(p['ath_usd'], 6)} ({_pct(p['ath_change_pct'])})"),
    ]
    if m.get("history_30d"):
        rows.append(("30d range", f"${_fnum(m['history_30d']['low_usd'], 6)} – ${_fnum(m['history_30d']['high_usd'], 6)}"))
    out = [f'<div class="card"><h2>{html.escape(m["name"])} ({html.escape(m["symbol"])})</h2>'
           f'<div class="addr">Solana mint: {html.escape(str(m["address"]))}</div>'
           f'<table>{"".join(f"<tr><td class=k>{k}</td><td>{v}</td></tr>" for k, v in rows)}</table></div>']

    pool_rows = "".join(
        f"<tr><td>{html.escape(str(pool['name']))}</td><td>{html.escape(str(pool['dex']))}</td>"
        f"<td>${_fnum(pool['reserve_usd'], 0)}</td><td>${_fnum(pool['volume_24h_usd'], 0)}</td></tr>"
        for pool in m["top_pools"]
    ) or '<tr><td colspan="4">No pool data returned.</td></tr>'
    out.append(f'<div class="card"><h2>Liquidity — top Solana DEX pools</h2>'
               f'<table><tr><td class="k">Pool</td><td>DEX</td><td>Reserve</td><td>24h volume</td></tr>{pool_rows}</table>'
               f'<p>Total in top pools: <b>${_fnum(m["total_pool_reserve_usd"], 0)}</b></p></div>')

    top_rows = "".join(
        f"<tr><td>#{t['rank']}</td><td class='addr'>{html.escape(str(t['address']))}</td>"
        f"<td>{html.escape(str(t['label'] or ''))}</td><td>{_fnum(t['percentage'])}%</td></tr>"
        for t in h["top"]
    )
    out.append(f'<div class="card"><h2>Holder concentration</h2>'
               f'<p>Holders tracked: <b>{h["count"] if h["count"] is not None else "n/a"}</b> · '
               f'Top 1: <b>{_fnum(h["top1_share_pct"])}%</b> · Top 10: <b>{_fnum(h["top10_share_pct"])}%</b></p>'
               f'<table>{top_rows}</table></div>')

    flags = "".join(f'<div class="flag">• {html.escape(f)}</div>' for f in m["security_flags"]) \
        or "<div class='flag'>Authority data not exposed for this token.</div>"
    out.append(f'<div class="card"><h2>Security flags</h2>{flags}</div>')

    comp_rows = "".join(
        f"<tr><td>{html.escape(str(c['name']))} ({html.escape(str(c['symbol']))})</td>"
        f"<td>${_fnum(c['price_usd'], 4)}</td><td>${_fnum(c['market_cap_usd'], 0)}</td><td>{_pct(c['change_24h_pct'])}</td></tr>"
        for c in m["comparables"]
    )
    out.append(f'<div class="card"><h2>Comparables — {html.escape(str(m.get("comparables_category", "same category")))}</h2>'
               f'<table>{comp_rows}</table></div>')

    reads = "".join(f"<li>{html.escape(v)}</li>" for v in m["verdicts"])
    out.append(f'<div class="card read"><h2>The read</h2><ul>{reads}</ul>'
               f'<p style="color:#7787ad">Memo generated {html.escape(m["generated_at"])}. Data: CoinGecko.</p></div>')
    return "\n".join(out)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        parsed = urlparse(self.path)
        q = (parse_qs(parsed.query).get("q") or [""])[0].strip()
        body = ""
        if parsed.path == "/api" and q:
            try:
                memo = DueDiligenceAgent().build_memo(q)
                payload = json.dumps(memo, default=str).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
            except CoinGeckoError as e:
                payload = json.dumps({"error": str(e)}).encode()
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        if q:
            try:
                body = memo_html(DueDiligenceAgent().build_memo(q))
            except CoinGeckoError as e:
                body = f'<div class="err">{html.escape(str(e))}</div>'
        page = PAGE.replace("{q}", html.escape(q, quote=True)).replace("{body}", body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(page)))
        self.end_headers()
        self.wfile.write(page)


if __name__ == "__main__":
    load_dotenv()
    port = int(os.environ.get("PORT", "8765"))
    print(f"Solana DD Agent UI on http://localhost:{port}")
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
