from fastapi import FastAPI, HTTPException, Depends, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy.orm import Session
from typing import List, Optional
from datetime import datetime
import io
import os

from . import models, database, schemas
from .services.market_data import (
    fetch_stock_data,
    calculate_risk_metrics,
    calculate_technical_indicators,
    detect_anomalies,
    fetch_stock_info,
)
from .services.predictor import StockPredictor
from .services.compliance import ComplianceEngine
from .services.risk_manager import RiskManager

# ─── App Setup ────────────────────────────────────────────────────────────────

app = FastAPI(
    title="Digital Ledger — Regulatory Compliance & Trading Intelligence Agent",
    description=(
        "AI-powered agent for regulatory compliance automation (SEC, FINRA, Basel III), "
        "trading guidance, P/L prediction, and risk management."
    ),
    version="4.2.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# DB initialisation
models.Base.metadata.create_all(bind=database.engine)

# Static frontend
frontend_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "frontend"))
app.mount("/static", StaticFiles(directory=frontend_path), name="static")


# ─── Root ─────────────────────────────────────────────────────────────────────

@app.get("/", include_in_schema=False)
def read_root():
    return FileResponse(os.path.join(frontend_path, "index.html"))


@app.get("/api", tags=["Health"])
def api_root():
    return {
        "message": "Digital Ledger — Regulatory Compliance & Trading Intelligence API",
        "version": "4.2.0",
        "status":  "online",
        "timestamp": datetime.utcnow().isoformat(),
    }


# ═══════════════════════════════════════════════════════════════════════════════
#  TRADING INTELLIGENCE
# ═══════════════════════════════════════════════════════════════════════════════

