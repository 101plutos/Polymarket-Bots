"""
Master orchestrator: runs the research → risk → execution loop.

Flow per cycle:
  1. Ingest fresh data (market, news, alt data)
  2. Spin up all 4 specialized agents concurrently
  3. Aggregate signals → synthesize into trade plans via Claude
  4. Risk-check each plan
  5. Execute approved plans via broker adapter
  6. Generate IC memo
  7. Log everything to audit trail
"""

from __future__ import annotations

import json
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Any, Dict, List, Optional

import anthropic

from fund_platform.agents.alt_data_agent import AltDataAgent
from fund_platform.agents.base import AgentContext, AgentSignal
from fund_platform.agents.factor import FactorAgent
from fund_platform.agents.macro import MacroAgent
from fund_platform.agents.microstructure import MicrostructureAgent
from fund_platform.core.config import settings
from fund_platform.core.logging import logger


class Orchestrator:
    """Coordinates all agents and drives the end-to-end fund workflow."""

    def __init__(self):
        self.client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
        self.macro_agent = MacroAgent()
        self.factor_agent = FactorAgent()
        self.micro_agent = MicrostructureAgent()
        self.alt_data_agent = AltDataAgent()

        # Lazy imports to avoid circular dependencies
        self._risk_checker = None
        self._executor = None
        self._audit_logger = None
        self._ic_memo_generator = None
        self._portfolio = None

    def _get_risk_checker(self):
        if not self._risk_checker:
            from fund_platform.risk.guardrails import RiskGuardrails
            self._risk_checker = RiskGuardrails()
        return self._risk_checker

    def _get_executor(self):
        if not self._executor:
            from fund_platform.execution.executor import TradeExecutor
            self._executor = TradeExecutor()
        return self._executor

    def _get_audit_logger(self):
        if not self._audit_logger:
            from fund_platform.compliance.audit_logger import AuditLogger
            self._audit_logger = AuditLogger()
        return self._audit_logger

    def _get_ic_memo_generator(self):
        if not self._ic_memo_generator:
            from fund_platform.compliance.ic_memo import ICMemoGenerator
            self._ic_memo_generator = ICMemoGenerator()
        return self._ic_memo_generator

    def _get_portfolio(self):
        if not self._portfolio:
            from fund_platform.execution.executor import TradeExecutor
            self._portfolio = self._get_executor().get_portfolio_summary()
        return self._portfolio

    # ── Data collection ────────────────────────────────────────────────────

    def _collect_context(self, cycle_id: str, symbols: List[str]) -> AgentContext:
        """Fetch all data and assemble an AgentContext."""
        from fund_platform.data.ingestion.market_data import market_ingester
        from fund_platform.data.ingestion.news_feed import news_ingester
        from fund_platform.data.ingestion.alt_data import alt_data_ingester
        from fund_platform.execution.brokers.paper import PaperBroker

        logger.info(f"[orchestrator] Collecting context for cycle {cycle_id}")

        # Market data
        snapshots_raw = market_ingester.fetch_all_snapshots(symbols)
        snapshots = {sym: snap.to_dict() for sym, snap in snapshots_raw.items()}

        # Technicals
        technicals = {}
        for sym in symbols:
            hist = market_ingester.fetch_history(sym, period="1y")
            if hist is not None:
                technicals[sym] = market_ingester.compute_technicals(hist)

        # News
        news_ingester.fetch_all_for_watchlist(symbols)
        news_sentiment = news_ingester.get_sentiment_summary(symbols)

        # Alt data
        alt_data = alt_data_ingester.get_full_alt_data_context(symbols)

        # Portfolio state
        executor = self._get_executor()
        portfolio_summary = executor.get_portfolio_summary()
        current_positions = executor.get_positions()

        return AgentContext(
            cycle_id=cycle_id,
            symbols=symbols,
            market_snapshots=snapshots,
            technicals=technicals,
            news_sentiment=news_sentiment,
            alt_data=alt_data,
            current_positions=current_positions,
            portfolio_summary=portfolio_summary,
        )

    # ── Parallel agent execution ───────────────────────────────────────────

    def _run_agents_parallel(self, context: AgentContext) -> Dict[str, List[AgentSignal]]:
        """Run all 4 agents concurrently using threads."""
        agents = {
            "macro": self.macro_agent,
            "factor": self.factor_agent,
            "microstructure": self.micro_agent,
            "alt_data": self.alt_data_agent,
        }
        results: Dict[str, List[AgentSignal]] = {}

        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = {
                pool.submit(agent.run, context): name
                for name, agent in agents.items()
            }
            for future in as_completed(futures):
                name = futures[future]
                try:
                    signals = future.result()
                    results[name] = signals
                    logger.info(f"[orchestrator] {name} agent: {len(signals)} signals")
                except Exception as exc:
                    logger.error(f"[orchestrator] {name} agent failed: {exc}")
                    results[name] = []

        return results

    # ── Signal synthesis → Trade plans ────────────────────────────────────

    def _synthesize_signals(
        self,
        agent_signals: Dict[str, List[AgentSignal]],
        context: AgentContext,
    ) -> List[Dict[str, Any]]:
        """
        Use Claude to synthesize multi-agent signals into a ranked list
        of trade plans with position sizing.
        """
        all_signals = []
        for agent_name, signals in agent_signals.items():
            for sig in signals:
                all_signals.append({
                    "agent": agent_name,
                    "symbol": sig.symbol,
                    "theme": sig.theme,
                    "direction": sig.direction,
                    "conviction": sig.conviction,
                    "rationale": sig.rationale[:500],
                    "key_risks": sig.key_risks,
                    "catalysts": sig.catalysts,
                    "time_horizon_days": sig.time_horizon_days,
                })

        if not all_signals:
            logger.warning("[orchestrator] No signals from any agent – skipping synthesis")
            return []

        portfolio = context.portfolio_summary
        total_value = portfolio.get("total_value", settings.paper_initial_capital)
        cash = portfolio.get("cash", total_value)

        prompt = f"""You are the Chief Investment Officer of {settings.fund_name}.
You have received the following signals from your specialized research agents:

```json
{json.dumps(all_signals, indent=2)}
```

**Portfolio State:**
- Total Value: ${total_value:,.0f}
- Available Cash: ${cash:,.0f}
- Max position size: {settings.max_position_pct:.0%} of portfolio
- Current positions: {list(context.current_positions.keys())}

**Your Task:**
Synthesize these signals into a prioritized list of trade plans. For each:
1. Determine if multiple agents agree (reinforces conviction)
2. Resolve conflicting signals (explain your decision)
3. Size each position according to conviction and risk (Kelly-like sizing)
4. Only include actionable trades (direction != neutral OR close existing positions)

Output a JSON array of trade plans with this structure:
{{
  "trade_plans": [
    {{
      "symbol": "AAPL",
      "side": "buy",
      "target_weight": 0.08,
      "rationale": "Cross-agent conviction: macro tailwind + factor strength + technical breakout",
      "combined_conviction": 0.75,
      "supporting_agents": ["macro", "factor"],
      "conflicting_agents": [],
      "time_horizon_days": 60,
      "stop_loss_offset_pct": 0.05,
      "take_profit_offset_pct": 0.15
    }}
  ]
}}

Rules:
- Maximum 5 new trade plans per cycle
- target_weight is fraction of total portfolio (0.0 to {settings.max_position_pct})
- Only include trades where combined_conviction > 0.50
- Sell plans for positions where agents signal reversal
- Respond with ONLY the JSON object, no other text."""

        try:
            response = self.client.messages.create(
                model="claude-opus-4-6",
                max_tokens=4096,
                thinking={"type": "adaptive"},
                messages=[{"role": "user", "content": prompt}],
            )

            text = next((b.text for b in response.content if b.type == "text"), "")
            # Strip markdown code fences if present
            text = text.strip()
            if text.startswith("```"):
                text = text.split("```")[1]
                if text.startswith("json"):
                    text = text[4:]
                text = text.rsplit("```", 1)[0]

            data = json.loads(text.strip())
            trade_plans = data.get("trade_plans", [])
            logger.info(f"[orchestrator] Synthesized {len(trade_plans)} trade plans")
            return trade_plans

        except Exception as exc:
            logger.error(f"[orchestrator] Signal synthesis failed: {exc}")
            return []

    # ── Main loop ─────────────────────────────────────────────────────────

    def run_cycle(self, symbols: Optional[List[str]] = None) -> Dict[str, Any]:
        """
        Execute one complete research → risk → execution cycle.
        Returns a summary dict.
        """
        cycle_id = f"cycle_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
        symbols = symbols or settings.watchlist_symbols

        logger.info(f"{'='*60}")
        logger.info(f"[orchestrator] Starting cycle: {cycle_id}")
        logger.info(f"[orchestrator] Watchlist: {symbols}")
        logger.info(f"{'='*60}")

        audit = self._get_audit_logger()
        audit.log(
            event_type="cycle_start",
            actor="orchestrator",
            description=f"Research cycle {cycle_id} started",
            payload={"cycle_id": cycle_id, "symbols": symbols},
        )

        cycle_start = time.time()
        result = {
            "cycle_id": cycle_id,
            "symbols": symbols,
            "signals": [],
            "trade_plans": [],
            "orders": [],
            "errors": [],
        }

        try:
            # 1. Collect data
            context = self._collect_context(cycle_id, symbols)

            # 2. Run agents
            agent_signals = self._run_agents_parallel(context)
            all_signals = [s for signals in agent_signals.values() for s in signals]
            result["signals"] = [
                {"agent": s.agent_type, "symbol": s.symbol, "direction": s.direction, "conviction": s.conviction}
                for s in all_signals
            ]

            # 3. Synthesize into trade plans
            trade_plans_raw = self._synthesize_signals(agent_signals, context)

            # 4. Risk-check and execute each plan
            risk_checker = self._get_risk_checker()
            executor = self._get_executor()

            for plan in trade_plans_raw:
                symbol = plan.get("symbol", "")
                if not symbol:
                    continue

                # Build TradePlan object
                from fund_platform.execution.trade_plan import TradePlan, build_trade_plan
                from fund_platform.data.ingestion.market_data import market_ingester

                snap = context.market_snapshots.get(symbol, {})
                current_price = snap.get("close", 0.0)
                if not current_price:
                    continue

                portfolio_value = context.portfolio_summary.get("total_value", settings.paper_initial_capital)

                trade_plan = build_trade_plan(
                    symbol=symbol,
                    side=plan.get("side", "buy"),
                    target_weight=plan.get("target_weight", 0.05),
                    current_price=current_price,
                    portfolio_value=portfolio_value,
                    rationale=plan.get("rationale", ""),
                    conviction=plan.get("combined_conviction", 0.5),
                    stop_loss_offset_pct=plan.get("stop_loss_offset_pct", 0.05),
                    take_profit_offset_pct=plan.get("take_profit_offset_pct", 0.15),
                )

                # Risk check
                risk_result = risk_checker.check(trade_plan, context)
                trade_plan.risk_status = risk_result.status
                trade_plan.risk_notes = risk_result.notes

                result["trade_plans"].append({
                    "symbol": symbol,
                    "side": plan.get("side"),
                    "target_weight": plan.get("target_weight"),
                    "risk_status": risk_result.status,
                    "risk_notes": risk_result.notes,
                })

                audit.log(
                    event_type="trade_plan_created",
                    actor="orchestrator",
                    description=f"Trade plan: {plan.get('side', '').upper()} {symbol}",
                    payload={
                        "symbol": symbol,
                        "side": plan.get("side"),
                        "target_weight": plan.get("target_weight"),
                        "risk_status": risk_result.status,
                        "conviction": plan.get("combined_conviction"),
                    },
                )

                if risk_result.status == "fail":
                    logger.warning(f"[orchestrator] Trade plan {symbol} FAILED risk check: {risk_result.notes}")
                    continue

                # Execute
                order = executor.execute(trade_plan)
                if order:
                    result["orders"].append({
                        "symbol": symbol,
                        "side": order.side,
                        "quantity": order.quantity,
                        "status": order.status,
                        "fill_price": order.fill_price,
                    })
                    audit.log(
                        event_type="order_placed",
                        actor="orchestrator",
                        description=f"Order placed: {order.side.upper()} {order.quantity:.0f} {symbol}",
                        payload=order.__dict__,
                    )

            # 5. Generate IC memo
            memo_gen = self._get_ic_memo_generator()
            memo = memo_gen.generate(
                cycle_id=cycle_id,
                context=context,
                agent_signals=agent_signals,
                trade_plans=result["trade_plans"],
            )
            result["ic_memo_id"] = memo.id if memo else None

        except Exception as exc:
            logger.error(f"[orchestrator] Cycle {cycle_id} failed: {exc}", exc_info=True)
            result["errors"].append(str(exc))
            audit.log(
                event_type="cycle_error",
                actor="orchestrator",
                description=f"Cycle {cycle_id} encountered an error: {exc}",
                severity="error",
            )

        elapsed = time.time() - cycle_start
        result["elapsed_seconds"] = round(elapsed, 1)

        audit.log(
            event_type="cycle_complete",
            actor="orchestrator",
            description=f"Cycle {cycle_id} completed in {elapsed:.1f}s",
            payload={
                "cycle_id": cycle_id,
                "signals_count": len(result["signals"]),
                "orders_count": len(result["orders"]),
                "elapsed": elapsed,
            },
        )

        logger.info(
            f"[orchestrator] Cycle {cycle_id} done: "
            f"{len(result['signals'])} signals, "
            f"{len(result['trade_plans'])} plans, "
            f"{len(result['orders'])} orders | {elapsed:.1f}s"
        )
        return result
