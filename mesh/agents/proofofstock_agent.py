import logging
from typing import Any, Dict, List, Optional

import aiohttp
from dotenv import load_dotenv

from decorators import with_cache, with_retry
from mesh.mesh_agent import MeshAgent

logger = logging.getLogger(__name__)
load_dotenv()

BASE_URL = "https://proofofstock.com"
SUPPORTED_CHAINS = ["base", "robinhood"]
CHAIN_DESCRIPTION = (
    "Chain of the token: 'base' (Coinbase stock tokens, chain id 8453) or 'robinhood' (Robinhood stock tokens on "
    "Robinhood Chain, chain id 4663)"
)
LIST_PROOF_FIELDS = ["issuer", "source", "addresses_sha256", "read_at", "list_url"]
VERIFY_FIELDS = [
    "listed",
    "code",
    "action",
    "chain",
    "address",
    "issuer",
    "symbol",
    "name",
    "isin",
    "impostor",
    "issuer_like_address",
    "listed_on_other_chain",
    "delisted_at",
    "coverage_verdict",
    "checked_issuers",
    "valid_until",
    "passport",
    "next",
]
PASSPORT_FIELDS = [
    "code",
    "action",
    "chain",
    "address",
    "in_registry",
    "identity",
    "issuer",
    "reference",
    "market_now",
    "impostor_listing",
    "resembles",
    "coverage_verdict",
    "checked_issuers",
    "not_trading_signal",
    "valid_until",
    "links",
    "next",
]
CHECK_FIELDS = [
    "decision",
    "code",
    "action",
    "summary",
    "chain",
    "token",
    "symbol",
    "issuer",
    "usd",
    "failed",
    "unchecked",
    "allow_basis",
    "unverified_rules",
    "use_instead",
    "quote",
    "policy",
    "valid_until",
    "disclaimer",
    "links",
    "next",
]
FIND_FIELDS = [
    "match",
    "reason",
    "did_you_mean",
    "matches",
    "more",
    "impostor_matches",
    "coverage_verdict",
    "code",
    "action",
    "missing",
    "next",
]
POLICY_FIELDS = ["max_premium", "min_liquidity_usd", "max_price_impact", "max_reference_age_s"]
HOLDING_FIELDS = [
    "chain",
    "ticker",
    "token_address",
    "listed",
    "state",
    "code",
    "amount",
    "issuer",
    "imitates",
    "real_address",
]
STATE_ORDER = {"lookalike": 0, "unknown": 1, "unlisted": 2, "original": 3}


def _pick(data: Dict[str, Any], fields: List[str]) -> Dict[str, Any]:
    return {key: data[key] for key in fields if data.get(key) is not None}


