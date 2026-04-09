from typing import List, Dict, Any
from collections import defaultdict
from ..models import Trade
from .compliance import ComplianceEngine


class RiskManager:

    # ─── Portfolio Risk Assessment ─────────────────────────────────────────────

    @staticmethod
    def assess_portfolio_risk(trades: List[Trade]) -> Dict[str, Any]:
        """
        Assesses portfolio-level risk:
          - Total exposure (long - short)
          - Concentration by symbol (Herfindahl-Hirschman Index)
          - Diversification score (0–100)
          - Top holding percentage
          - Estimated portfolio VaR (simplified)
          - Risk warnings
        """
        if not trades:
            return {
                "total_exposure": 0, "diversification_score": 0,
                "concentration_risk": "UNKNOWN", "top_holding_pct": 0,
                "var_portfolio": 0, "warnings": [], "positions": [],
            }

        # ── Build Position Map ───────────────────────────────────────────────
        positions: Dict[str, Dict[str, float]] = defaultdict(lambda: {"long": 0.0, "short": 0.0, "net": 0.0})
        for t in trades:
            notional = t.quantity * t.price
            if t.side.upper() == "BUY":
                positions[t.symbol]["long"]  += notional
                positions[t.symbol]["net"]   += notional
            else:
                positions[t.symbol]["short"] += notional
                positions[t.symbol]["net"]   -= notional

        # ── Exposure ─────────────────────────────────────────────────────────
        gross_long     = sum(v["long"]  for v in positions.values())
        gross_short    = sum(v["short"] for v in positions.values())
        total_exposure = abs(gross_long - gross_short)

        if total_exposure == 0:
            return {
                "total_exposure": 0, "diversification_score": 100,
                "concentration_risk": "LOW", "top_holding_pct": 0,
                "var_portfolio": 0, "warnings": [], "positions": [],
            }

        # ── Concentration (HHI) ──────────────────────────────────────────────
        symbol_pcts = {
            sym: abs(v["net"]) / total_exposure * 100
            for sym, v in positions.items()
            if abs(v["net"]) > 0
        }
        hhi = sum(p ** 2 for p in symbol_pcts.values())   # 0–10,000
        # Normalise HHI to diversification score: 100 = maximally diversified
        n   = len(symbol_pcts)
        min_hhi = (100.0 ** 2 / n) if n > 0 else 10_000
        diversification_score = max(0, min(100, round(100 - (hhi - min_hhi) / (10_000 - min_hhi) * 100, 1)))

        top_symbol  = max(symbol_pcts, key=symbol_pcts.get)
        top_pct     = symbol_pcts[top_symbol]

        if top_pct > 50:
            concentration_risk = "HIGH"
        elif top_pct > 30:
            concentration_risk = "MEDIUM"
        else:
            concentration_risk = "LOW"

        # ── Portfolio VaR (simplified 1-day 95% estimate) ────────────────────
        # Assume ~1.5% average daily VaR for a mixed equity portfolio
        assumed_daily_var_pct = 0.015
        var_portfolio = round(total_exposure * assumed_daily_var_pct, 2)

        # ── Warnings ─────────────────────────────────────────────────────────
        warnings = RiskManager._generate_risk_warnings(symbol_pcts, top_pct, top_symbol, n)

        # ── Positions Summary ─────────────────────────────────────────────────
        positions_out = [
            {
                "symbol":       sym,
                "net_exposure": round(v["net"], 2),
                "long":         round(v["long"], 2),
                "short":        round(v["short"], 2),
                "pct_of_portfolio": round(symbol_pcts.get(sym, 0), 2),
            }
            for sym, v in sorted(positions.items(), key=lambda x: -abs(x[1]["net"]))
        ]

        # ── Basel III (with mock capital figures) ─────────────────────────────
        basel = ComplianceEngine.calculate_basel_iii_metrics(
            liquid_assets        = total_exposure * 0.20,
            risk_weighted_assets = total_exposure,
            tier1_capital        = total_exposure * 0.15,
            tier2_capital        = total_exposure * 0.02,
        )

        return {
            "total_exposure":        round(total_exposure, 2),
            "gross_long":            round(gross_long, 2),
            "gross_short":           round(gross_short, 2),
            "num_positions":         n,
            "diversification_score": diversification_score,
            "concentration_risk":    concentration_risk,
            "top_holding":           top_symbol,
            "top_holding_pct":       round(top_pct, 2),
            "var_portfolio":         var_portfolio,
            "hhi":                   round(hhi, 1),
            "warnings":              warnings,
            "positions":             positions_out,
            "basel_iii":             basel,
        }

    # ─── Risk Warnings ────────────────────────────────────────────────────────

    @staticmethod
    def _generate_risk_warnings(
        symbol_pcts: Dict[str, float],
        top_pct: float,
        top_symbol: str,
        n: int,
    ) -> List[Dict[str, str]]:
        warnings = []

        if top_pct > 60:
            warnings.append({
                "level":    "HIGH",
                "category": "CONCENTRATION",
                "message":  f"{top_symbol} represents {top_pct:.1f}% of portfolio — severe concentration risk.",
                "affected": top_symbol,
            })
        elif top_pct > 35:
            warnings.append({
                "level":    "MEDIUM",
                "category": "CONCENTRATION",
                "message":  f"{top_symbol} at {top_pct:.1f}% of portfolio — consider reducing position to below 30%.",
                "affected": top_symbol,
            })

        if n < 3:
            warnings.append({
                "level":    "HIGH",
                "category": "DIVERSIFICATION",
                "message":  f"Portfolio holds only {n} symbol(s). Minimum 5–8 instruments recommended for adequate diversification.",
                "affected": None,
            })
        elif n < 5:
            warnings.append({
                "level":    "MEDIUM",
                "category": "DIVERSIFICATION",
                "message":  f"{n} symbols held. Consider expanding to 8+ positions across sectors.",
                "affected": None,
            })

        # Warn on symbols with short exposure
        short_symbols = [sym for sym, pct in symbol_pcts.items() if pct < 0]
        if short_symbols:
            warnings.append({
                "level":    "MEDIUM",
                "category": "LEVERAGE",
                "message":  f"Net short exposure detected on: {', '.join(short_symbols)}. Ensure margin requirements are met.",
                "affected": ", ".join(short_symbols),
            })

        return warnings

    # ─── Stop-Loss Breach Check ───────────────────────────────────────────────

    @staticmethod
    def check_stop_loss_breach(
        trade: Trade,
        current_price: float,
        stop_loss_pct: float = 0.05,
    ) -> Dict[str, Any]:
        """
        Returns a breach alert if current_price is below the implied stop-loss
        (entry price minus stop_loss_pct %).
        """
        stop_price = trade.price * (1 - stop_loss_pct)
        breached   = current_price < stop_price
        return {
            "symbol":        trade.symbol,
            "trade_id":      trade.id,
            "entry_price":   trade.price,
            "stop_loss":     round(stop_price, 2),
            "current_price": current_price,
            "breached":      breached,
            "loss_pct":      round((current_price - trade.price) / trade.price * 100, 2),
            "message": (
                f"⚠️ Stop-loss breached on {trade.symbol}! "
                f"Current ${current_price:.2f} < Stop ${stop_price:.2f}."
            ) if breached else f"{trade.symbol} within stop-loss boundaries.",
        }
