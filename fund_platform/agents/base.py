"""Base agent class wrapping Claude claude-opus-4-6 with adaptive thinking and tool use."""

from __future__ import annotations

import json
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

import anthropic

from fund_platform.core.config import settings
from fund_platform.core.logging import logger


@dataclass
class AgentContext:
    """Data bundle passed to each agent for a research cycle."""
    cycle_id: str
    symbols: List[str]
    market_snapshots: Dict[str, Any] = field(default_factory=dict)
    technicals: Dict[str, Any] = field(default_factory=dict)
    news_sentiment: Dict[str, Any] = field(default_factory=dict)
    alt_data: Dict[str, Any] = field(default_factory=dict)
    current_positions: Dict[str, Any] = field(default_factory=dict)
    portfolio_summary: Dict[str, Any] = field(default_factory=dict)
    timestamp: str = field(default_factory=lambda: datetime.utcnow().isoformat())


@dataclass
class AgentSignal:
    """Structured output from an agent research run."""
    agent_type: str
    symbol: Optional[str]
    theme: Optional[str]
    direction: str           # long | short | neutral
    conviction: float        # 0–1
    rationale: str
    key_risks: List[str]
    catalysts: List[str]
    time_horizon_days: int
    raw_output: str
    tokens_used: int = 0


class ToolDefinition:
    """Helper to build Claude tool definitions."""

    @staticmethod
    def make(name: str, description: str, properties: Dict[str, Any], required: List[str]) -> Dict:
        return {
            "name": name,
            "description": description,
            "input_schema": {
                "type": "object",
                "properties": properties,
                "required": required,
            },
        }


