import asyncio
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).parent.parent.parent))

from mesh.agents.proofofstock_agent import ProofOfStockAgent
from mesh.tests._test_agents import test_agent

NVDA_BASE = "0xb20000000000000000000078ee7ce2fe4908108c"

TEST_CASES = {
    "find_by_ticker": {
        "input": {"tool": "find_stock_token", "tool_arguments": {"query": "NVDA"}},
        "description": "Direct tool call: issuer-listed NVDA tokens on both chains",
    },
    "verify_listed_base": {
        "input": {"tool": "verify_stock_token", "tool_arguments": {"chain": "base", "address": NVDA_BASE}},
        "description": "Direct tool call: verify the issuer's NVDAc contract on Base",
    },
    "verify_unknown_address": {
        "input": {
            "tool": "verify_stock_token",
            "tool_arguments": {"chain": "base", "address": "0x000000000000000000000000000000000000dead"},
        },
        "description": "Direct tool call: an address not on the issuer's list",
    },
    "passport_by_ticker": {
        "input": {"tool": "get_stock_passport", "tool_arguments": {"chain": "base", "ticker": "NVDAc"}},
        "description": "Direct tool call: passport by the issuer's exact ticker",
    },
    "check_before_buy": {
        "input": {
            "tool": "check_before_buy",
            "tool_arguments": {"chain": "base", "token": NVDA_BASE, "usd": 500, "max_premium": 0.02},
        },
        "description": "Direct tool call: allow, deny or unknown for a $500 buy",
    },
    "scan_wallet": {
        "input": {
            "tool": "scan_wallet",
            "tool_arguments": {"wallet": "0xf8ff6f68a2801f89f5bf4cdb95dd6225528dda50", "chain": "base", "limit": 5},
        },
        "description": "Direct tool call: scan a wallet for look-alike stock tokens",
    },
    "bad_chain": {
        "input": {"tool": "verify_stock_token", "tool_arguments": {"chain": "ethereum", "address": NVDA_BASE}},
        "description": "Direct tool call: unsupported chain is refused",
    },
    "natural_language_find": {
        "input": {"query": "Which TSLA stock token on Robinhood Chain is the real one?"},
        "description": "Natural language query: find the issuer's token",
    },
    "natural_language_check": {
        "input": {"query": "Should my agent buy $250 of NVDAc on Base?", "raw_data_only": True},
        "description": "Natural language query with raw data: check before buy",
    },
}


if __name__ == "__main__":
    asyncio.run(test_agent(ProofOfStockAgent, TEST_CASES, delay_seconds=1))
