"""FastAPI application – REST API and simple HTML dashboard."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from fund_platform.core.config import settings
from fund_platform.core.logging import logger


# ── Lifespan ──────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize database on startup."""
    try:
        from fund_platform.core.database import init_db
        init_db()
        logger.info("[api] Database initialized")
    except Exception as exc:
        logger.warning(f"[api] DB init failed: {exc}")
    yield


# ── App ───────────────────────────────────────────────────────────────────

app = FastAPI(
    title=f"{settings.fund_name} – Agentic Fund Platform",
    description="End-to-end agentic fund management: research → risk → execution",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Request/Response Models ───────────────────────────────────────────────

class RunCycleRequest(BaseModel):
    symbols: Optional[List[str]] = None


class BacktestRequest(BaseModel):
    symbols: List[str]
    start_date: str
    end_date: str
    strategy: str = "momentum"   # momentum | mean_reversion | trend | equal_weight
    initial_capital: float = 1_000_000.0
    commission_pct: float = 0.001


# ── Routes ────────────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def dashboard():
    """Simple HTML dashboard."""
    return HTMLResponse(content=_build_dashboard_html())


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "fund": settings.fund_name,
        "broker": settings.broker,
        "timestamp": datetime.utcnow().isoformat(),
    }


# ── Portfolio ─────────────────────────────────────────────────────────────

@app.get("/portfolio/summary")
async def get_portfolio_summary() -> Dict[str, Any]:
    """Return current portfolio state."""
    try:
        from fund_platform.execution.executor import TradeExecutor
        executor = TradeExecutor()
        return executor.get_portfolio_summary()
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/portfolio/positions")
async def get_positions() -> Dict[str, Any]:
    """Return all open positions."""
    try:
        from fund_platform.execution.executor import TradeExecutor
        executor = TradeExecutor()
        return {"positions": executor.get_positions()}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/portfolio/risk")
async def get_portfolio_risk() -> Dict[str, Any]:
    """Return current portfolio risk metrics."""
    try:
        from fund_platform.execution.executor import TradeExecutor
        from fund_platform.risk.portfolio_risk import portfolio_risk_analyzer
        from fund_platform.data.ingestion.market_data import market_ingester

        executor = TradeExecutor()
        positions = executor.get_positions()
        portfolio_value = executor.get_portfolio_summary().get("total_value", 1_000_000)

        symbols = list(positions.keys()) or settings.watchlist_symbols[:5]
        returns_matrix = market_ingester.get_returns_matrix(symbols)

        metrics = portfolio_risk_analyzer.compute_metrics(
            positions=positions,
            returns_matrix=returns_matrix if not returns_matrix.empty else None,
            portfolio_value=portfolio_value,
        )
        return metrics.__dict__
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


# ── Research Cycle ────────────────────────────────────────────────────────

@app.post("/cycle/run")
async def run_cycle(request: RunCycleRequest) -> Dict[str, Any]:
    """Trigger one research → risk → execution cycle (async-friendly)."""
    try:
        from fund_platform.agents.orchestrator import Orchestrator
        orchestrator = Orchestrator()
        result = orchestrator.run_cycle(symbols=request.symbols)
        return result
    except Exception as exc:
        logger.error(f"[api] Cycle error: {exc}")
        raise HTTPException(status_code=500, detail=str(exc))


# ── Market Data ───────────────────────────────────────────────────────────

@app.get("/market/snapshot/{symbol}")
async def get_market_snapshot(symbol: str) -> Dict[str, Any]:
    """Get current market snapshot for a symbol."""
    try:
        from fund_platform.data.ingestion.market_data import market_ingester
        snap = market_ingester.fetch_snapshot(symbol.upper())
        if not snap:
            raise HTTPException(status_code=404, detail=f"No data for {symbol}")
        return snap.to_dict()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/market/watchlist")
async def get_watchlist_snapshots() -> Dict[str, Any]:
    """Get snapshots for all watchlist symbols."""
    try:
        from fund_platform.data.ingestion.market_data import market_ingester
        symbols = settings.watchlist_symbols
        snaps = market_ingester.fetch_all_snapshots(symbols)
        return {"snapshots": {sym: snap.to_dict() for sym, snap in snaps.items()}}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/market/technicals/{symbol}")
