#!/usr/bin/env python3
"""CLI: python3 cli.py BONK
        python3 cli.py DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263
        python3 cli.py BONK --json
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from solana_dd.agent import DueDiligenceAgent  # noqa: E402
from solana_dd.coingecko import CoinGeckoError  # noqa: E402


def load_dotenv(path=".env"):
    if os.path.exists(path):
        with open(path) as fh:
            for line in fh:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip())


def main():
    ap = argparse.ArgumentParser(description="Solana token due-diligence memo")
    ap.add_argument("query", help="token ticker (BONK) or Solana mint address")
    ap.add_argument("--json", action="store_true", help="print memo as JSON")
    args = ap.parse_args()
    load_dotenv()
    try:
        memo = DueDiligenceAgent().build_memo(args.query)
    except CoinGeckoError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(memo, indent=2, default=str))
    else:
        print(DueDiligenceAgent.render_text(memo))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
