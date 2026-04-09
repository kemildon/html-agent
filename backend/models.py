from sqlalchemy import Column, Integer, String, Float, DateTime, JSON, Boolean, Text
from sqlalchemy.orm import relationship
from datetime import datetime
from .database import Base


class Trade(Base):
    __tablename__ = "trades"

    id            = Column(Integer, primary_key=True, index=True)
    symbol        = Column(String, index=True)
    quantity      = Column(Integer)
    price         = Column(Float)
    side          = Column(String)          # BUY | SELL
    timestamp     = Column(DateTime, default=datetime.utcnow)
    user_id       = Column(String, index=True)
    status        = Column(String, default="OPEN")   # OPEN | CLOSED | CANCELLED
    flagged       = Column(Boolean, default=False)   # Compliance flag
    flag_reason   = Column(String, nullable=True)


class ComplianceReport(Base):
    __tablename__ = "compliance_reports"

    id            = Column(Integer, primary_key=True, index=True)
    report_type   = Column(String)          # SEC | FINRA | BaselIII
    data          = Column(JSON)
    generated_at  = Column(DateTime, default=datetime.utcnow)
    status        = Column(String, default="PENDING")  # PENDING | SUBMITTED | REJECTED
    submitted_at  = Column(DateTime, nullable=True)
    audit_trail   = Column(JSON)            # List of audit action dicts


class StockPrediction(Base):
    __tablename__ = "stock_predictions"

    id               = Column(Integer, primary_key=True, index=True)
    symbol           = Column(String, index=True)
    predicted_price  = Column(Float)
    current_price    = Column(Float)
    confidence       = Column(Float)
    recommendation   = Column(String)       # BUY | HOLD | SELL
    action_timing    = Column(String)       # NOW | WAIT | TARGET_PRICE
    risk_level       = Column(String)       # Low | Medium | High
    reasoning        = Column(Text)
    stop_loss        = Column(Float, nullable=True)
    indicators       = Column(JSON)
    pl_scenarios     = Column(JSON)         # best / worst / likely
    generated_at     = Column(DateTime, default=datetime.utcnow)


class RiskMetric(Base):
    __tablename__ = "risk_metrics"

    id             = Column(Integer, primary_key=True, index=True)
    symbol         = Column(String, index=True)
    var_95         = Column(Float)          # Value at Risk 95%
    volatility     = Column(Float)          # Annualised volatility
    sharpe_ratio   = Column(Float)
    beta           = Column(Float, nullable=True)
    atr            = Column(Float, nullable=True)  # Average True Range
    calculated_at  = Column(DateTime, default=datetime.utcnow)


class AuditLog(Base):
    """Immutable record of every agent action for regulatory traceability."""
    __tablename__ = "audit_logs"

    id           = Column(Integer, primary_key=True, index=True)
    action       = Column(String, index=True)   # e.g. TRADE_LOGGED, REPORT_GENERATED
    source       = Column(String)               # e.g. Automator_v4, Analyst_08, API
    entity_type  = Column(String, nullable=True)  # trades | reports | predictions
    entity_id    = Column(Integer, nullable=True)
    data_snapshot = Column(JSON, nullable=True)
    status       = Column(String, default="SUCCESS")  # SUCCESS | FAILED | WARNING
    notes        = Column(Text, nullable=True)
    created_at   = Column(DateTime, default=datetime.utcnow)


class ComplianceAlert(Base):
    """Flagged anomalies requiring investigative review."""
    __tablename__ = "compliance_alerts"

    id           = Column(Integer, primary_key=True, index=True)
    severity     = Column(String)              # HIGH | MEDIUM | LOW
    alert_type   = Column(String, index=True)  # HIGH_VOLUME | LAYERING | WASH_SALE | PRICE_GAP | LATENCY
    symbol       = Column(String, index=True, nullable=True)
    trade_id     = Column(Integer, nullable=True)
    description  = Column(Text)
    is_resolved  = Column(Boolean, default=False)
    resolved_at  = Column(DateTime, nullable=True)
    resolved_by  = Column(String, nullable=True)
    created_at   = Column(DateTime, default=datetime.utcnow)


class ReportSchedule(Base):
    """Tracks regulatory report submission deadlines."""
    __tablename__ = "report_schedules"

    id            = Column(Integer, primary_key=True, index=True)
    report_type   = Column(String, index=True)   # SEC_606 | FINRA_MONTHLY | BASEL_QUARTERLY
    frequency     = Column(String)               # DAILY | MONTHLY | QUARTERLY
    next_deadline = Column(DateTime)
    last_submitted = Column(DateTime, nullable=True)
    status        = Column(String, default="PENDING")  # PENDING | SUBMITTED | OVERDUE
    auto_submit   = Column(Boolean, default=False)
    created_at    = Column(DateTime, default=datetime.utcnow)