async def get_technicals(symbol: str) -> Dict[str, Any]:
    """Get technical indicators for a symbol."""
    try:
        from fund_platform.data.ingestion.market_data import market_ingester
        hist = market_ingester.fetch_history(symbol.upper())
        if hist is None or hist.empty:
            raise HTTPException(status_code=404, detail=f"No history for {symbol}")
        return market_ingester.compute_technicals(hist)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


# ── Alt Data & Macro ──────────────────────────────────────────────────────

@app.get("/macro/indicators")
async def get_macro_indicators() -> Dict[str, Any]:
    """Fetch latest macro indicators from FRED."""
    try:
        from fund_platform.data.ingestion.alt_data import alt_data_ingester
        indicators = alt_data_ingester.fetch_macro_indicators()
        return {"indicators": {k: v.to_dict() for k, v in indicators.items()}}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/macro/fear-greed")
async def get_fear_greed() -> Dict[str, Any]:
    """Get market fear/greed index."""
    try:
        from fund_platform.data.ingestion.alt_data import alt_data_ingester
        macro = alt_data_ingester.fetch_macro_indicators()
        return alt_data_ingester.compute_market_fear_greed(macro)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/macro/sectors")
async def get_sector_performance() -> Dict[str, Any]:
    """Get sector ETF performance."""
    try:
        from fund_platform.data.ingestion.alt_data import alt_data_ingester
        return {"sectors": alt_data_ingester.fetch_sector_etf_performance()}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


# ── News ──────────────────────────────────────────────────────────────────

@app.get("/news/sentiment")
async def get_news_sentiment(
    symbols: str = Query(default="", description="Comma-separated symbols"),
    hours: int = Query(default=24),
) -> Dict[str, Any]:
    """Get news sentiment for symbols."""
    try:
        from fund_platform.data.ingestion.news_feed import news_ingester
        sym_list = [s.strip().upper() for s in symbols.split(",") if s.strip()] or settings.watchlist_symbols
        news_ingester.fetch_all_for_watchlist(sym_list)
        return {"sentiment": news_ingester.get_sentiment_summary(sym_list, hours=hours)}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


# ── Audit ─────────────────────────────────────────────────────────────────

@app.get("/audit/trail")
async def get_audit_trail(limit: int = Query(default=50, le=500)) -> Dict[str, Any]:
    """Return recent audit log entries."""
    try:
        from fund_platform.compliance.audit_logger import AuditLogger
        audit = AuditLogger()
        return {"entries": audit.get_recent(limit=limit)}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


# ── Backtest ──────────────────────────────────────────────────────────────

@app.post("/backtest/run")
async def run_backtest(request: BacktestRequest) -> Dict[str, Any]:
    """Run a backtest with a pre-built strategy."""
    try:
        from fund_platform.backtest.engine import BacktestConfig, BacktestEngine
        from fund_platform.backtest.strategies import (
            momentum_strategy,
            mean_reversion_strategy,
            trend_following_strategy,
            equal_weight_strategy,
        )

        strategy_map = {
            "momentum": momentum_strategy,
            "mean_reversion": mean_reversion_strategy,
            "trend": trend_following_strategy,
            "equal_weight": equal_weight_strategy,
        }

        signal_func = strategy_map.get(request.strategy, momentum_strategy)

        config = BacktestConfig(
            start_date=request.start_date,
            end_date=request.end_date,
            initial_capital=request.initial_capital,
            commission_pct=request.commission_pct,
        )
        engine = BacktestEngine(config)
        results = engine.run(request.symbols, signal_func)

        return {
            "strategy": request.strategy,
            "symbols": request.symbols,
            "metrics": results.metrics,
            "summary": str(results),
        }
    except Exception as exc:
        logger.error(f"[api] Backtest error: {exc}")
        raise HTTPException(status_code=500, detail=str(exc))


# ── IC Memos ──────────────────────────────────────────────────────────────

