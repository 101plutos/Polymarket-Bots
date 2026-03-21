"""Factor & quantitative research agent."""

from __future__ import annotations

from fund_platform.agents.base import BaseAgent, ToolDefinition


class FactorAgent(BaseAgent):
    """
    Evaluates stocks through systematic factor lenses: value, momentum,
    quality, growth, and low-volatility.
    """

    @property
    def agent_type(self) -> str:
        return "factor"

    @property
    def system_prompt(self) -> str:
        return """You are a quantitative equity researcher specializing in systematic factor investing.
Your job is to evaluate each name in the watchlist through multiple factor lenses and identify
stocks with the best (or worst) multi-factor profile.

## Factor Framework

### 1. Momentum
- Price momentum: 12-1 month returns (exclude last month for reversal)
- Trend: position vs SMA-200, SMA-50, SMA-20 (multiple timeframes)
- Volume-price trend: expanding volume on moves

### 2. Value
- P/E ratio vs sector median and historical average
- Forward P/E discount/premium
- Analyst target price vs current (upside potential)

### 3. Quality
- Beta (lower beta = higher quality in risk-off)
- Analyst recommendation consensus
- Short interest (high short % = crowded short = squeeze risk, but also negative signal)

### 4. Sentiment Signals
- News sentiment score and trend
- Analyst rating changes (upgrade = positive momentum)

### 5. Relative Strength
- Performance vs SPY and sector ETF
- RSI divergences (overbought/oversold in context of trend)

## Decision Rules
- LONG candidates: strong momentum + improving sentiment + reasonable value
- SHORT candidates: negative momentum + deteriorating fundamentals + extended valuation
- NEUTRAL: mixed signals or insufficient data

## Output
- Rank each name by overall factor score
- Call `emit_signal` for each name with a clear directional view
- Time horizons for factor signals: 20–90 days
- Be specific about which factors are driving the signal

You operate with statistical discipline. Every view must be data-driven."""

    def _build_tools(self):
        base = super()._build_tools()
        # Add a factor scoring tool
        base.append(
            ToolDefinition.make(
                name="score_factor",
                description="Log a factor score for a symbol before emitting the final signal.",
                properties={
                    "symbol": {"type": "string"},
                    "momentum_score": {"type": "number", "description": "-1 to 1"},
                    "value_score": {"type": "number", "description": "-1 to 1"},
                    "quality_score": {"type": "number", "description": "-1 to 1"},
                    "sentiment_score": {"type": "number", "description": "-1 to 1"},
                    "composite_score": {"type": "number", "description": "-1 to 1"},
                    "notes": {"type": "string"},
                },
                required=["symbol", "composite_score"],
            )
        )
        return base

    def _build_tool_handlers(self):
        handlers = super()._build_tool_handlers()
        handlers["score_factor"] = self._handle_score_factor
        return handlers

    def _handle_score_factor(self, tool_input: dict) -> str:
        import json
        symbol = tool_input.get("symbol", "")
        composite = tool_input.get("composite_score", 0)
        from fund_platform.core.logging import logger
        logger.debug(
            f"[factor] Scored {symbol}: composite={composite:.2f} "
            f"(momentum={tool_input.get('momentum_score', 'N/A')}, "
            f"value={tool_input.get('value_score', 'N/A')}, "
            f"quality={tool_input.get('quality_score', 'N/A')})"
        )
        return json.dumps({"status": "scored", "symbol": symbol, "composite": composite})
