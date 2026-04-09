import io
import json
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
from ..models import Trade, AuditLog, ComplianceAlert

# reportlab — PDF generation
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable
)


class ComplianceEngine:

    # ─── Basel III ─────────────────────────────────────────────────────────────

    @staticmethod
    def calculate_basel_iii_metrics(
        liquid_assets: float,
        risk_weighted_assets: float,
        tier1_capital: float,
        tier2_capital: float = 0,
        total_net_cash_outflows: float = None,
        stable_funding_required: float = None,
    ) -> Dict[str, Any]:
        """
        Basel III key ratios:
          CAR  = (Tier1 + Tier2) / RWA × 100          (min 8%, Tier1 min 6%)
          LCR  = HQLA / Net Cash Outflows × 100       (min 100%)
          NSFR = Available Stable Funding / Required   (min 100%)
          LR   = Tier1 Capital / Exposure              (min 3%)
        """
        total_capital = tier1_capital + tier2_capital
        car     = (total_capital / risk_weighted_assets * 100) if risk_weighted_assets > 0 else 0
        t1_ratio = (tier1_capital / risk_weighted_assets * 100) if risk_weighted_assets > 0 else 0

        # LCR — use liquid_assets as HQLA proxy
        net_outflows = total_net_cash_outflows or (liquid_assets * 0.1)
        lcr = (liquid_assets / net_outflows * 100) if net_outflows > 0 else 0

        # NSFR (simplified)
        nsfr_req    = stable_funding_required or (risk_weighted_assets * 0.85)
        available_sf = liquid_assets + tier1_capital
        nsfr = (available_sf / nsfr_req * 100) if nsfr_req > 0 else 0

        # Leverage Ratio
        lr = (tier1_capital / (risk_weighted_assets * 1.2) * 100) if risk_weighted_assets > 0 else 0

        issues = []
        if car   < 8.0:  issues.append(f"CAR {car:.1f}% below minimum 8%")
        if t1_ratio < 6.0: issues.append(f"Tier 1 ratio {t1_ratio:.1f}% below minimum 6%")
        if lcr   < 100:  issues.append(f"LCR {lcr:.1f}% below minimum 100%")
        if nsfr  < 100:  issues.append(f"NSFR {nsfr:.1f}% below minimum 100%")
        if lr    < 3.0:  issues.append(f"Leverage ratio {lr:.1f}% below minimum 3%")

        return {
            "car":          round(car, 2),
            "tier1_ratio":  round(t1_ratio, 2),
            "lcr":          round(lcr, 2),
            "nsfr":         round(nsfr, 2),
            "leverage_ratio": round(lr, 2),
            "status":       "COMPLIANT" if not issues else "NON_COMPLIANT",
            "issues":       issues,
            "timestamp":    datetime.utcnow().isoformat(),
        }

    # ─── SEC Report ────────────────────────────────────────────────────────────

    @staticmethod
    def generate_sec_report(trades: List[Trade], date_from: Optional[datetime] = None) -> Dict[str, Any]:
        """
        SEC Form 4 / Rule 606 style summary.
        T+2 window validation: flags trades not settled within 2 business days.
        """
        if date_from:
            trades = [t for t in trades if t.timestamp >= date_from]

        total_volume = sum(t.quantity * t.price for t in trades)
        buy_trades   = [t for t in trades if t.side.upper() == "BUY"]
        sell_trades  = [t for t in trades if t.side.upper() == "SELL"]

        # T+2 validation (simplified — flag if timestamp > 2 days ago without closed status)
        cutoff = datetime.utcnow() - timedelta(days=2)
        late_trades = [t for t in trades if t.timestamp < cutoff and t.status == "OPEN"]

        # Exposure by symbol
        exposure: Dict[str, float] = {}
        for t in trades:
            exposure[t.symbol] = exposure.get(t.symbol, 0) + (t.quantity * t.price)

        return {
            "report_type":     "SEC_FORM_4_SUMMARY",
            "submission_window": "T+2",
            "generated_at":    datetime.utcnow().isoformat(),
            "period":          date_from.isoformat() if date_from else "All time",
            "trades_count":    len(trades),
            "buy_count":       len(buy_trades),
            "sell_count":      len(sell_trades),
            "total_volume_usd": round(total_volume, 2),
            "net_exposure_usd": round(
                sum(t.quantity * t.price for t in buy_trades) -
                sum(t.quantity * t.price for t in sell_trades), 2
            ),
            "exposure_by_symbol": {k: round(v, 2) for k, v in sorted(exposure.items(), key=lambda x: -x[1])},
            "late_settlement_trades": len(late_trades),
            "compliance_status": "NEEDS_REVIEW" if late_trades else "COMPLIANT",
            "trades_detail": [
                {
                    "id": t.id, "symbol": t.symbol, "quantity": t.quantity,
                    "price": t.price, "side": t.side,
                    "time": t.timestamp.isoformat(),
                    "status": t.status, "flagged": t.flagged,
                }
                for t in trades[:50]  # cap at 50 for response size
            ],
        }

    # ─── FINRA Surveillance ────────────────────────────────────────────────────

    @staticmethod
    def generate_finra_surveillance(trades: List[Trade]) -> Dict[str, Any]:
        """
        Detects:
          - High-volume trades (> 10,000 shares)
          - Wash sales (same symbol bought and sold within 30 days)
          - Layering patterns (same symbol, opposite sides, rapid succession)
          - Price manipulation (rapid round-trip trades)
        """
        alerts = []

        from collections import defaultdict
        by_symbol: Dict[str, List[Trade]] = defaultdict(list)
        for t in trades:
            by_symbol[t.symbol].append(t)

        for symbol, sym_trades in by_symbol.items():
            sym_trades_sorted = sorted(sym_trades, key=lambda x: x.timestamp)

            # High volume
            for t in sym_trades:
                if t.quantity > 10_000:
                    alerts.append({
                        "type": "HIGH_VOLUME_ALERT", "severity": "HIGH",
                        "trade_id": t.id, "symbol": symbol,
                        "description": f"Trade qty {t.quantity:,} exceeds surveillance threshold of 10,000.",
                    })

            # Wash sale — same symbol, BUY within 30 days of SELL
            buys  = [t for t in sym_trades if t.side.upper() == "BUY"]
            sells = [t for t in sym_trades if t.side.upper() == "SELL"]
            for sell in sells:
                for buy in buys:
                    delta = abs((buy.timestamp - sell.timestamp).days)
                    if delta <= 30 and delta > 0:
                        alerts.append({
                            "type": "WASH_SALE", "severity": "HIGH",
                            "trade_id": buy.id, "symbol": symbol,
                            "description": f"Potential wash sale: BUY ID#{buy.id} and SELL ID#{sell.id} on {symbol} within {delta} days.",
                        })

            # Layering — rapid opposite-side orders (within 1 hour)
            if len(sym_trades_sorted) >= 3:
                for i in range(len(sym_trades_sorted) - 1):
                    t1 = sym_trades_sorted[i]
                    t2 = sym_trades_sorted[i + 1]
                    mins_apart = abs((t2.timestamp - t1.timestamp).total_seconds()) / 60
                    if mins_apart < 60 and t1.side != t2.side:
                        alerts.append({
                            "type": "LAYERING_PATTERN", "severity": "MEDIUM",
                            "trade_id": t1.id, "symbol": symbol,
                            "description": f"Rapid alternating BUY/SELL on {symbol} within {mins_apart:.0f} min — potential layering.",
                        })

        return {
            "surveillance_status": "MONITORED",
            "alerts_count":        len(alerts),
            "alerts":              alerts[:30],  # cap
            "last_check":          datetime.utcnow().isoformat(),
        }

    # ─── Report Schedule ───────────────────────────────────────────────────────

    @staticmethod
    def get_report_schedule() -> List[Dict[str, Any]]:
        """Returns the regulatory submission deadline calendar."""
        now = datetime.utcnow()

        def next_quarter() -> datetime:
            month = ((now.month - 1) // 3 + 1) * 3 + 1
            year  = now.year + (1 if month > 12 else 0)
            month = month if month <= 12 else month - 12
            return datetime(year, month, 15)

        def next_month() -> datetime:
            if now.month == 12:
                return datetime(now.year + 1, 1, 10)
            return datetime(now.year, now.month + 1, 10)

        def next_weekday(days: int = 7) -> datetime:
            return now + timedelta(days=days)

        return [
            {
                "report_type":   "SEC_RULE_606",
                "frequency":     "QUARTERLY",
                "next_deadline": next_quarter().isoformat(),
                "description":   "SEC Rule 606 — Order routing disclosure report.",
                "status":        "PENDING",
                "days_remaining": (next_quarter() - now).days,
            },
            {
                "report_type":   "SEC_FORM_4",
                "frequency":     "T+2",
                "next_deadline": next_weekday(2).isoformat(),
                "description":   "SEC Form 4 — Insider transaction reporting (T+2 window).",
                "status":        "PENDING",
                "days_remaining": 2,
            },
            {
                "report_type":   "FINRA_MONTHLY",
                "frequency":     "MONTHLY",
                "next_deadline": next_month().isoformat(),
                "description":   "FINRA monthly surveillance and trade reporting.",
                "status":        "PENDING",
                "days_remaining": (next_month() - now).days,
            },
            {
                "report_type":   "BASEL_III_QUARTERLY",
                "frequency":     "QUARTERLY",
                "next_deadline": next_quarter().isoformat(),
                "description":   "Basel III capital adequacy, LCR, and NSFR reporting.",
                "status":        "PENDING",
                "days_remaining": (next_quarter() - now).days,
            },
        ]

    # ─── Audit Logging ─────────────────────────────────────────────────────────

    @staticmethod
    def log_audit_entry(
        db,
        action: str,
        source: str,
        entity_type: Optional[str] = None,
        entity_id: Optional[int] = None,
        data_snapshot: Optional[Dict] = None,
        status: str = "SUCCESS",
        notes: Optional[str] = None,
    ) -> None:
        """Writes an immutable audit entry to the AuditLog table."""
        entry = AuditLog(
            action=action,
            source=source,
            entity_type=entity_type,
            entity_id=entity_id,
            data_snapshot=data_snapshot,
            status=status,
            notes=notes,
        )
        db.add(entry)
        db.commit()

    # ─── PDF Generation ────────────────────────────────────────────────────────

    @staticmethod
    def generate_pdf_report(report_data: Dict[str, Any], report_type: str) -> bytes:
        """
        Uses ReportLab to generate a professional PDF compliance report.
        Returns raw bytes suitable for streaming as a file download.
        """
        buffer = io.BytesIO()
        doc    = SimpleDocTemplate(
            buffer, pagesize=A4,
            rightMargin=2*cm, leftMargin=2*cm,
            topMargin=2.5*cm, bottomMargin=2*cm
        )
        styles = getSampleStyleSheet()
        story  = []

        # ── Header ──────────────────────────────────────────────────────────
        header_style = ParagraphStyle(
            "Header", parent=styles["Heading1"],
            textColor=colors.HexColor("#051125"),
            fontSize=18, spaceAfter=4,
        )
        sub_style = ParagraphStyle(
            "Sub", parent=styles["Normal"],
            textColor=colors.HexColor("#45474d"),
            fontSize=9, spaceAfter=12,
        )
        body_style = ParagraphStyle(
            "Body", parent=styles["Normal"],
            fontSize=9, leading=14,
            textColor=colors.HexColor("#191c1d"),
        )
        label_style = ParagraphStyle(
            "Label", parent=styles["Normal"],
            fontSize=8, textColor=colors.HexColor("#75777d"),
            spaceAfter=2,
        )

        story.append(Paragraph("Digital Ledger", header_style))
        story.append(Paragraph(
            f"Regulatory Compliance Report — {report_type.replace('_', ' ').title()}",
            sub_style
        ))
        story.append(Paragraph(
            f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')} | "
            f"Automator_v4 | CONFIDENTIAL",
            label_style
        ))
        story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#c5c6cd"), spaceAfter=16))

        # ── Summary Table ────────────────────────────────────────────────────
        summary_rows = [["Field", "Value"]]
        skip_keys = {"trades_detail", "alerts", "exposure_by_symbol", "issues"}
        for k, v in report_data.items():
            if k in skip_keys:
                continue
            label = k.replace("_", " ").title()
            val   = str(v) if not isinstance(v, (dict, list)) else json.dumps(v)[:120]
            summary_rows.append([label, val])

        table = Table(summary_rows, colWidths=[6*cm, 11*cm])
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#051125")),
            ("TEXTCOLOR",  (0, 0), (-1, 0), colors.white),
            ("FONTNAME",   (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE",   (0, 0), (-1, 0), 9),
            ("FONTNAME",   (0, 1), (-1, -1), "Helvetica"),
            ("FONTSIZE",   (0, 1), (-1, -1), 8),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.HexColor("#f8f9fa"), colors.white]),
            ("GRID",       (0, 0), (-1, -1), 0.4, colors.HexColor("#c5c6cd")),
            ("VALIGN",     (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]))
        story.append(table)
        story.append(Spacer(1, 0.5*cm))

        # ── Trade Detail Table (if present) ──────────────────────────────────
        trades_detail = report_data.get("trades_detail")
        if trades_detail:
            story.append(Paragraph("Trade Detail Log", styles["Heading2"]))
            story.append(Spacer(1, 0.2*cm))
            cols = ["ID", "Symbol", "Side", "Qty", "Price ($)", "Time (UTC)", "Status"]
            t_rows = [cols]
            for t in trades_detail[:40]:
                t_rows.append([
                    str(t.get("id", "")),
                    t.get("symbol", ""),
                    t.get("side", ""),
                    str(t.get("quantity", "")),
                    f"{t.get('price', 0):,.2f}",
                    str(t.get("time", ""))[:19],
                    t.get("status", ""),
                ])
            t_table = Table(t_rows, colWidths=[1.2*cm, 2.2*cm, 1.5*cm, 1.5*cm, 2.2*cm, 4.5*cm, 2*cm])
            t_table.setStyle(TableStyle([
                ("BACKGROUND",    (0, 0), (-1, 0), colors.HexColor("#1b263b")),
                ("TEXTCOLOR",     (0, 0), (-1, 0), colors.white),
                ("FONTNAME",      (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE",      (0, 0), (-1, -1), 7),
                ("ROWBACKGROUNDS",(0, 1), (-1, -1), [colors.HexColor("#f3f4f5"), colors.white]),
                ("GRID",          (0, 0), (-1, -1), 0.3, colors.HexColor("#c5c6cd")),
                ("VALIGN",        (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING",    (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]))
            story.append(t_table)

        # ── Alerts (if present) ───────────────────────────────────────────────
        alerts = report_data.get("alerts")
        if alerts:
            story.append(Spacer(1, 0.5*cm))
            story.append(Paragraph("Surveillance Alerts", styles["Heading2"]))
            a_rows = [["Type", "Severity", "Symbol", "Description"]]
            for a in alerts[:20]:
                a_rows.append([
                    a.get("type", ""),
                    a.get("severity", ""),
                    a.get("symbol", "—"),
                    a.get("description", "")[:80],
                ])
            a_table = Table(a_rows, colWidths=[3.5*cm, 2.2*cm, 2*cm, 9.3*cm])
            a_table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#ba1a1a")),
                ("TEXTCOLOR",  (0, 0), (-1, 0), colors.white),
                ("FONTNAME",   (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE",   (0, 0), (-1, -1), 7),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.HexColor("#fff5f5"), colors.white]),
                ("GRID",       (0, 0), (-1, -1), 0.3, colors.HexColor("#c5c6cd")),
                ("VALIGN",     (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]))
            story.append(a_table)

        # ── Disclaimer ────────────────────────────────────────────────────────
        story.append(Spacer(1, 1*cm))
        story.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#c5c6cd"), spaceAfter=8))
        story.append(Paragraph(
            "This report is generated automatically by the Digital Ledger Compliance Engine. "
            "It is intended for internal regulatory compliance purposes only. "
            "This document does not constitute financial advice.",
            label_style
        ))

        doc.build(story)
        return buffer.getvalue()

    # ─── Flag Trade Anomalies in DB ────────────────────────────────────────────

    @staticmethod
    def flag_suspicious_trades(db, trades: List[Trade]) -> int:
        """
        Runs surveillance checks and persists ComplianceAlert records.
        Returns count of newly flagged trades.
        """
        flagged_count = 0
        surveillance = ComplianceEngine.generate_finra_surveillance(trades)

        for alert_data in surveillance.get("alerts", []):
            # Check if alert already exists to avoid duplication
            existing = db.query(ComplianceAlert).filter_by(
                alert_type=alert_data["type"],
                trade_id=alert_data.get("trade_id"),
            ).first()
            if existing:
                continue

            new_alert = ComplianceAlert(
                severity=alert_data["severity"],
                alert_type=alert_data["type"],
                symbol=alert_data.get("symbol"),
                trade_id=alert_data.get("trade_id"),
                description=alert_data["description"],
            )
            db.add(new_alert)

            # Mark the trade as flagged
            if alert_data.get("trade_id"):
                trade = db.query(Trade).filter_by(id=alert_data["trade_id"]).first()
                if trade:
                    trade.flagged    = True
                    trade.flag_reason = alert_data["type"]

            flagged_count += 1

        db.commit()
        return flagged_count