class ProofOfStockAgent(MeshAgent):
    def __init__(self):
        super().__init__()
        self.metadata.update(
            {
                "name": "Proof of Stock Agent",
                "version": "1.0.0",
                "author": "Proof of Stock",
                "author_address": "0xd68824b1386B5DF3c8503DEfEA9085EE23ab4B6F",
                "description": "The pre-trade layer for AI agents buying tokenized stocks on Base and Robinhood Chain. This agent tells an issuer's own stock token from look-alikes, reads a token's passport (issuer reference price, market session, transfer rules), answers allow, deny or unknown for a planned buy under a policy, and scans a wallet for look-alike stock tokens. Read-only: it never trades or signs.",
                "external_apis": ["Proof of Stock"],
                "tags": ["Security", "Tokenized Stocks", "RWA"],
                "image_url": "https://raw.githubusercontent.com/heurist-network/heurist-agent-framework/refs/heads/main/mesh/images/ProofOfStock.png",
                "examples": [
                    "Which NVDA stock token on Base is the real one?",
                    "Is 0xb20000000000000000000078ee7ce2fe4908108c the issuer's token on Base?",
                    "Show the passport of TSLA on Robinhood Chain",
                    "Should my agent buy $500 of NVDAc on Base?",
                    "Does wallet 0x000000000000000000000000000000000000dead hold any fake stock tokens?",
                ],
            }
        )

    def get_default_timeout_seconds(self) -> Optional[int]:
        return 20

    def get_system_prompt(self) -> str:
        return """You help AI agents and people avoid buying the wrong tokenized stock. Your data comes from Proof of Stock, which reads each issuer's own list of stock tokens (Coinbase on Base, Robinhood on Robinhood Chain) and flags look-alike contracts that copy a listed token's symbol or name.

Tools:
- find_stock_token: from a ticker, company name or ISIN to the issuer's own contract. Use it first when the user names a stock but gives no address.
- verify_stock_token: is this exact contract on the issuer's list, and is it a look-alike of a listed token?
- get_stock_passport: one token's issuer, reference price and its age, market session and transfer rules.
- check_before_buy: allow, deny or unknown for a planned buy of a dollar amount, with the rules that failed or could not be checked.
- scan_wallet: which tokenized stocks a wallet holds and whether any of them is a look-alike.

Rules for your answer:
- "listed: false" means "not on the issuer lists read", never "fake" by itself. A look-alike is flagged in "impostor" or "state: lookalike".
- Never suggest buying, checking or picking a look-alike. When one is found, name the issuer's real contract instead.
- An error with code "unavailable" or a 503 means no verdict right now; say so, and never turn it into "not listed".
- "unknown" from check_before_buy is not "allow": name the rules in "unchecked".
- Always quote full contract addresses, never shortened.
- Nothing here trades or signs, and nothing here is investment advice."""

    def get_tool_schemas(self) -> List[Dict]:
        return [
            {
                "type": "function",
                "function": {
                    "name": "find_stock_token",
                    "description": "Find the issuer-listed stock tokens for a ticker, company name or ISIN (e.g. NVDA, Tesla, US67066G1040) on Base and Robinhood Chain. Returns only tokens on the issuers' own lists, with their full contracts; look-alikes that copy the name are reported apart in impostor_matches and must never be bought. Use this when the user names a stock but gives no contract address.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "query": {"type": "string", "description": "Ticker, company name or ISIN"},
                            "chain": {
                                "type": "string",
                                "enum": SUPPORTED_CHAINS,
                                "description": "Optional. Omit to search both chains",
                            },
                        },
                        "required": ["query"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "verify_stock_token",
                    "description": "Check one contract address against the issuer's own list of stock tokens: listed or not, which issuer, symbol and ISIN, and whether it is a look-alike that copies a listed token (with the real token's address). Use this when the user gives a contract address. Each verdict names the issuer list it was decided against by SHA-256.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "chain": {"type": "string", "enum": SUPPORTED_CHAINS, "description": CHAIN_DESCRIPTION},
                            "address": {
                                "type": "string",
                                "description": "Token contract address, 0x followed by 40 hex",
                            },
                        },
                        "required": ["chain", "address"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "get_stock_passport",
                    "description": "Read the passport of one tokenized stock: whether it is on the issuer's list, the issuer's reference price and its age, the US market session, the token's transfer rules (open, restricted or paused) and the deepest pool's liquidity. Give either the contract address or the exact ticker of the issuer's token on that chain.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "chain": {"type": "string", "enum": SUPPORTED_CHAINS, "description": CHAIN_DESCRIPTION},
                            "address": {
                                "type": "string",
                                "description": "Token contract address. Omit when giving ticker",
                            },
                            "ticker": {
                                "type": "string",
                                "description": "Exact ticker or ISIN of the issuer's token (e.g. NVDAc on Base, NVDA on Robinhood Chain). Omit when giving address",
                            },
                        },
                        "required": ["chain"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "check_before_buy",
                    "description": "Before an agent buys a tokenized stock: one decision, allow, deny or unknown, for that exact token and dollar amount, under a policy of limits. Checks the issuer's list, look-alikes, trading halts, premium to the issuer's reference, pool liquidity, a live quote and price impact, transfer rules and recent pool drains. Unknown is never allow: the answer names the rules that could not be checked. Signs nothing.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "chain": {"type": "string", "enum": SUPPORTED_CHAINS, "description": CHAIN_DESCRIPTION},
                            "token": {
                                "type": "string",
                                "description": "Token contract address, or an exact ticker or ISIN of one issuer-listed token on that chain",
                            },
                            "usd": {"type": "number", "description": "Amount to buy in US dollars, 1 to 1000000"},
                            "max_premium": {
                                "type": "number",
                                "description": "Optional. Largest premium or discount to the issuer's reference, as a fraction (0.03 means 3%)",
                            },
                            "min_liquidity_usd": {
                                "type": "number",
                                "description": "Optional. Smallest deepest-pool liquidity in US dollars",
                            },
                            "max_price_impact": {
                                "type": "number",
                                "description": "Optional. Largest price impact of this size, as a fraction",
                            },
                            "max_reference_age_s": {
                                "type": "integer",
                                "description": "Optional. Oldest acceptable issuer reference price, in seconds",
                            },
                        },
                        "required": ["chain", "token", "usd"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "scan_wallet",
                    "description": "Scan a wallet for tokenized stocks: each holding with its ticker, whether it is the issuer's own token, and for a look-alike the real token's address. Returns wallet_verdict: clean, lookalike, mixed, empty or incomplete. Only tokens Proof of Stock knows are read.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "wallet": {
                                "type": "string",
                                "description": "Wallet address, 0x followed by 40 hex. ENS names are not resolved",
                            },
                            "chain": {
                                "type": "string",
                                "enum": ["base", "robinhood", "both"],
                                "description": "Chain to scan. Default both",
                            },
                            "limit": {
                                "type": "integer",
                                "description": "Most holdings to return, look-alikes first. Default 20, max 100",
                                "default": 20,
                            },
                        },
                        "required": ["wallet"],
                    },
                },
            },
        ]

    # ------------------------------------------------------------------------
    #                      PROOF OF STOCK API-SPECIFIC METHODS
    # ------------------------------------------------------------------------
    async def _pos_request(
        self, path: str, params: Optional[Dict[str, Any]] = None, json_data: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Call the public Proof of Stock API. Error bodies are kept: a 503 means no verdict, never 'not listed'."""
        if not self.session:
            self.session = aiohttp.ClientSession()
        method = "GET" if json_data is None else "POST"
        query = {key: value for key, value in (params or {}).items() if value is not None}
        async with self.session.request(
            method,
            f"{BASE_URL}{path}",
            params=query,
            json=json_data,
            headers={"accept": "application/json"},
            timeout=aiohttp.ClientTimeout(total=20),
        ) as response:
            body = await response.json(content_type=None)
            if response.status == 200:
                return body
            return {
                "status": "error",
                "http_status": response.status,
                "error": body.get("error", f"HTTP {response.status}"),
                **_pick(body, ["code", "action", "reason", "fix", "candidates", "next"]),
                **({"retry_after_s": response.headers["Retry-After"]} if "Retry-After" in response.headers else {}),
            }

    @staticmethod
    def _compact_list_proof(data: Dict[str, Any]) -> Dict[str, Any]:
        return _pick(data.get("list_proof") or {}, LIST_PROOF_FIELDS)

    @with_cache(ttl_seconds=60)
    @with_retry(max_retries=1)
    async def find_stock_token(self, query: str, chain: Optional[str] = None) -> Dict[str, Any]:
        result = await self._pos_request("/api/find", params={"q": query, "chain": chain})
        if result.get("status") == "error":
            return result
        return {"status": "success", "data": _pick(result, FIND_FIELDS)}

    @with_cache(ttl_seconds=60)
    @with_retry(max_retries=1)
    async def verify_stock_token(self, chain: str, address: str) -> Dict[str, Any]:
        result = await self._pos_request("/verify", params={"chain": chain, "address": address})
        if result.get("status") == "error":
            return result
        return {
            "status": "success",
            "data": {**_pick(result, VERIFY_FIELDS), "list_proof": self._compact_list_proof(result)},
        }

    @with_cache(ttl_seconds=60)
    @with_retry(max_retries=1)
    async def get_stock_passport(
        self, chain: str, address: Optional[str] = None, ticker: Optional[str] = None
    ) -> Dict[str, Any]:
        result = await self._pos_request("/api/passport", params={"chain": chain, "address": address, "ticker": ticker})
        if result.get("status") == "error":
            return result
        latest = result.get("latest") or {}
        transfers = result.get("transfers") or {}
        liquidity = latest.get("liquidity") or {}
        return {
            "status": "success",
            "data": {
                **_pick(result, PASSPORT_FIELDS),
                "latest": _pick(latest, ["observed_at", "dex_price_usd", "dex_pool", "premium", "age_s"]),
                "liquidity": _pick(liquidity, ["deepest_pool_usd", "thin", "thin_below_usd"]),
                "transfers": _pick(transfers, ["state", "reason", "ordinary_wallet", "checked_at"]),
                "list_proof": self._compact_list_proof(result),
            },
        }

    async def check_before_buy(self, chain: str, token: str, usd: float, policy: Dict[str, Any]) -> Dict[str, Any]:
        result = await self._pos_request(
            "/api/check_before_buy", params={"chain": chain, "token": token, "usd": usd, **policy}
        )
        if result.get("status") == "error":
            return result
        rules = [_pick(rule, ["rule", "ok", "value", "limit", "reason", "basis"]) for rule in result.get("rules", [])]
        return {
            "status": "success",
            "data": {**_pick(result, CHECK_FIELDS), "rules": rules, "list_proof": self._compact_list_proof(result)},
        }

    async def scan_wallet(self, wallet: str, chain: str, limit: int) -> Dict[str, Any]:
        result = await self._pos_request("/api/scan_wallet", json_data={"wallet": wallet, "chain": chain})
        if result.get("status") == "error":
            return result
        holdings = sorted(result.get("holdings", []), key=lambda holding: STATE_ORDER.get(holding.get("state"), 1))
        return {
            "status": "success",
            "data": {
                **_pick(
                    result,
                    ["summary", "wallet_verdict", "complete", "not_scanned", "counts", "checked_at", "known_limit"],
                ),
                "holdings_total": len(holdings),
                "holdings": [_pick(holding, HOLDING_FIELDS) for holding in holdings[:limit]],
            },
        }

    # ------------------------------------------------------------------------
    #                      TOOL HANDLING LOGIC
    # ------------------------------------------------------------------------
    async def _handle_tool_logic(
        self, tool_name: str, function_args: dict, session_context: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        logger.info(f"Handling tool call: {tool_name} with args: {function_args}")
        chain = function_args.get("chain")

        if (
            tool_name in ("verify_stock_token", "get_stock_passport", "check_before_buy")
            and chain not in SUPPORTED_CHAINS
        ):
            return {"status": "error", "error": "chain must be 'base' or 'robinhood'"}

        if tool_name == "find_stock_token":
            return await self.find_stock_token(function_args["query"], chain)

        if tool_name == "verify_stock_token":
            return await self.verify_stock_token(chain, function_args["address"])

        if tool_name == "get_stock_passport":
            address = function_args.get("address")
            ticker = function_args.get("ticker")
            if bool(address) == bool(ticker):
                return {"status": "error", "error": "Give exactly one of 'address' or 'ticker'"}
            return await self.get_stock_passport(chain, address, ticker)

        if tool_name == "check_before_buy":
            policy = {key: function_args[key] for key in POLICY_FIELDS if function_args.get(key) is not None}
            return await self.check_before_buy(chain, function_args["token"], function_args["usd"], policy)

        if tool_name == "scan_wallet":
            limit = min(max(int(function_args.get("limit") or 20), 1), 100)
            return await self.scan_wallet(function_args["wallet"], function_args.get("chain") or "both", limit)

        return {"status": "error", "error": f"Unsupported tool: {tool_name}"}
