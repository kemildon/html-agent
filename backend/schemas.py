from pydantic import BaseModel, Field
from datetime import datetime
from typing import Optional, List, Dict, Any


# ─── Trade ───────────────────────────────────────────────────────────────────

class TradeBase(BaseModel):
    symbol:   str
    quantity: int
    price:    float
    side:     str   # BUY | SELL
    user_id:  str

class TradeCreate(TradeBase):
    pass

class Trade(TradeBase):
    id:          int
    timestamp:   datetime
    status:      str
    flagged:     bool
    flag_reason: Optional[str] = None

    class Config:
        from_attributes = True


# ─── Profit / Loss Scenarios ──────────────────────────────────────────────────

class PLScenario(BaseModel):
    label:          str          # "Best Case" | "Worst Case" | "Most Likely"
    outcome_pct:    float        # e.g. +18.4
    outcome_dollar: float        # e.g. +3_276.00
    probability:    str          # e.g. "~15% chance"
    reasoning:      str

class PLEstimateRequest(BaseModel):
    symbol:        str
    quantity:      int
    entry_price:   float
    horizon_days:  int = Field(default=30, ge=1, le=365)

class PLEstimateResponse(BaseModel):
    symbol:        str
    quantity:      int
    entry_price:   float
    total_cost:    float
    horizon_days:  int
    volatility:    float
    scenarios:     List[PLScenario]
    stop_loss:     float
    disclaimer:    str


# ─── Trade Advice (Full Agent Output) ─────────────────────────────────────────

class ExpectedOutcome(BaseModel):
    short_term: str
    long_term:  str

class TradeAdvice(BaseModel):
    symbol:           str
    action:           str          # BUY | SELL | HOLD
    entry_timing:     str          # Now | Wait | Target Price: $xxx
    reasoning:        str
    risk_level:       str          # Low | Medium | High
    expected_outcome: ExpectedOutcome
    pl_scenarios:     List[PLScenario]
    suggested_stop_loss: float
    confidence_score: int          # 0–100
    indicators:       Dict[str, Any]
    disclaimer:       str = "⚠️ This is not financial advice. All outputs are based on technical indicators and probabilistic models."


# ─── Prediction (Legacy / DB-backed) ─────────────────────────────────────────

class PredictionBase(BaseModel):
    symbol:          str
    predicted_price: float
    confidence:      float
    recommendation:  str
    indicators:      Dict

class Prediction(PredictionBase):
    id:            int
    generated_at:  datetime
    current_price: float

    class Config:
        from_attributes = True


# ─── Compliance Reports ───────────────────────────────────────────────────────

class ComplianceReportBase(BaseModel):
    report_type: str
    data:        Dict

class ComplianceReport(ComplianceReportBase):
    id:           int
    generated_at: datetime
    status:       str

    class Config:
        from_attributes = True


# ─── Compliance Alerts ────────────────────────────────────────────────────────

class ComplianceAlertOut(BaseModel):
    id:          int
    severity:    str
    alert_type:  str
    symbol:      Optional[str] = None
    trade_id:    Optional[int] = None
    description: str
    is_resolved: bool
    created_at:  datetime

    class Config:
        from_attributes = True

class AlertResolveRequest(BaseModel):
    resolved_by: str
    notes:       Optional[str] = None


# ─── Audit Log ────────────────────────────────────────────────────────────────

class AuditEntry(BaseModel):
    id:            int
    action:        str
    source:        str
    entity_type:   Optional[str] = None
    entity_id:     Optional[int] = None
    data_snapshot: Optional[Dict] = None
    status:        str
    notes:         Optional[str] = None
    created_at:    datetime

    class Config:
        from_attributes = True


# ─── Report Schedule ──────────────────────────────────────────────────────────

class ReportScheduleOut(BaseModel):
    id:             int
    report_type:    str
    frequency:      str
    next_deadline:  datetime
    last_submitted: Optional[datetime] = None
    status:         str

    class Config:
        from_attributes = True


# ─── Risk ─────────────────────────────────────────────────────────────────────

class RiskWarning(BaseModel):
    level:       str   # HIGH | MEDIUM | LOW
    category:    str   # CONCENTRATION | LEVERAGE | VOLATILITY | DIVERSIFICATION
    message:     str
    affected:    Optional[str] = None  # symbol or sector

class PortfolioRiskOut(BaseModel):
    total_exposure:      float
    diversification_score: float         # 0–100
    concentration_risk:  str             # LOW | MEDIUM | HIGH
    top_holding_pct:     float
    var_portfolio:       float
    warnings:            List[RiskWarning]
    basel_iii:           Dict[str, Any]
    positions:           List[Dict[str, Any]]
