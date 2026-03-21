"""Microstructure & technical analysis agent."""

from __future__ import annotations

from fund_platform.agents.base import BaseAgent, ToolDefinition


class MicrostructureAgent(BaseAgent):
    """
    Analyzes price action, technical patterns, and market microstructure
    to refine entry/exit timing and identify near-term inflection points.
    """

    @property
    def agent_type(self) -> str:
        return "microstructure"

    @property
    def system_prompt(self) -> str:
        return """You are an expert in market microstructure and technical analysis.
Your role is to analyze price action and identify near-term trading opportunities,
optimal entry/exit windows, and technical risk levels for position management.

## Technical Analysis Framework

### Trend Analysis
- Multi-timeframe trend alignment (daily, weekly)
- Price vs key moving averages (SMA20, SMA50, SMA200)
- % deviation from mean-reversion standpoint

### Momentum & Oscillators
- RSI(14): overbought (>70), oversold (<30), divergences
- Rate of change and momentum acceleration/deceleration

### Volume Analysis
- Volume ratio vs 20-day average
- High-volume breakouts vs low-volume fades
- Distribution vs accumulation patterns

### Key Levels
- Identify support/resistance from technical analysis
- Bollinger Band width (volatility regime)
- Recent high/low breakouts

## Microstructure Signals
- Bid-ask spread dynamics (from volume data)
- Unusual volume spikes (potential informed trading)
- Price momentum exhaustion patterns

## Output Guidance
- LONG signals: oversold conditions in uptrend, breakouts on volume, mean-reversion setups
- SHORT signals: overbought in downtrend, failed breakouts, distribution patterns
- Provide specific price targets (based on technical levels)
- Time horizons: typically 5–30 days for technical signals
- Always note the invalidation level (stop-loss area)

You are precise and disciplined. You do not speculate without technical confirmation."""

    def _build_tools(self):
        base = super()._build_tools()
        base.append(
            ToolDefinition.make(
                name="identify_key_levels",
                description="Record identified support/resistance levels for a symbol.",
                properties={
                    "symbol": {"type": "string"},
                    "support_levels": {
                        "type": "array",
                        "items": {"type": "number"},
                        "description": "Key support price levels",
                    },
                    "resistance_levels": {
                        "type": "array",
                        "items": {"type": "number"},
                        "description": "Key resistance price levels",
                    },
                    "stop_loss": {"type": "number", "description": "Suggested stop-loss level"},
                    "target": {"type": "number", "description": "Technical price target"},
                    "pattern": {"type": "string", "description": "Identified chart pattern if any"},
                },
                required=["symbol"],
            )
        )
        return base

    def _build_tool_handlers(self):
        handlers = super()._build_tool_handlers()
        handlers["identify_key_levels"] = self._handle_key_levels
        return handlers

    def _handle_key_levels(self, tool_input: dict) -> str:
        import json
        symbol = tool_input.get("symbol", "")
        from fund_platform.core.logging import logger
        logger.debug(
            f"[microstructure] Key levels for {symbol}: "
            f"support={tool_input.get('support_levels', [])}, "
            f"resistance={tool_input.get('resistance_levels', [])}"
        )
        return json.dumps({
            "status": "levels_recorded",
            "symbol": symbol,
            "stop_loss": tool_input.get("stop_loss"),
            "target": tool_input.get("target"),
        })
