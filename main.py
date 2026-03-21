#!/usr/bin/env python3
"""
Agentic Fund Platform – Main Entry Point

Usage:
    python main.py serve          # Start the API + dashboard
    python main.py cycle          # Run one research cycle
    python main.py cycle --watch  # Run cycle continuously on schedule
    python main.py backtest       # Run a backtest
    python main.py portfolio      # Print current portfolio
    python main.py audit          # Print recent audit trail
    python main.py reset          # Reset paper portfolio
"""

from __future__ import annotations

import sys
import os

# Ensure project root is on path
sys.path.insert(0, os.path.dirname(__file__))

import json
import time
from pathlib import Path
from typing import List, Optional

try:
    import typer
    from rich.console import Console
    from rich.table import Table
    from rich.panel import Panel
    from rich import print as rprint
    HAS_RICH = True
except ImportError:
    HAS_RICH = False

from fund_platform.core.config import settings
from fund_platform.core.logging import logger

# Create logs directory
Path("logs").mkdir(exist_ok=True)

app = typer.Typer(help="Agentic Fund Platform CLI") if HAS_RICH else None
console = Console() if HAS_RICH else None


def _print_header():
    if HAS_RICH:
        console.print(Panel(
            f"[bold green]⚡ {settings.fund_name}[/bold green]\n"
            f"[dim]Agentic Research → Risk → Execution Platform[/dim]\n"
            f"[dim]Broker: {settings.broker.upper()} | Watchlist: {len(settings.watchlist_symbols)} symbols[/dim]",
            border_style="green",
        ))
    else:
        print(f"\n{'='*60}")
        print(f"  {settings.fund_name} - Agentic Fund Platform")
        print(f"  Broker: {settings.broker.upper()} | Watchlist: {len(settings.watchlist_symbols)} symbols")
        print(f"{'='*60}\n")


def cmd_serve():
    """Start the FastAPI server with the dashboard."""
    _print_header()
    try:
        import uvicorn
        logger.info(f"Starting API server on {settings.api_host}:{settings.api_port}")
        print(f"\n🌐 Dashboard: http://{settings.api_host}:{settings.api_port}")
        print(f"📖 API Docs:  http://{settings.api_host}:{settings.api_port}/docs\n")
        uvicorn.run(
            "fund_platform.api.main:app",
            host=settings.api_host,
            port=settings.api_port,
            reload=False,
            log_level="info",
        )
    except ImportError:
        print("ERROR: uvicorn not installed. Run: pip install uvicorn")
        sys.exit(1)


def cmd_cycle(watch: bool = False, symbols: Optional[str] = None):
    """Run one (or continuous) research cycles."""
    _print_header()

    sym_list = None
    if symbols:
        sym_list = [s.strip().upper() for s in symbols.split(",") if s.strip()]

    from fund_platform.agents.orchestrator import Orchestrator
    orchestrator = Orchestrator()

    def run_once():
        print(f"\n{'─'*60}")
        print(f"  Starting research cycle...")
        print(f"{'─'*60}")
        result = orchestrator.run_cycle(symbols=sym_list)

        print(f"\n✅ Cycle {result['cycle_id']} complete ({result['elapsed_seconds']}s)")
        print(f"   Signals:    {len(result['signals'])}")
        print(f"   Plans:      {len(result['trade_plans'])}")
        print(f"   Orders:     {len(result['orders'])}")
        if result['errors']:
            print(f"   Errors:     {result['errors']}")

        for order in result['orders']:
            print(f"   📦 {order['side'].upper()} {order['quantity']:.0f} {order['symbol']} "
                  f"@ ${order.get('fill_price', 0):.2f}")
        return result

    if not watch:
        run_once()
    else:
        interval = settings.research_loop_interval_minutes * 60
        print(f"\n🔄 Continuous mode: running every {settings.research_loop_interval_minutes} minutes")
        print("   Press Ctrl+C to stop\n")
        while True:
            try:
                run_once()
                print(f"\n💤 Sleeping {settings.research_loop_interval_minutes}m until next cycle...")
                time.sleep(interval)
            except KeyboardInterrupt:
                print("\n\n👋 Stopping continuous mode")
                break
            except Exception as exc:
                logger.error(f"Cycle error: {exc}")
                print(f"\n❌ Cycle error: {exc}")
                print(f"   Retrying in 5 minutes...")
                time.sleep(300)