@app.get("/api/predict/{symbol}", tags=["Trading"])
def get_prediction(symbol: str):
    """
    Legacy endpoint — returns simple score + recommendation.
    Kept for backwards compatibility with the frontend.
    """
    try:
        df         = fetch_stock_data(symbol.upper())
        prediction = StockPredictor.predict_profitability(df)
        risk       = calculate_risk_metrics(df)
        return {
            "symbol":        symbol.upper(),
            "prediction":    prediction,
            "risk_metrics":  risk,
            "current_price": float(df.iloc[-1]["Close"]),
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/advice/{symbol}", tags=["Trading"], response_model=schemas.TradeAdvice)
def get_full_advice(symbol: str):
    """
    Full AI agent advice output:
    Action, Timing, Reasoning, Risk Level, P/L Scenarios, Stop-Loss, Confidence.
    """
    try:
        df     = fetch_stock_data(symbol.upper())
        advice = StockPredictor.generate_advice(df, symbol.upper())
        return advice
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Analysis failed: {str(e)}")


@app.post("/api/pl-estimate", tags=["Trading"], response_model=schemas.PLEstimateResponse)
def estimate_pl(request: schemas.PLEstimateRequest, db: Session = Depends(database.get_db)):
    """
    Monte Carlo P/L scenario estimator.
    Input: symbol, quantity, entry_price, horizon_days.
    Returns best / worst / most-likely outcomes.
    """
    try:
        df   = fetch_stock_data(request.symbol.upper())
        risk = calculate_risk_metrics(df)
        vol  = risk["volatility"]

        scenarios = StockPredictor.calculate_pl_scenarios(
            entry_price=request.entry_price,
            quantity=request.quantity,
            horizon_days=request.horizon_days,
            volatility=vol,
        )

        # ATR-based stop loss
        df_ind  = calculate_technical_indicators(df)
        atr     = float(df_ind["ATR"].iloc[-1]) if "ATR" in df_ind.columns else request.entry_price * 0.02
        stop    = round(request.entry_price - 2.0 * atr, 2)

        # Log to audit trail
        ComplianceEngine.log_audit_entry(
            db=db,
            action="PL_ESTIMATE_GENERATED",
            source="API",
            entity_type="prediction",
            data_snapshot={"symbol": request.symbol, "quantity": request.quantity, "entry_price": request.entry_price},
        )

        return {
            "symbol":       request.symbol.upper(),
            "quantity":     request.quantity,
            "entry_price":  request.entry_price,
            "total_cost":   round(request.entry_price * request.quantity, 2),
            "horizon_days": request.horizon_days,
            "volatility":   round(vol * 100, 2),
            "scenarios":    scenarios,
            "stop_loss":    stop,
            "disclaimer":   "⚠️ This is not financial advice. Scenarios are probabilistic estimates based on historical volatility.",
        }
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/market/anomalies/{symbol}", tags=["Trading"])
def get_market_anomalies(symbol: str):
    """Detects volume spikes, price gaps, and Bollinger breakouts for a symbol."""
    try:
        df        = fetch_stock_data(symbol.upper(), period="3mo")
        anomalies = detect_anomalies(df, symbol.upper())
        info      = fetch_stock_info(symbol.upper())
        return {
            "symbol":        symbol.upper(),
            "info":          info,
            "anomalies":     anomalies,
            "total_found":   len(anomalies),
            "checked_at":    datetime.utcnow().isoformat(),
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/position-size", tags=["Trading"])
def suggest_position_size(
    capital:     float = Query(..., description="Total available capital in USD"),
    risk_pct:    float = Query(1.0, description="Max % of capital to risk per trade"),
    entry_price: float = Query(..., description="Intended entry price"),
    stop_loss:   float = Query(..., description="Stop-loss price"),
):
    """Risk-based position sizing recommendation."""
    result = StockPredictor.suggest_position_size(capital, risk_pct, entry_price, stop_loss)
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return result


# ═══════════════════════════════════════════════════════════════════════════════
#  TRADES
# ═══════════════════════════════════════════════════════════════════════════════

@app.post("/api/trades/", response_model=schemas.Trade, tags=["Trades"])
def create_trade(trade: schemas.TradeCreate, db: Session = Depends(database.get_db)):
    """Log a new trade and run immediate compliance surveillance."""
    db_trade = models.Trade(**trade.dict())
    db.add(db_trade)
    db.commit()
    db.refresh(db_trade)

    # Run surveillance on all trades
    all_trades = db.query(models.Trade).all()
    ComplianceEngine.flag_suspicious_trades(db, all_trades)

    # Audit
    ComplianceEngine.log_audit_entry(
        db=db,
        action="TRADE_LOGGED",
        source="API",
        entity_type="trades",
        entity_id=db_trade.id,
        data_snapshot={"symbol": trade.symbol, "qty": trade.quantity, "price": trade.price, "side": trade.side},
    )

    return db_trade


@app.get("/api/trades/history", response_model=List[schemas.Trade], tags=["Trades"])
def get_trade_history(
    symbol: Optional[str] = None,
    limit:  int = Query(50, ge=1, le=200),
    db: Session = Depends(database.get_db),
):
    """Retrieve trade history with optional symbol filter."""
    q = db.query(models.Trade).order_by(models.Trade.timestamp.desc())
    if symbol:
        q = q.filter(models.Trade.symbol == symbol.upper())
    return q.limit(limit).all()


# ═══════════════════════════════════════════════════════════════════════════════
#  COMPLIANCE
# ═══════════════════════════════════════════════════════════════════════════════

@app.get("/api/compliance/summary", tags=["Compliance"])
def get_compliance_summary(db: Session = Depends(database.get_db)):
    """Full compliance dashboard summary (SEC, FINRA, Basel III)."""
    trades            = db.query(models.Trade).all()
    sec_report        = ComplianceEngine.generate_sec_report(trades)
    finra_surveillance = ComplianceEngine.generate_finra_surveillance(trades)
    alerts_count      = db.query(models.ComplianceAlert).filter_by(is_resolved=False).count()

    basel_metrics = ComplianceEngine.calculate_basel_iii_metrics(
        liquid_assets        = 15_000_000,
        risk_weighted_assets = 80_000_000,
        tier1_capital        = 12_000_000,
        tier2_capital        =  1_000_000,
    )

    # Log summary generation
    ComplianceEngine.log_audit_entry(
        db=db, action="COMPLIANCE_SUMMARY_GENERATED",
        source="API", entity_type="reports",
        data_snapshot={"total_trades": len(trades), "active_alerts": alerts_count},
    )

    return {
        "sec":          sec_report,
        "finra":        finra_surveillance,
        "basel_iii":    basel_metrics,
        "total_trades": len(trades),
        "active_alerts": alerts_count,
        "timestamp":    datetime.utcnow().isoformat(),
    }


@app.get("/api/compliance/report/{report_type}", tags=["Compliance"])
def get_compliance_report(
    report_type: str,
    db: Session = Depends(database.get_db),
):
    """
    Generate a specific compliance report.
    report_type: SEC | FINRA | BASEL
    """
    trades = db.query(models.Trade).all()
    rtype  = report_type.upper()

    if rtype in ("SEC", "SEC_FORM_4", "SEC_RULE_606"):
        report = ComplianceEngine.generate_sec_report(trades)
    elif rtype in ("FINRA", "FINRA_MONTHLY"):
        report = ComplianceEngine.generate_finra_surveillance(trades)
    elif rtype in ("BASEL", "BASEL_III", "BASEL_III_QUARTERLY"):
        report = ComplianceEngine.calculate_basel_iii_metrics(
            liquid_assets=15_000_000, risk_weighted_assets=80_000_000,
            tier1_capital=12_000_000, tier2_capital=1_000_000,
        )
    else:
        raise HTTPException(status_code=400, detail=f"Unknown report type: {report_type}. Use SEC, FINRA, or BASEL.")

    # Persist report snapshot
    db_report = models.ComplianceReport(
        report_type=rtype,
        data=report,
        status="GENERATED",
        audit_trail=[{"action": "REPORT_GENERATED", "at": datetime.utcnow().isoformat()}],
    )
    db.add(db_report)
    db.commit()

    ComplianceEngine.log_audit_entry(
        db=db, action="REPORT_GENERATED",
        source="API", entity_type="reports",
        entity_id=db_report.id,
        data_snapshot={"report_type": rtype},
    )

    return {"report_type": rtype, "generated_at": datetime.utcnow().isoformat(), "data": report}


@app.get("/api/compliance/report/{report_type}/pdf", tags=["Compliance"])
def download_compliance_pdf(
    report_type: str,
    db: Session = Depends(database.get_db),
):
    """Download a compliance report as a formatted PDF."""
    trades = db.query(models.Trade).all()
    rtype  = report_type.upper()

    if rtype in ("SEC", "SEC_FORM_4"):
        report = ComplianceEngine.generate_sec_report(trades)
    elif rtype in ("FINRA",):
        report = ComplianceEngine.generate_finra_surveillance(trades)
    elif rtype in ("BASEL", "BASEL_III"):
        report = ComplianceEngine.calculate_basel_iii_metrics(
            liquid_assets=15_000_000, risk_weighted_assets=80_000_000,
            tier1_capital=12_000_000, tier2_capital=1_000_000,
        )
    else:
        raise HTTPException(status_code=400, detail=f"Unknown report type: {report_type}")

    pdf_bytes = ComplianceEngine.generate_pdf_report(report, rtype)
    filename  = f"digital_ledger_{rtype.lower()}_{datetime.utcnow().strftime('%Y%m%d')}.pdf"

    ComplianceEngine.log_audit_entry(
        db=db, action="PDF_REPORT_DOWNLOADED",
        source="API", entity_type="reports",
        data_snapshot={"report_type": rtype, "filename": filename},
    )

    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/api/compliance/schedule", tags=["Compliance"])
def get_report_schedule():
    """Returns the regulatory report submission deadline calendar."""
    return {
        "schedule":   ComplianceEngine.get_report_schedule(),
        "checked_at": datetime.utcnow().isoformat(),
    }


@app.get("/api/compliance/alerts", tags=["Compliance"])
def get_compliance_alerts(
    severity:    Optional[str] = None,
    is_resolved: Optional[bool] = False,
    limit:       int = Query(50, ge=1, le=200),
    db: Session = Depends(database.get_db),
):
    """
    List compliance alerts. Optionally filter by severity (HIGH/MEDIUM/LOW)
    and resolution status.
    """
    # Refresh alerts from latest trade data
    trades = db.query(models.Trade).all()
    ComplianceEngine.flag_suspicious_trades(db, trades)

    q = db.query(models.ComplianceAlert)
    if severity:
        q = q.filter(models.ComplianceAlert.severity == severity.upper())
    if is_resolved is not None:
        q = q.filter(models.ComplianceAlert.is_resolved == is_resolved)
    alerts = q.order_by(models.ComplianceAlert.created_at.desc()).limit(limit).all()
    return {"alerts": [schemas.ComplianceAlertOut.from_orm(a).dict() for a in alerts], "total": len(alerts)}


@app.patch("/api/compliance/alerts/{alert_id}/resolve", tags=["Compliance"])
def resolve_alert(
    alert_id: int,
    body:     schemas.AlertResolveRequest,
    db:       Session = Depends(database.get_db),
):
    """Mark a compliance alert as resolved."""
    alert = db.query(models.ComplianceAlert).filter_by(id=alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found.")
    alert.is_resolved  = True
    alert.resolved_at  = datetime.utcnow()
    alert.resolved_by  = body.resolved_by
    db.commit()

    ComplianceEngine.log_audit_entry(
        db=db, action="ALERT_RESOLVED",
        source=body.resolved_by, entity_type="compliance_alerts",
        entity_id=alert_id, notes=body.notes,
    )
    return {"message": f"Alert {alert_id} resolved.", "resolved_by": body.resolved_by}


# ═══════════════════════════════════════════════════════════════════════════════
#  AUDIT TRAIL
# ═══════════════════════════════════════════════════════════════════════════════

@app.get("/api/audit/trail", tags=["Audit"])
def get_audit_trail(
    action:  Optional[str] = None,
    source:  Optional[str] = None,
    limit:   int = Query(100, ge=1, le=500),
    db: Session = Depends(database.get_db),
):
    """
    Full immutable audit trail with optional filters.
    Supports search by action keyword or source system.
    """
    q = db.query(models.AuditLog).order_by(models.AuditLog.created_at.desc())
    if action:
        q = q.filter(models.AuditLog.action.contains(action.upper()))
    if source:
        q = q.filter(models.AuditLog.source.contains(source))
    entries = q.limit(limit).all()
    return {
        "entries": [schemas.AuditEntry.from_orm(e).dict() for e in entries],
        "total":   len(entries),
    }


# ═══════════════════════════════════════════════════════════════════════════════
#  PORTFOLIO RISK
# ═══════════════════════════════════════════════════════════════════════════════

@app.get("/api/risk/portfolio", tags=["Risk"])
def get_portfolio_risk(db: Session = Depends(database.get_db)):
    """
    Portfolio-level risk report:
    exposure, diversification, concentration, VaR, Basel III, warnings.
    """
    trades = db.query(models.Trade).all()
    result = RiskManager.assess_portfolio_risk(trades)

    ComplianceEngine.log_audit_entry(
        db=db, action="PORTFOLIO_RISK_ASSESSED",
        source="API", entity_type="risk",
        data_snapshot={"total_exposure": result.get("total_exposure"), "warnings": len(result.get("warnings", []))},
    )

    return result


@app.get("/api/risk/stop-loss/{trade_id}", tags=["Risk"])
def check_stop_loss(
    trade_id:      int,
    current_price: float = Query(..., description="Current market price"),
    stop_loss_pct: float = Query(0.05, description="Stop-loss threshold as decimal (e.g. 0.05 = 5%)"),
    db: Session = Depends(database.get_db),
):
    """Checks whether a trade's stop-loss level has been breached."""
    trade = db.query(models.Trade).filter_by(id=trade_id).first()
    if not trade:
        raise HTTPException(status_code=404, detail="Trade not found.")
    return RiskManager.check_stop_loss_breach(trade, current_price, stop_loss_pct)
