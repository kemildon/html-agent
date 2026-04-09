import pandas as pd
import numpy as np
from typing import Dict, Any, List
from .market_data import calculate_technical_indicators, calculate_risk_metrics, fetch_stock_info

DISCLAIMER = (
    "⚠️ This is not financial advice. All outputs are based on technical indicators "
    "and probabilistic models. Past performance does not guarantee future results."
)


class StockPredictor:

    # ─── Full Agent Advice ────────────────────────────────────────────────────

    @staticmethod
    def generate_advice(df: pd.DataFrame, symbol: str) -> Dict[str, Any]:
        """
        Produces a full structured advice object matching the agent output format:
        Stock, Action, Entry Timing, Reasoning, Risk Level, Expected Outcome,
        P/L Scenarios, Stop Loss, Confidence Score.
        """
        df      = calculate_technical_indicators(df)
        risk    = calculate_risk_metrics(df)
        info    = fetch_stock_info(symbol)
        last    = df.iloc[-1]
        current_price = float(last["Close"])

        # ── Scoring Engine ──────────────────────────────────────────────────
        score = 50  # base

        signals: List[str] = []

        # RSI
        rsi = float(last["RSI"]) if not pd.isna(last["RSI"]) else 50
        if rsi < 30:
            score += 20
            signals.append(f"RSI at {rsi:.1f} — oversold territory, potential reversal.")
        elif rsi < 45:
            score += 10
            signals.append(f"RSI at {rsi:.1f} — approaching oversold, momentum weakening.")
        elif rsi > 70:
            score -= 20
            signals.append(f"RSI at {rsi:.1f} — overbought territory, pullback risk.")
        elif rsi > 60:
            score -= 8
            signals.append(f"RSI at {rsi:.1f} — slightly elevated, watch for exhaustion.")
        else:
            signals.append(f"RSI at {rsi:.1f} — neutral zone.")

        # SMA Crossover
        sma20 = float(last["SMA_20"]) if not pd.isna(last["SMA_20"]) else current_price
        sma50 = float(last["SMA_50"]) if not pd.isna(last["SMA_50"]) else current_price
        if sma20 > sma50:
            score += 15
            signals.append(f"Golden cross active — SMA20 (${sma20:.2f}) above SMA50 (${sma50:.2f}), bullish trend.")
        else:
            score -= 10
            signals.append(f"Death cross pattern — SMA20 (${sma20:.2f}) below SMA50 (${sma50:.2f}), bearish bias.")

        # MACD
        macd   = float(last["MACD"])        if not pd.isna(last["MACD"])        else 0
        signal = float(last["Signal_Line"]) if not pd.isna(last["Signal_Line"]) else 0
        hist   = float(last["MACD_Hist"])   if not pd.isna(last["MACD_Hist"])   else 0
        if macd > signal:
            score += 15
            signals.append(f"MACD ({macd:.3f}) above signal line ({signal:.3f}) — bullish momentum.")
        else:
            score -= 10
            signals.append(f"MACD ({macd:.3f}) below signal line ({signal:.3f}) — bearish momentum.")
        if hist > 0 and hist > df["MACD_Hist"].iloc[-2]:
            score += 5
            signals.append("MACD histogram expanding — momentum accelerating upward.")

        # Bollinger Bands
        bb_upper = float(last["BB_Upper"]) if not pd.isna(last["BB_Upper"]) else current_price * 1.05
        bb_lower = float(last["BB_Lower"]) if not pd.isna(last["BB_Lower"]) else current_price * 0.95
        bb_width = float(last["BB_Width"]) if not pd.isna(last["BB_Width"]) else 0
        if current_price < bb_lower:
            score += 12
            signals.append(f"Price (${current_price:.2f}) below lower Bollinger Band (${bb_lower:.2f}) — oversold squeeze.")
        elif current_price > bb_upper:
            score -= 12
            signals.append(f"Price (${current_price:.2f}) above upper Bollinger Band (${bb_upper:.2f}) — overbought extension.")
        else:
            pct_pos = (current_price - bb_lower) / (bb_upper - bb_lower) if (bb_upper - bb_lower) != 0 else 0.5
            signals.append(f"Price within Bollinger Bands at {pct_pos*100:.0f}% of band range.")

        # Volatility adjustment
        vol = risk["volatility"]
        if vol > 0.6:
            score -= 10
            signals.append(f"High annualised volatility ({vol*100:.1f}%) — elevated risk environment.")
        elif vol < 0.2:
            score += 5
            signals.append(f"Low volatility ({vol*100:.1f}%) — stable price action.")

        score = max(0, min(100, score))

        # ── Recommendation ──────────────────────────────────────────────────
        if score >= 65:
            action = "BUY"
        elif score <= 35:
            action = "SELL"
        else:
            action = "HOLD"

        # ── Entry Timing ────────────────────────────────────────────────────
        if action == "BUY":
            if rsi < 35:
                timing = "Now — RSI confirms oversold entry point."
            elif current_price < sma20:
                timing = f"Wait for price to reclaim SMA20 (${sma20:.2f})."
            else:
                timing = f"Now — or on any dip toward ${(current_price * 0.98):.2f}."
        elif action == "SELL":
            timing = f"Now — or on any bounce toward ${(current_price * 1.02):.2f}."
        else:
            timing = "Hold current position; re-evaluate next session."

        # ── Risk Level ──────────────────────────────────────────────────────
        if vol > 0.5 or abs(risk["var_95"]) > 0.03:
            risk_level = "High"
        elif vol > 0.25 or abs(risk["var_95"]) > 0.015:
            risk_level = "Medium"
        else:
            risk_level = "Low"

        # ── ATR-based Stop Loss ─────────────────────────────────────────────
        atr = risk.get("atr", current_price * 0.02)
        if atr == 0:
            atr = current_price * 0.02
        stop_loss = round(current_price - (2.0 * atr), 2)  # 2× ATR below entry

        # ── Expected Outcomes ───────────────────────────────────────────────
        sector = info.get("sector", "Unknown")
        pe     = info.get("pe_ratio", None)

        if action == "BUY":
            short_term = f"Potential +5–12% gain over 2–4 weeks if momentum holds above SMA20."
            long_term  = f"Strong accumulation zone for {sector} sector; upside of 15–30% over 6–12 months if macro conditions remain favourable."
        elif action == "SELL":
            short_term = f"Expected decline of 5–10% in near term; RSI and MACD confirm downward pressure."
            long_term  = f"Risk of continued weakness; re-entry suggested below ${(current_price * 0.88):.2f} with fresh technical confirmation."
        else:
            short_term = f"Sideways consolidation expected; price likely to range between ${(current_price*0.97):.2f}–${(current_price*1.03):.2f}."
            long_term  = f"Wait for clearer directional signal before committing capital in {sector} sector."

        if pe and pe > 40:
            long_term += f" Note: elevated P/E ratio ({pe:.1f}x) implies stretched valuation risk."

        # ── P/L Scenarios (Monte Carlo) ─────────────────────────────────────
        pl_scenarios = StockPredictor.calculate_pl_scenarios(
            entry_price=current_price, quantity=100, horizon_days=30, volatility=vol
        )

        # ── Reasoning (narrative) ───────────────────────────────────────────
        reasoning = " | ".join(signals)
        reasoning += f" | Sector: {sector}."
        if pe:
            reasoning += f" | P/E: {pe:.1f}x."

        return {
            "symbol":            symbol,
            "current_price":     current_price,
            "action":            action,
            "entry_timing":      timing,
            "reasoning":         reasoning,
            "risk_level":        risk_level,
            "expected_outcome": {
                "short_term": short_term,
                "long_term":  long_term,
            },
            "pl_scenarios":          pl_scenarios,
            "suggested_stop_loss":   stop_loss,
            "confidence_score":      int(score),
            "indicators": {
                "rsi":            round(rsi, 2),
                "sma_20":         round(sma20, 2),
                "sma_50":         round(sma50, 2),
                "macd":           round(macd, 4),
                "signal_line":    round(signal, 4),
                "bb_upper":       round(bb_upper, 2),
                "bb_lower":       round(bb_lower, 2),
                "atr":            round(atr, 4),
                "volatility_ann": round(vol * 100, 2),
                "var_95":         round(risk["var_95"] * 100, 4),
                "sharpe_ratio":   round(risk["sharpe_ratio"], 4),
            },
            "disclaimer": DISCLAIMER,
        }

    # ─── Legacy Predict (backwards-compatible) ────────────────────────────────

    @staticmethod
    def predict_profitability(df: pd.DataFrame) -> Dict[str, Any]:
        """Lightweight backwards-compatible prediction (used by /api/predict/)."""
        df   = calculate_technical_indicators(df)
        last = df.iloc[-1]
        score = 50
        if not pd.isna(last["RSI"]):
            if last["RSI"] < 30:   score += 20
            elif last["RSI"] > 70: score -= 20
        if not pd.isna(last["SMA_20"]) and not pd.isna(last["SMA_50"]):
            score += 15 if last["SMA_20"] > last["SMA_50"] else -10
        if not pd.isna(last["MACD"]) and not pd.isna(last["Signal_Line"]):
            score += 15 if last["MACD"] > last["Signal_Line"] else -10
        score = max(0, min(100, score))
        recommendation = "BUY" if score > 65 else ("SELL" if score < 35 else "HOLD")
        return {
            "score":          score,
            "recommendation": recommendation,
            "indicators": {
                "rsi":    float(last["RSI"])         if not pd.isna(last["RSI"])    else 50.0,
                "sma_20": float(last["SMA_20"])      if not pd.isna(last["SMA_20"]) else 0.0,
                "sma_50": float(last["SMA_50"])      if not pd.isna(last["SMA_50"]) else 0.0,
                "macd":   float(last["MACD"])        if not pd.isna(last["MACD"])   else 0.0,
            },
        }

    # ─── Monte Carlo P/L Scenarios ────────────────────────────────────────────

    @staticmethod
    def calculate_pl_scenarios(
        entry_price: float,
        quantity: int,
        horizon_days: int,
        volatility: float,
    ) -> List[Dict[str, Any]]:
        """
        Monte Carlo simulation (10,000 paths) to produce three P/L scenarios.
        Uses Geometric Brownian Motion: S_T = S_0 * exp((μ - σ²/2)T + σ√T·Z)
        μ assumed 8% annualised (long-run equity average).
        """
        np.random.seed(42)
        n_simulations = 10_000
        mu    = 0.08                        # 8% annualised drift
        T     = horizon_days / 252.0        # fraction of trading year
        daily_drift = (mu - 0.5 * volatility ** 2) * T
        daily_shock = volatility * np.sqrt(T)
        Z             = np.random.standard_normal(n_simulations)
        final_prices  = entry_price * np.exp(daily_drift + daily_shock * Z)
        returns_pct   = (final_prices - entry_price) / entry_price * 100

        # Best case (95th percentile), Worst case (5th percentile), Most Likely (median)
        best_pct    = float(np.percentile(returns_pct, 95))
        worst_pct   = float(np.percentile(returns_pct,  5))
        likely_pct  = float(np.median(returns_pct))

        total_cost = entry_price * quantity

        return [
            {
                "label":          "Best Case",
                "outcome_pct":    round(best_pct, 2),
                "outcome_dollar": round(best_pct / 100 * total_cost, 2),
                "probability":    "~5% chance (95th percentile)",
                "reasoning":      "Strong momentum continuation; volatility moves decisively in your favour.",
            },
            {
                "label":          "Worst Case",
                "outcome_pct":    round(worst_pct, 2),
                "outcome_dollar": round(worst_pct / 100 * total_cost, 2),
                "probability":    "~5% chance (5th percentile)",
                "reasoning":      "Adverse macro event or sector sell-off amplified by volatility.",
            },
            {
                "label":          "Most Likely",
                "outcome_pct":    round(likely_pct, 2),
                "outcome_dollar": round(likely_pct / 100 * total_cost, 2),
                "probability":    "~50% chance (median of simulation)",
                "reasoning":      "Expected outcome based on historical drift and current volatility regime.",
            },
        ]

    # ─── Position Sizing ──────────────────────────────────────────────────────

    @staticmethod
    def suggest_position_size(
        capital: float,
        risk_pct: float,
        entry_price: float,
        stop_loss: float,
    ) -> Dict[str, Any]:
        """
        Risk-based position sizing:
          Max $ at risk = capital × risk_pct
          Shares        = max_risk / (entry - stop_loss)
        """
        if entry_price <= stop_loss:
            return {"error": "Entry price must be above stop-loss."}
        max_risk = capital * (risk_pct / 100)
        risk_per_share = entry_price - stop_loss
        shares = int(max_risk / risk_per_share)
        position_value = shares * entry_price
        return {
            "recommended_shares": shares,
            "position_value":     round(position_value, 2),
            "max_risk_dollar":    round(max_risk, 2),
            "risk_per_share":     round(risk_per_share, 2),
            "capital_allocated_pct": round(position_value / capital * 100, 2) if capital > 0 else 0,
        }