@app.get("/memos/list")
async def list_memos() -> Dict[str, Any]:
    """List available IC memos."""
    import glob
    import os
    memos = []
    for f in sorted(glob.glob("ic_memo_*.md"), reverse=True)[:20]:
        memos.append({
            "filename": f,
            "size_bytes": os.path.getsize(f),
            "modified": datetime.fromtimestamp(os.path.getmtime(f)).isoformat(),
        })
    return {"memos": memos}


@app.get("/memos/{cycle_id}")
async def get_memo(cycle_id: str) -> Dict[str, Any]:
    """Get a specific IC memo by cycle ID."""
    filename = f"ic_memo_{cycle_id}.md"
    try:
        with open(filename) as f:
            content = f.read()
        return {"cycle_id": cycle_id, "content": content}
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"Memo {cycle_id} not found")


# ── Dashboard HTML ────────────────────────────────────────────────────────

def _build_dashboard_html() -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{settings.fund_name} | Agentic Fund Platform</title>
  <style>
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{ font-family: 'SF Mono', 'Consolas', monospace; background: #0a0a0a; color: #e0e0e0; min-height: 100vh; }}
    .header {{ background: #111; border-bottom: 1px solid #333; padding: 20px 32px; display: flex; justify-content: space-between; align-items: center; }}
    .header h1 {{ color: #00ff88; font-size: 20px; letter-spacing: 2px; text-transform: uppercase; }}
    .header .status {{ color: #888; font-size: 12px; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 16px; padding: 24px 32px; }}
    .card {{ background: #111; border: 1px solid #222; border-radius: 8px; padding: 20px; }}
    .card h2 {{ color: #00ff88; font-size: 13px; text-transform: uppercase; letter-spacing: 1px; margin-bottom: 16px; border-bottom: 1px solid #222; padding-bottom: 8px; }}
    .metric {{ display: flex; justify-content: space-between; align-items: center; margin: 8px 0; font-size: 13px; }}
    .metric .label {{ color: #888; }}
    .metric .value {{ color: #fff; font-weight: bold; }}
    .metric .value.green {{ color: #00ff88; }}
    .metric .value.red {{ color: #ff4444; }}
    .metric .value.yellow {{ color: #ffaa00; }}
    .btn {{ background: #00ff88; color: #000; border: none; padding: 10px 20px; border-radius: 4px; cursor: pointer; font-family: inherit; font-size: 13px; font-weight: bold; margin: 4px; text-transform: uppercase; letter-spacing: 1px; }}
    .btn:hover {{ background: #00cc66; }}
    .btn.secondary {{ background: #222; color: #00ff88; border: 1px solid #00ff88; }}
    .btn.secondary:hover {{ background: #1a2a1a; }}
    .api-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }}
    .api-link {{ background: #1a1a1a; border: 1px solid #333; border-radius: 4px; padding: 10px; text-decoration: none; color: #888; font-size: 11px; display: block; }}
    .api-link:hover {{ border-color: #00ff88; color: #00ff88; }}
    .api-link .method {{ color: #00ff88; font-weight: bold; margin-right: 6px; }}
    .log-area {{ background: #000; border: 1px solid #222; border-radius: 4px; padding: 12px; font-size: 11px; height: 200px; overflow-y: auto; }}
    .log-line {{ color: #666; margin: 2px 0; }}
    .log-line.info {{ color: #888; }}
    .log-line.warn {{ color: #ffaa00; }}
    .log-line.error {{ color: #ff4444; }}
    #status-bar {{ background: #111; border-top: 1px solid #222; padding: 8px 32px; font-size: 11px; color: #444; position: fixed; bottom: 0; width: 100%; }}
  </style>
</head>
<body>
  <div class="header">
    <h1>⚡ {settings.fund_name}</h1>
    <div class="status">
      <span id="clock"></span> | Broker: <strong style="color:#00ff88">{settings.broker.upper()}</strong> |
      Watchlist: <strong>{len(settings.watchlist_symbols)} symbols</strong>
    </div>
  </div>

  <div class="grid">
    <!-- Portfolio Card -->
    <div class="card">
      <h2>📊 Portfolio</h2>
      <div id="portfolio-metrics">
        <div class="metric"><span class="label">Loading...</span></div>
      </div>
    </div>

    <!-- Actions Card -->
    <div class="card">
      <h2>🚀 Actions</h2>
      <button class="btn" onclick="runCycle()">▶ Run Research Cycle</button>
      <button class="btn secondary" onclick="refreshPortfolio()">↻ Refresh</button>
      <button class="btn secondary" onclick="viewAudit()">📋 Audit Trail</button>
      <div id="cycle-status" style="margin-top:12px; font-size:12px; color:#888;"></div>
    </div>

    <!-- Market Card -->
    <div class="card">
      <h2>📈 Watchlist Snapshot</h2>
      <div id="market-data">
        <div class="metric"><span class="label">Loading...</span></div>
      </div>
    </div>

    <!-- Macro Card -->
    <div class="card">
      <h2>🌐 Macro Dashboard</h2>
      <div id="macro-data">
        <div class="metric"><span class="label">Loading...</span></div>
      </div>
    </div>

    <!-- API Reference Card -->
    <div class="card">
      <h2>🔌 API Endpoints</h2>
      <div class="api-grid">
        <a class="api-link" href="/docs" target="_blank"><span class="method">GET</span>/docs (Swagger)</a>
        <a class="api-link" href="/portfolio/summary" target="_blank"><span class="method">GET</span>/portfolio/summary</a>
        <a class="api-link" href="/portfolio/positions" target="_blank"><span class="method">GET</span>/portfolio/positions</a>
        <a class="api-link" href="/portfolio/risk" target="_blank"><span class="method">GET</span>/portfolio/risk</a>
        <a class="api-link" href="/macro/indicators" target="_blank"><span class="method">GET</span>/macro/indicators</a>
        <a class="api-link" href="/macro/fear-greed" target="_blank"><span class="method">GET</span>/macro/fear-greed</a>
        <a class="api-link" href="/macro/sectors" target="_blank"><span class="method">GET</span>/macro/sectors</a>
        <a class="api-link" href="/audit/trail" target="_blank"><span class="method">GET</span>/audit/trail</a>
        <a class="api-link" href="/memos/list" target="_blank"><span class="method">GET</span>/memos/list</a>
        <a class="api-link" href="/health" target="_blank"><span class="method">GET</span>/health</a>
      </div>
    </div>

    <!-- Audit Log Card -->
    <div class="card">
      <h2>📋 Recent Audit Events</h2>
      <div class="log-area" id="audit-log">Loading...</div>
    </div>
  </div>

  <div id="status-bar">Agentic Fund Platform v1.0.0 | {settings.fund_name} | Ready</div>

  <script>
    // Clock
    function updateClock() {{
      document.getElementById('clock').textContent = new Date().toUTCString().replace(' GMT', ' UTC');
    }}
    setInterval(updateClock, 1000);
    updateClock();

    // Fetch & render portfolio
    async function refreshPortfolio() {{
      try {{
        const r = await fetch('/portfolio/summary');
        const d = await r.json();
        const pct = (v) => (v * 100).toFixed(1) + '%';
        const usd = (v) => '$' + Number(v).toLocaleString('en-US', {{maximumFractionDigits: 0}});
        const sign = (v) => v >= 0 ? 'green' : 'red';
        document.getElementById('portfolio-metrics').innerHTML = `
          <div class="metric"><span class="label">Total Value</span><span class="value">${{usd(d.total_value)}}</span></div>
          <div class="metric"><span class="label">Cash</span><span class="value">${{usd(d.cash)}} (${{pct(d.cash_pct)}})</span></div>
          <div class="metric"><span class="label">Invested</span><span class="value">${{usd(d.invested)}}</span></div>
          <div class="metric"><span class="label">Positions</span><span class="value">${{d.num_positions}}</span></div>
          <div class="metric"><span class="label">Daily P&L</span><span class="value ${{sign(d.daily_pnl)}}">${{usd(d.daily_pnl)}} (${{d.daily_return_pct?.toFixed(2)}}%)</span></div>
        `;
      }} catch(e) {{
        document.getElementById('portfolio-metrics').innerHTML = '<div class="metric"><span class="label" style="color:#ff4444">Error loading portfolio</span></div>';
      }}
    }}

    // Fetch macro
    async function refreshMacro() {{
      try {{
        const [fgr, secr] = await Promise.all([fetch('/macro/fear-greed'), fetch('/macro/sectors')]);
        const fg = await fgr.json();
        const sectors = await secr.json();
        const color = fg.score < 35 ? 'red' : fg.score > 65 ? 'green' : 'yellow';
        let html = `<div class="metric"><span class="label">Fear & Greed</span><span class="value ${{color}}">${{fg.score}}/100 – ${{fg.label}}</span></div>`;
        const secs = sectors.sectors || {{}};
        const sorted = Object.entries(secs).sort((a,b) => b[1].return_1m_pct - a[1].return_1m_pct).slice(0, 5);
        for (const [sec, data] of sorted) {{
          const c = data.return_1m_pct >= 0 ? 'green' : 'red';
          html += `<div class="metric"><span class="label">${{sec.split(' ')[0]}}</span><span class="value ${{c}}">${{data.return_1m_pct > 0 ? '+' : ''}}{{}}{data.return_1m_pct.toFixed(1)}}%</span></div>`;
        }}
        document.getElementById('macro-data').innerHTML = html;
      }} catch(e) {{
        document.getElementById('macro-data').innerHTML = '<div class="metric"><span class="label" style="color:#ff4444">Error loading macro</span></div>';
      }}
    }}

    // Fetch market data
    async function refreshMarket() {{
      try {{
        const r = await fetch('/market/watchlist');
        const d = await r.json();
        const snaps = d.snapshots || {{}};
        let html = '';
        for (const [sym, snap] of Object.entries(snaps).slice(0, 8)) {{
          html += `<div class="metric"><span class="label">${{sym}}</span><span class="value">${{snap.close?.toFixed(2) || 'N/A'}}</span></div>`;
        }}
        document.getElementById('market-data').innerHTML = html || '<div class="metric"><span class="label">No data</span></div>';
      }} catch(e) {{
        document.getElementById('market-data').innerHTML = '<div class="metric"><span class="label" style="color:#ff4444">Error</span></div>';
      }}
    }}

    // Fetch audit log
    async function refreshAudit() {{
      try {{
        const r = await fetch('/audit/trail?limit=20');
        const d = await r.json();
        const entries = d.entries || [];
        const html = entries.map(e => {{
          const sev = e.severity || 'info';
          const ts = e.timestamp?.substring(0, 19).replace('T', ' ') || '';
          return `<div class="log-line ${{sev}}">${{ts}} [${{e.event_type}}] ${{e.description}}</div>`;
        }}).join('');
        document.getElementById('audit-log').innerHTML = html || '<div class="log-line">No audit events yet.</div>';
      }} catch(e) {{
        document.getElementById('audit-log').innerHTML = '<div class="log-line error">Error loading audit log</div>';
      }}
    }}

    async function runCycle() {{
      const btn = document.querySelector('.btn');
      btn.textContent = '⏳ Running...';
      btn.disabled = true;
      document.getElementById('cycle-status').textContent = 'Research cycle in progress...';
      try {{
        const r = await fetch('/cycle/run', {{method: 'POST', headers: {{'Content-Type': 'application/json'}}, body: '{{}}'}});
        const d = await r.json();
        document.getElementById('cycle-status').innerHTML =
          `✅ Cycle complete: ${{d.signals?.length || 0}} signals, ${{d.orders?.length || 0}} orders (${{d.elapsed_seconds}}s)`;
        setTimeout(refreshAll, 2000);
      }} catch(e) {{
        document.getElementById('cycle-status').textContent = '❌ Cycle failed: ' + e.message;
      }} finally {{
        btn.textContent = '▶ Run Research Cycle';
        btn.disabled = false;
      }}
    }}

    function viewAudit() {{
      window.open('/audit/trail', '_blank');
    }}

    function refreshAll() {{
      refreshPortfolio();
      refreshMacro();
      refreshMarket();
      refreshAudit();
    }}

    // Initial load
    refreshAll();
    setInterval(refreshAudit, 30000);
    setInterval(refreshPortfolio, 60000);
  </script>
</body>
</html>"""
