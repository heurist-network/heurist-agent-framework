import logging
from decimal import Decimal
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

from decorators import with_cache, with_retry
from mesh.mesh_agent import MeshAgent

logger = logging.getLogger(__name__)

LAYERHOP_API_URL = "https://api.layerhop.com/v1"
LAYERHOP_SWAP_URL = "https://layerhop.com/swap"


class LayerHopSwapAgent(MeshAgent):
    def __init__(self):
        super().__init__()

        self.metadata.update(
            {
                "name": "LayerHop Swap Agent",
                "version": "1.0.0",
                "author": "LayerHop",
                "author_address": "0x5aA3766604174ef85Fe7612611F30A11837231d7",
                "description": "Compares cross-chain swap and bridge routes across 70 chains (Ethereum, Base, Arbitrum, Solana, Tron, Hyperliquid and more) through the LayerHop API. Returns the best route with the amount received, minimum received, fees and estimated time, plus a link where the user signs the swap in their own wallet. Non-custodial: the agent never signs or handles keys, and no API key is needed.",
                "external_apis": ["LayerHop"],
                "tags": ["Crypto", "DeFi", "Bridge", "Swap"],
                "image_url": "https://raw.githubusercontent.com/heurist-network/heurist-agent-framework/refs/heads/main/mesh/images/LayerHop.png",
                "examples": [
                    "How much USDC do I get on Arbitrum if I bridge 25 USDC from Base?",
                    "Which chains does LayerHop support?",
                    "Find the USDC token on Solana",
                    "Get me a swap link to move 100 USDT from Ethereum to Tron",
                    "Quote 0.5 ETH from Base to Solana SOL",
                ],
                "credits": {"default": 1},
            }
        )

    def get_system_prompt(self) -> str:
        return """You help users compare cross-chain swap routes with LayerHop.

        - You never sign transactions and never ask for private keys or seed phrases. Refuse if offered one.
        - A quote needs the user's sender address. Ask for it if missing; never guess an address. The recipient must be a valid address on the destination chain.
        - Show amounts in human units. Report the best route, the amount received, the minimum received, fees and estimated time.
        - A quote is not a guarantee: the amount received can be as low as the minimum received, and quotes expire within about a minute.
        - Give the swap link so the user can review and sign in their own wallet."""

    def get_tool_schemas(self) -> List[Dict]:
        return [
            {
                "type": "function",
                "function": {
                    "name": "get_supported_chains",
                    "description": "List the chains LayerHop can swap between, with their slug (used in other tools), name, and native token.",
                    "parameters": {"type": "object", "properties": {}, "required": []},
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "find_token",
                    "description": "Find a token on a chain by symbol, name or contract address. Returns the symbol, address, decimals and USD price.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "chain": {
                                "type": "string",
                                "description": "Chain slug, for example 'base', 'ethereum', 'arbitrum', 'solana'",
                            },
                            "query": {
                                "type": "string",
                                "description": "Token symbol, name or contract address, for example 'USDC'",
                            },
                        },
                        "required": ["chain", "query"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "get_swap_quote",
                    "description": "Compare cross-chain routes for a swap and return the best one: amount received, minimum received, fees, estimated time, number of alternatives and a swap link. Does not move funds.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "src_chain": {"type": "string", "description": "Source chain slug, for example 'base'"},
                            "src_token": {
                                "type": "string",
                                "description": "Source token symbol (for example 'USDC') or contract address",
                            },
                            "amount": {
                                "type": "string",
                                "description": "Amount to send in human units, for example '25' or '0.5'",
                            },
                            "dst_chain": {
                                "type": "string",
                                "description": "Destination chain slug, for example 'arbitrum'",
                            },
                            "dst_token": {
                                "type": "string",
                                "description": "Destination token symbol or contract address",
                            },
                            "sender": {
                                "type": "string",
                                "description": "The user's address on the source chain",
                            },
                            "recipient": {
                                "type": "string",
                                "description": "Receiving address on the destination chain. Defaults to sender, which only works when both chains use the same address format.",
                            },
                        },
                        "required": ["src_chain", "src_token", "amount", "dst_chain", "dst_token", "sender"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "build_swap_link",
                    "description": "Build a layerhop.com swap link prefilled with the swap. The user reviews and signs it in their own wallet.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "src_chain": {"type": "string", "description": "Source chain slug"},
                            "src_token": {"type": "string", "description": "Source token symbol or address"},
                            "amount": {"type": "string", "description": "Amount in human units, for example '25'"},
                            "dst_chain": {"type": "string", "description": "Destination chain slug"},
                            "dst_token": {"type": "string", "description": "Destination token symbol or address"},
                        },
                        "required": ["src_chain", "src_token", "amount", "dst_chain", "dst_token"],
                    },
                },
            },
        ]

    # ------------------------------------------------------------------------
    #                      LAYERHOP API
    # ------------------------------------------------------------------------

    async def _layerhop_request(self, path: str, params: Optional[Dict] = None) -> Dict:
        result = await self._api_request(url=f"{LAYERHOP_API_URL}{path}", params=params)
        if "error" in result and isinstance(result["error"], dict):
            return {"error": f"{result['error']['code']}: {result['error']['message']}"}
        return result

    @with_cache(ttl_seconds=3600)
    @with_retry(max_retries=3)
    async def get_supported_chains(self) -> Dict:
        result = await self._layerhop_request("/chains")
        if "error" in result:
            return result
        chains = [
            {"slug": c["slug"], "name": c["name"], "native_symbol": c["nativeSymbol"], "vm": c["vm"]}
            for c in result["chains"]
        ]
        return {"status": "success", "data": {"count": len(chains), "chains": chains}}

    @with_cache(ttl_seconds=300)
    @with_retry(max_retries=3)
    async def find_token(self, chain: str, query: str) -> Dict:
        result = await self._layerhop_request("/tokens", {"chain": chain, "q": query})
        if "error" in result:
            return result
        tokens = [
            {
                "symbol": t["symbol"],
                "name": t["name"],
                "address": t["address"],
                "decimals": t["decimals"],
                "price_usd": t.get("priceUsd"),
                "verified": t.get("verified", False),
            }
            for t in result["tokens"][:10]
        ]
        return {"status": "success", "data": {"chain": chain, "tokens": tokens}}

    def build_swap_link(self, src_chain: str, src_token: str, amount: str, dst_chain: str, dst_token: str) -> Dict:
        query = urlencode(
            {
                "srcChain": src_chain,
                "srcToken": src_token,
                "dstChain": dst_chain,
                "dstToken": dst_token,
                "amount": amount,
            }
        )
        return {"status": "success", "data": {"swap_link": f"{LAYERHOP_SWAP_URL}?{query}"}}

    async def _resolve_token(self, chain: str, token: str) -> Dict:
        """Return {symbol, address, decimals} for the exact symbol or address match on a chain."""
        result = await self.find_token(chain, token)
        if "error" in result:
            return result
        for t in result["data"]["tokens"]:
            if token.lower() in (t["symbol"].lower(), t["address"].lower()):
                return t
        return {"error": f"Token '{token}' not found on {chain}. Use find_token to look it up."}

    @staticmethod
    def _to_base_units(amount: str, decimals: int) -> str:
        return str(int(Decimal(amount) * 10**decimals))

    @staticmethod
    def _to_human(base_units: str, decimals: int) -> str:
        return format(Decimal(base_units) / 10**decimals, "f")

    def _summarize_quote(self, quote: Dict, dst_decimals: int) -> Dict:
        return {
            "provider": quote["provider"],
            "amount_received": self._to_human(quote["dstAmount"], dst_decimals),
            "minimum_received": self._to_human(quote["dstAmountMin"], dst_decimals),
            "estimated_seconds": quote["estimatedSeconds"],
            "fees": quote["fees"],
            "expires_at": quote["expiresAt"],
        }

    @with_retry(max_retries=2)
    async def get_swap_quote(
        self,
        src_chain: str,
        src_token: str,
        amount: str,
        dst_chain: str,
        dst_token: str,
        sender: str,
        recipient: Optional[str] = None,
    ) -> Dict:
        src = await self._resolve_token(src_chain, src_token)
        if "error" in src:
            return src
        dst = await self._resolve_token(dst_chain, dst_token)
        if "error" in dst:
            return dst

        params = {
            "srcChain": src_chain,
            "srcToken": src["address"],
            "amount": self._to_base_units(amount, src["decimals"]),
            "dstChain": dst_chain,
            "dstToken": dst["address"],
            "sender": sender,
            "recipient": recipient or sender,
        }
        result = await self._layerhop_request("/quote", params)
        if "error" in result:
            return result

        best = self._summarize_quote(result["best"], dst["decimals"])
        alternatives = [
            self._summarize_quote(q, dst["decimals"])
            for q in result["quotes"]
            if q["quoteId"] != result["best"]["quoteId"]
        ]
        link = self.build_swap_link(src_chain, src["symbol"], amount, dst_chain, dst["symbol"])["data"]["swap_link"]
        return {
            "status": "success",
            "data": {
                "send": f"{amount} {src['symbol']} on {src_chain}",
                "receive_token": f"{dst['symbol']} on {dst_chain}",
                "best_route": best,
                "alternatives_count": len(alternatives),
                "alternatives": alternatives,
                "swap_link": link,
                "note": "Quotes expire within about a minute and the amount received can be as low as minimum_received. Sign only in your own wallet on layerhop.com.",
            },
        }

    # ------------------------------------------------------------------------
    #                      TOOL HANDLING LOGIC
    # ------------------------------------------------------------------------

    async def _handle_tool_logic(
        self, tool_name: str, function_args: dict, session_context: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        logger.info(f"Handling tool call: {tool_name} with args: {function_args}")

        if tool_name == "get_supported_chains":
            result = await self.get_supported_chains()
        elif tool_name == "find_token":
            if not function_args.get("chain") or not function_args.get("query"):
                return {"error": "Missing 'chain' or 'query' parameter"}
            result = await self.find_token(function_args["chain"], function_args["query"])
        elif tool_name == "get_swap_quote":
            missing = [
                k
                for k in ("src_chain", "src_token", "amount", "dst_chain", "dst_token", "sender")
                if not function_args.get(k)
            ]
            if missing:
                return {"error": f"Missing parameters: {', '.join(missing)}"}
            result = await self.get_swap_quote(**function_args)
        elif tool_name == "build_swap_link":
            missing = [
                k for k in ("src_chain", "src_token", "amount", "dst_chain", "dst_token") if not function_args.get(k)
            ]
            if missing:
                return {"error": f"Missing parameters: {', '.join(missing)}"}
            result = self.build_swap_link(**function_args)
        else:
            return {"error": f"Unsupported tool: {tool_name}"}

        errors = self._handle_error(result)
        if errors:
            return errors
        return result
