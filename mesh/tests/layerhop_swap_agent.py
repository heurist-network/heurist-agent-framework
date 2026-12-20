import asyncio
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).parent.parent.parent))

from mesh.agents.layerhop_swap_agent import LayerHopSwapAgent
from mesh.tests._test_agents import test_agent

TEST_CASES = {
    "supported_chains_test": {
        "input": {"tool": "get_supported_chains", "tool_arguments": {}},
        "description": "List the chains LayerHop supports",
    },
    "find_token_test": {
        "input": {"tool": "find_token", "tool_arguments": {"chain": "base", "query": "USDC"}},
        "description": "Find USDC on Base",
    },
    "swap_quote_test": {
        "input": {
            "tool": "get_swap_quote",
            "tool_arguments": {
                "src_chain": "base",
                "src_token": "USDC",
                "amount": "25",
                "dst_chain": "arbitrum",
                "dst_token": "USDC",
                "sender": "0x5aA3766604174ef85Fe7612611F30A11837231d7",
            },
        },
        "description": "Quote 25 USDC from Base to Arbitrum",
    },
    "swap_link_test": {
        "input": {
            "tool": "build_swap_link",
            "tool_arguments": {
                "src_chain": "base",
                "src_token": "USDC",
                "amount": "25",
                "dst_chain": "arbitrum",
                "dst_token": "USDC",
            },
        },
        "description": "Build a swap link for 25 USDC from Base to Arbitrum",
    },
}


if __name__ == "__main__":
    asyncio.run(test_agent(LayerHopSwapAgent, TEST_CASES))