class BaseAgent(ABC):
    """
    Base for all specialized research agents.

    Implements the Claude agentic tool-use loop with:
    - Adaptive thinking (claude-opus-4-6)
    - Streaming for long completions
    - Structured JSON output via tool call
    - Full conversation history for multi-turn research
    """

    MODEL = "claude-opus-4-6"
    MAX_TOKENS = 8192
    MAX_LOOP_ITERATIONS = 10

    def __init__(self):
        self.client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
        self._tools = self._build_tools()
        self._tool_handlers: Dict[str, Callable] = self._build_tool_handlers()

    @property
    @abstractmethod
    def agent_type(self) -> str:
        """Return the agent's type string (e.g., 'macro')."""

    @property
    @abstractmethod
    def system_prompt(self) -> str:
        """Return the system prompt that defines this agent's persona and mission."""

    def _build_tools(self) -> List[Dict]:
        """
        Default tools available to all agents.
        Subclasses can extend by calling super()._build_tools() + [...].
        """
        return [
            ToolDefinition.make(
                name="emit_signal",
                description=(
                    "Emit a structured investment signal after completing research. "
                    "Call this tool ONCE when you have formed your thesis."
                ),
                properties={
                    "symbol": {
                        "type": "string",
                        "description": "Ticker symbol (e.g. AAPL) or null for thematic signals",
                    },
                    "theme": {
                        "type": "string",
                        "description": "Thematic label (e.g. 'AI Infrastructure Buildout') or null",
                    },
                    "direction": {
                        "type": "string",
                        "enum": ["long", "short", "neutral"],
                        "description": "Directional view on this name/theme",
                    },
                    "conviction": {
                        "type": "number",
                        "description": "Conviction score 0.0 (lowest) to 1.0 (highest)",
                    },
                    "rationale": {
                        "type": "string",
                        "description": "Full thesis rationale (2–5 paragraphs)",
                    },
                    "key_risks": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Top 3–5 risks to the thesis",
                    },
                    "catalysts": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Near-term catalysts that could confirm the thesis",
                    },
                    "time_horizon_days": {
                        "type": "integer",
                        "description": "Expected time horizon in trading days (e.g. 30, 90, 252)",
                    },
                },
                required=["direction", "conviction", "rationale", "key_risks", "catalysts", "time_horizon_days"],
            ),
            ToolDefinition.make(
                name="request_more_data",
                description="Request additional data points needed for your analysis.",
                properties={
                    "data_type": {
                        "type": "string",
                        "enum": ["earnings", "options_flow", "insider_trades", "macro", "sector"],
                        "description": "Type of additional data needed",
                    },
                    "symbols": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Specific symbols you need data for",
                    },
                    "reason": {
                        "type": "string",
                        "description": "Why you need this data",
                    },
                },
                required=["data_type", "reason"],
            ),
        ]

    def _build_tool_handlers(self) -> Dict[str, Callable]:
        return {
            "request_more_data": self._handle_request_more_data,
        }

    def _handle_request_more_data(self, tool_input: Dict) -> str:
        """Default handler – returns a placeholder. Orchestrator can inject real data."""
        data_type = tool_input.get("data_type", "unknown")
        symbols = tool_input.get("symbols", [])
        return json.dumps({
            "status": "data_unavailable",
            "message": f"Live {data_type} data is not available in this cycle. "
                       "Base your analysis on the data already provided.",
            "symbols": symbols,
        })

    def _build_user_message(self, context: AgentContext) -> str:
        """Serialize the AgentContext into a rich research brief."""
        parts = [
            f"# Research Cycle: {context.cycle_id}",
            f"**Timestamp:** {context.timestamp}",
            f"**Watchlist:** {', '.join(context.symbols)}",
            "",
            "## Market Snapshots",
        ]

        for sym, snap in context.market_snapshots.items():
            parts.append(f"### {sym}")
            parts.append(f"- Close: ${snap.get('close', 'N/A'):.2f}" if isinstance(snap.get('close'), (int, float)) else f"- Close: {snap.get('close', 'N/A')}")
            for k, v in snap.items():
                if k not in ("symbol", "close", "timestamp") and v:
                    parts.append(f"- {k}: {v}")
            if sym in context.technicals:
                t = context.technicals[sym]
                parts.append(f"- RSI(14): {t.get('rsi_14', 'N/A')}")
                parts.append(f"- SMA20: {t.get('sma_20', 'N/A')}, SMA200: {t.get('sma_200', 'N/A')}")
                parts.append(f"- % above SMA200: {t.get('pct_above_sma200', 'N/A')}")
            parts.append("")

        if context.news_sentiment:
            parts.append("## News Sentiment (24h)")
            for sym, sent in context.news_sentiment.items():
                parts.append(f"- **{sym}**: {sent.get('label', 'neutral')} (score: {sent.get('avg_sentiment', 0):.2f}, {sent.get('count', 0)} articles)")
                for h in sent.get("headlines", []):
                    parts.append(f"  - {h}")
            parts.append("")

        if context.alt_data:
            macro = context.alt_data.get("macro_indicators", {})
            if macro:
                parts.append("## Macro Indicators")
                for k, v in macro.items():
                    if isinstance(v, dict):
                        parts.append(f"- {k}: {v.get('value', 'N/A')} {v.get('unit', '')}")
                parts.append("")

            fg = context.alt_data.get("fear_greed_index", {})
            if fg:
                parts.append(f"## Market Sentiment: {fg.get('label', 'N/A')} ({fg.get('score', 'N/A')}/100)")
                parts.append("")

            sectors = context.alt_data.get("sector_performance", {})
            if sectors:
                parts.append("## Sector Performance (1M)")
                for sec, data in sorted(sectors.items(), key=lambda x: x[1].get("return_1m_pct", 0), reverse=True):
                    parts.append(f"- {sec} ({data.get('etf', '')}): {data.get('return_1m_pct', 0):+.1f}% (1M), {data.get('return_5d_pct', 0):+.1f}% (5D)")
                parts.append("")

        if context.current_positions:
            parts.append("## Current Portfolio Positions")
            for sym, pos in context.current_positions.items():
                parts.append(f"- {sym}: {pos.get('quantity', 0):.0f} shares @ ${pos.get('avg_cost', 0):.2f} | Unrealized P&L: {pos.get('unrealized_pnl_pct', 0):+.1f}%")
            parts.append("")

        if context.portfolio_summary:
            ps = context.portfolio_summary
            parts.append(f"## Portfolio Summary")
            parts.append(f"- Total Value: ${ps.get('total_value', 0):,.0f}")
            parts.append(f"- Cash: ${ps.get('cash', 0):,.0f} ({ps.get('cash_pct', 0):.1%})")
            parts.append(f"- Daily P&L: {ps.get('daily_return_pct', 0):+.2f}%")
            parts.append("")

        parts.append(
            "---\nPlease analyze the above data thoroughly using your domain expertise. "
            "When you have formed a clear thesis on any name or theme, call the `emit_signal` tool."
        )

        return "\n".join(parts)

    def run(self, context: AgentContext) -> List[AgentSignal]:
        """
        Execute the agent's research loop and return a list of signals.
        Uses Claude claude-opus-4-6 with adaptive thinking and tool use.
        """
        user_message = self._build_user_message(context)
        messages = [{"role": "user", "content": user_message}]

        signals: List[AgentSignal] = []
        total_tokens = 0

        logger.info(f"[{self.agent_type}] Starting research cycle {context.cycle_id}")
        start_time = time.time()

        for iteration in range(self.MAX_LOOP_ITERATIONS):
            try:
                # Use streaming for long completions
                with self.client.messages.stream(
                    model=self.MODEL,
                    max_tokens=self.MAX_TOKENS,
                    thinking={"type": "adaptive"},
                    system=self.system_prompt,
                    tools=self._tools,
                    messages=messages,
                ) as stream:
                    response = stream.get_final_message()

                total_tokens += response.usage.input_tokens + response.usage.output_tokens

                # Build assistant content list for history
                assistant_content = response.content

                # Check stop reason
                if response.stop_reason == "end_turn":
                    messages.append({"role": "assistant", "content": assistant_content})
                    logger.info(f"[{self.agent_type}] Completed naturally after {iteration + 1} iterations")
                    break

                if response.stop_reason != "tool_use":
                    messages.append({"role": "assistant", "content": assistant_content})
                    break

                # Process tool calls
                tool_results = []
                for block in response.content:
                    if block.type != "tool_use":
                        continue

                    tool_name = block.name
                    tool_input = block.input

                    logger.debug(f"[{self.agent_type}] Tool call: {tool_name}")

                    if tool_name == "emit_signal":
                        signal = AgentSignal(
                            agent_type=self.agent_type,
                            symbol=tool_input.get("symbol"),
                            theme=tool_input.get("theme"),
                            direction=tool_input.get("direction", "neutral"),
                            conviction=float(tool_input.get("conviction", 0.5)),
                            rationale=tool_input.get("rationale", ""),
                            key_risks=tool_input.get("key_risks", []),
                            catalysts=tool_input.get("catalysts", []),
                            time_horizon_days=int(tool_input.get("time_horizon_days", 30)),
                            raw_output=user_message,
                            tokens_used=total_tokens,
                        )
                        signals.append(signal)
                        logger.info(
                            f"[{self.agent_type}] Signal emitted: {signal.symbol or signal.theme} "
                            f"→ {signal.direction} (conviction: {signal.conviction:.0%})"
                        )
                        tool_results.append({
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": json.dumps({"status": "signal_recorded", "signal_count": len(signals)}),
                        })

                    elif tool_name in self._tool_handlers:
                        result = self._tool_handlers[tool_name](tool_input)
                        tool_results.append({
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": result,
                        })
                    else:
                        tool_results.append({
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": json.dumps({"error": f"Unknown tool: {tool_name}"}),
                            "is_error": True,
                        })

                messages.append({"role": "assistant", "content": assistant_content})
                messages.append({"role": "user", "content": tool_results})

            except anthropic.RateLimitError:
                logger.warning(f"[{self.agent_type}] Rate limited – waiting 60s")
                time.sleep(60)
                continue
            except anthropic.APIError as exc:
                logger.error(f"[{self.agent_type}] API error: {exc}")
                break

        elapsed = time.time() - start_time
        logger.info(
            f"[{self.agent_type}] Cycle complete: {len(signals)} signals, "
            f"{total_tokens} tokens, {elapsed:.1f}s"
        )
        return signals
