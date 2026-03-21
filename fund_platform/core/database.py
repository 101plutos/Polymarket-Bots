"""SQLAlchemy models and database session management."""

from __future__ import annotations

import enum
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
)
from sqlalchemy.orm import DeclarativeBase, Session, relationship, sessionmaker

from fund_platform.core.config import settings

engine = create_engine(
    settings.database_url,
    connect_args={"check_same_thread": False} if "sqlite" in settings.database_url else {},
    echo=False,
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


# ──────────────────────────────────────────────
# Enumerations
# ──────────────────────────────────────────────

class AgentType(str, enum.Enum):
    MACRO = "macro"
    FACTOR = "factor"
    MICROSTRUCTURE = "microstructure"
    ALT_DATA = "alt_data"
    ORCHESTRATOR = "orchestrator"


class SignalDirection(str, enum.Enum):
    LONG = "long"
    SHORT = "short"
    NEUTRAL = "neutral"


class OrderSide(str, enum.Enum):
    BUY = "buy"
    SELL = "sell"


class OrderStatus(str, enum.Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    SUBMITTED = "submitted"
    FILLED = "filled"
    CANCELLED = "cancelled"
    FAILED = "failed"


class RiskStatus(str, enum.Enum):
    PASS = "pass"
    WARN = "warn"
    FAIL = "fail"


# ──────────────────────────────────────────────
# Models
# ──────────────────────────────────────────────

class MarketSnapshot(Base):
    """Raw market data snapshot per symbol."""
    __tablename__ = "market_snapshots"

    id = Column(Integer, primary_key=True)
    symbol = Column(String(20), nullable=False, index=True)
    timestamp = Column(DateTime, default=datetime.utcnow, nullable=False)
    open = Column(Float)
    high = Column(Float)
    low = Column(Float)
    close = Column(Float)
    volume = Column(Float)
    vwap = Column(Float)
    market_cap = Column(Float)
    pe_ratio = Column(Float)
    beta = Column(Float)
    sector = Column(String(100))
    industry = Column(String(100))
    extra_data = Column(JSON)


class NewsItem(Base):
    """Ingested news article with sentiment."""
    __tablename__ = "news_items"

    id = Column(Integer, primary_key=True)
    headline = Column(Text, nullable=False)
    source = Column(String(200))
    url = Column(Text)
    published_at = Column(DateTime)
    ingested_at = Column(DateTime, default=datetime.utcnow)
    symbols = Column(JSON)  # list of related symbols
    sentiment_score = Column(Float)  # -1 to 1
    sentiment_label = Column(String(20))
    summary = Column(Text)


class AgentThesis(Base):
    """A named thesis produced by an agent on a symbol or theme."""
    __tablename__ = "agent_theses"

    id = Column(Integer, primary_key=True)
    agent_type = Column(Enum(AgentType), nullable=False)
    symbol = Column(String(20), nullable=True)  # None = thematic thesis
    theme = Column(String(200), nullable=True)
    direction = Column(Enum(SignalDirection), nullable=False)
    conviction = Column(Float, nullable=False)  # 0–1
    rationale = Column(Text, nullable=False)
    key_risks = Column(JSON)
    catalysts = Column(JSON)
    time_horizon_days = Column(Integer)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    is_active = Column(Boolean, default=True)
    raw_agent_output = Column(Text)

    trade_plans = relationship("TradePlan", back_populates="thesis")


class TradePlan(Base):
    """Position-sized, auditable trade plan generated from agent theses."""
    __tablename__ = "trade_plans"

    id = Column(Integer, primary_key=True)
    thesis_id = Column(Integer, ForeignKey("agent_theses.id"), nullable=True)
    symbol = Column(String(20), nullable=False)
    side = Column(Enum(OrderSide), nullable=False)
    target_shares = Column(Float, nullable=False)
    target_notional = Column(Float, nullable=False)
    target_weight = Column(Float, nullable=False)   # fraction of portfolio
    limit_price = Column(Float)
    stop_loss_price = Column(Float)
    take_profit_price = Column(Float)
    rationale = Column(Text)
    risk_check_status = Column(Enum(RiskStatus), nullable=False)
    risk_check_notes = Column(JSON)
    created_at = Column(DateTime, default=datetime.utcnow)
    approved_at = Column(DateTime)
    approved_by = Column(String(100))  # "orchestrator" or human user

    thesis = relationship("AgentThesis", back_populates="trade_plans")
    orders = relationship("Order", back_populates="trade_plan")


class Order(Base):
    """Actual broker order record."""
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True)
    trade_plan_id = Column(Integer, ForeignKey("trade_plans.id"), nullable=False)
    broker = Column(String(50), nullable=False)
    broker_order_id = Column(String(200))
    symbol = Column(String(20), nullable=False)
    side = Column(Enum(OrderSide), nullable=False)
    quantity = Column(Float, nullable=False)
    order_type = Column(String(20), default="market")
    limit_price = Column(Float)
    status = Column(Enum(OrderStatus), default=OrderStatus.PENDING)
    submitted_at = Column(DateTime)
    filled_at = Column(DateTime)
    fill_price = Column(Float)
    fill_quantity = Column(Float)
    commission = Column(Float, default=0.0)
    error_message = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    trade_plan = relationship("TradePlan", back_populates="orders")


class PortfolioPosition(Base):
    """Current held positions (reconciled with broker)."""
    __tablename__ = "portfolio_positions"

    id = Column(Integer, primary_key=True)
    symbol = Column(String(20), nullable=False, unique=True)
    quantity = Column(Float, nullable=False, default=0.0)
    avg_cost = Column(Float, nullable=False, default=0.0)
    current_price = Column(Float)
    market_value = Column(Float)
    unrealized_pnl = Column(Float)
    unrealized_pnl_pct = Column(Float)
    weight = Column(Float)
    sector = Column(String(100))
    last_updated = Column(DateTime, default=datetime.utcnow)


class PortfolioSnapshot(Base):
    """Daily portfolio-level snapshot for performance tracking."""
    __tablename__ = "portfolio_snapshots"

    id = Column(Integer, primary_key=True)
    timestamp = Column(DateTime, default=datetime.utcnow, nullable=False)
    total_value = Column(Float, nullable=False)
    cash = Column(Float, nullable=False)
    gross_exposure = Column(Float)
    net_exposure = Column(Float)
    daily_pnl = Column(Float)
    daily_return_pct = Column(Float)
    cumulative_return_pct = Column(Float)
    sharpe_ratio = Column(Float)
    max_drawdown_pct = Column(Float)
    var_1d_pct = Column(Float)
    positions_json = Column(JSON)


class AuditLog(Base):
    """Immutable, append-only audit trail for every platform action."""
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True)
    timestamp = Column(DateTime, default=datetime.utcnow, nullable=False)
    event_type = Column(String(100), nullable=False)
    actor = Column(String(100), nullable=False)  # agent name / "human" / "system"
    description = Column(Text, nullable=False)
    entity_type = Column(String(100))
    entity_id = Column(Integer)
    payload = Column(JSON)
    severity = Column(String(20), default="info")  # debug/info/warn/error


class ICMemo(Base):
    """Investment Committee memo generated after each research cycle."""
    __tablename__ = "ic_memos"

    id = Column(Integer, primary_key=True)
    generated_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    cycle_id = Column(String(50), nullable=False)
    title = Column(String(500), nullable=False)
    executive_summary = Column(Text, nullable=False)
    macro_view = Column(Text)
    factor_signals = Column(Text)
    microstructure_notes = Column(Text)
    alt_data_insights = Column(Text)
    proposed_trades = Column(JSON)
    risk_assessment = Column(Text)
    full_memo = Column(Text, nullable=False)


# ──────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────

def init_db() -> None:
    Base.metadata.create_all(bind=engine)


def get_db():
    """FastAPI dependency: yields a DB session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