def cmd_portfolio():
    """Print current portfolio state."""
    _print_header()
    from fund_platform.execution.executor import TradeExecutor

    executor = TradeExecutor()
    summary = executor.get_portfolio_summary()
    positions = executor.get_positions()

    print(f"\n📊 Portfolio Summary ({settings.broker.upper()})")
    print(f"{'─'*50}")
    print(f"  Total Value:  ${summary['total_value']:>12,.2f}")
    print(f"  Cash:         ${summary['cash']:>12,.2f}  ({summary['cash_pct']:.1%})")
    print(f"  Invested:     ${summary['invested']:>12,.2f}  ({summary['invested_pct']:.1%})")
    print(f"  Positions:    {summary['num_positions']}")
    print(f"  Daily P&L:    ${summary['daily_pnl']:>+12,.2f}  ({summary['daily_return_pct']:+.2f}%)")

    if positions:
        print(f"\n  Open Positions:")
        print(f"  {'Symbol':<8} {'Qty':>8} {'Avg Cost':>10} {'Curr Price':>10} {'Mkt Value':>12} {'PnL':>10}")
        print(f"  {'─'*66}")
        for sym, pos in positions.items():
            pnl = pos.get('unrealized_pnl', 0)
            pnl_pct = pos.get('unrealized_pnl_pct', 0)
            print(
                f"  {sym:<8} {pos.get('quantity', 0):>8.0f} "
                f"${pos.get('avg_cost', 0):>9.2f} "
                f"${pos.get('current_price', pos.get('avg_cost', 0)):>9.2f} "
                f"${pos.get('market_value', 0):>11,.0f} "
                f"{'+' if pnl >= 0 else ''}{pnl:>+8.0f} ({pnl_pct:+.1f}%)"
            )


def cmd_backtest(
    symbols: str = "SPY,QQQ,AAPL,MSFT,GOOGL",
    start: str = "2020-01-01",
    end: str = "2024-12-31",
    strategy: str = "momentum",
    capital: float = 1_000_000.0,
):
    """Run a historical backtest."""
    _print_header()
    from fund_platform.backtest.engine import BacktestConfig, BacktestEngine
    from fund_platform.backtest.strategies import (
        momentum_strategy, mean_reversion_strategy,
        trend_following_strategy, equal_weight_strategy,
    )

    strategy_map = {
        "momentum": momentum_strategy,
        "mean_reversion": mean_reversion_strategy,
        "trend": trend_following_strategy,
        "equal_weight": equal_weight_strategy,
    }

    sym_list = [s.strip().upper() for s in symbols.split(",")]
    signal_func = strategy_map.get(strategy, momentum_strategy)

    config = BacktestConfig(
        start_date=start,
        end_date=end,
        initial_capital=capital,
    )

    print(f"\n⏳ Running {strategy} backtest: {start} → {end}")
    print(f"   Symbols: {sym_list}")

    engine = BacktestEngine(config)
    results = engine.run(sym_list, signal_func)
    print(f"\n{results}")


def cmd_audit(limit: int = 30):
    """Print recent audit trail."""
    _print_header()
    from fund_platform.compliance.audit_logger import AuditLogger
    audit = AuditLogger()
    entries = audit.get_recent(limit=limit)

    print(f"\n📋 Recent Audit Events (last {len(entries)})")
    print(f"{'─'*80}")
    for e in entries:
        ts = e.get('timestamp', '')[:19].replace('T', ' ')
        sev = e.get('severity', 'info').upper()
        actor = e.get('actor', '')
        desc = e.get('description', '')
        print(f"  [{ts}] [{sev:<5}] {actor:<15} {desc}")


def cmd_reset(capital: Optional[float] = None):
    """Reset the paper trading portfolio."""
    _print_header()
    if settings.broker != "paper":
        print(f"⚠️  Cannot reset live broker ({settings.broker}). Only paper trading can be reset.")
        return

    cap = capital or settings.paper_initial_capital
    confirm = input(f"\n⚠️  Reset paper portfolio to ${cap:,.0f}? [y/N] ")
    if confirm.lower() == 'y':
        from fund_platform.execution.brokers.paper import PaperBroker
        broker = PaperBroker()
        broker.reset(cap)
        print(f"✅ Paper portfolio reset to ${cap:,.0f}")
    else:
        print("Cancelled.")


# ── Main ──────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "help"

    if cmd == "serve":
        cmd_serve()
    elif cmd == "cycle":
        watch = "--watch" in sys.argv
        symbols = None
        for arg in sys.argv:
            if arg.startswith("--symbols="):
                symbols = arg.split("=", 1)[1]
        cmd_cycle(watch=watch, symbols=symbols)
    elif cmd == "portfolio":
        cmd_portfolio()
    elif cmd == "backtest":
        # Parse args
        kw: dict = {}
        for arg in sys.argv[2:]:
            if "=" in arg:
                k, v = arg.lstrip("--").split("=", 1)
                kw[k] = v
        cmd_backtest(**kw)
    elif cmd == "audit":
        cmd_audit()
    elif cmd == "reset":
        cap = None
        for arg in sys.argv[2:]:
            if arg.startswith("--capital="):
                cap = float(arg.split("=", 1)[1])
        cmd_reset(cap)
    else:
        print(__doc__)
        sys.exit(0)
