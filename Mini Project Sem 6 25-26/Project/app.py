from flask import Flask, render_template, request, redirect, url_for, session
from supabase import create_client, Client
import pandas as pd
import numpy as np

# ---------- LOAD TICKER SECTOR MAP ----------
ticker_df = pd.read_csv("tickers.csv")
sector_map = dict(zip(ticker_df["symbol"], ticker_df["sector"]))

app = Flask(__name__)
app.secret_key = "supersecretkey"

SUPABASE_URL = "https://ftxjzotxrnbmdolbkpii.supabase.co"
SUPABASE_KEY = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6ImZ0eGp6b3R4cm5ibWRvbGJrcGlpIiwicm9sZSI6ImFub24iLCJpYXQiOjE3NzA3MDc2NzEsImV4cCI6MjA4NjI4MzY3MX0.rTSW9fDXzjdJuJe6a1VTNNJHvQV2YgBV7CojPQr22GA"
supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

# ---------- LOAD MARKET DATA ONCE ----------
try:
    market_data = pd.read_pickle("market_data.pkl")
    print("✅ Market data loaded once")
except Exception as e:
    print("❌ Failed to load market data:", e)
    market_data = None


# ==============================
# FEATURE ENGINEERING
# ==============================
def compute_features(data, years, excluded_sectors):
    stocks = []

    for ticker in data.columns.levels[0]:
        close = data[ticker]["Close"].dropna()
        if len(close) < 200:
            continue

        returns = close.pct_change().dropna()
        volatility = returns.std() * np.sqrt(252)

        lookback_days = int(years * 252)
        price_start = close.iloc[-lookback_days] if len(close) > lookback_days else close.iloc[0]
        price_end = close.iloc[-1]

        cagr = (price_end / price_start) ** (1 / years) - 1
        annual_return = cagr * 100

        # Relaxed filter
        if annual_return < -5:
            continue

        growth_score = max(annual_return, 0) / 100
        stability_score = 1 / (volatility * 10 + 1)

        trend = close.rolling(30).mean().dropna()
        consistency_score = 1 / (trend.pct_change().std() * 50 + 1)

        trust_raw = (
            0.2 * growth_score +
            0.5 * stability_score +
            0.3 * consistency_score
        )

        sector = sector_map.get(ticker, "Unknown")
        if sector in excluded_sectors:
            continue

        stocks.append({
            "name": ticker.replace(".NS", ""),
            "symbol": ticker,
            "sector": sector,
            "price": round(close.iloc[-1], 2),
            "return": round(annual_return, 2),
            "cagr": cagr,
            "trust_raw": trust_raw
        })

    return stocks


# ==============================
# RANKING
# ==============================
def rank_stocks(stocks, risk):

    trust_vals = [s["trust_raw"] for s in stocks]
    min_t, max_t = min(trust_vals), max(trust_vals)

    for s in stocks:
        s["trust"] = round(
            100 * (s["trust_raw"] - min_t) / (max_t - min_t + 1e-6), 2
        )

    return_vals = [max(s["return"], 0) for s in stocks]
    min_r, max_r = min(return_vals), max(return_vals)

    for s in stocks:
        s["return_norm"] = round(
            100 * (max(s["return"], 0) - min_r) / (max_r - min_r + 1e-6), 2
        )

        if risk == "low":
            s["rank_score"] = s["trust"] - 0.5*s["return_norm"]

        elif risk == "medium":
            s["rank_score"] = 0.5*s["trust"] + 0.5*s["return_norm"]

        else:
            s["rank_score"] = 0.7*s["return_norm"] + 0.3*s["trust"]

    return sorted(stocks, key=lambda x: x["rank_score"], reverse=True)


# ==============================
# ALLOCATION ENGINE
# ==============================
def allocate_portfolio(stocks, amount_val, risk):

    # STOCK COUNT
    if amount_val < 3000:
        max_stocks = 3
    elif amount_val < 10000:
        max_stocks = 5
    else:
        max_stocks = 8

    # POOL SELECTION (BALANCED)
    if risk == "low":
        budget_limit = amount_val * 0.65
        pool = stocks[:max_stocks * 3]

    elif risk == "medium":
        budget_limit = amount_val * 0.75
        pool = stocks[:max_stocks * 5]

    else:
        budget_limit = amount_val
        pool = stocks[:max_stocks * 5]

    top_stocks = []

    for s in pool:
        if s["price"] <= budget_limit:
            top_stocks.append(s)
        if len(top_stocks) >= max_stocks:
            break

    if len(top_stocks) < 2:
        top_stocks = stocks[:max_stocks]

    # SIGNAL CALCULATION
    power = 0.6 if risk == "low" else 1.4 if risk == "high" else 1.0

    signals = []
    for s in top_stocks:

        if risk == "low":
            signal = 0.7*s["trust"] + 0.3*(100 - s["return_norm"])

        elif risk == "medium":
            signal = 0.65*s["trust"] + 0.35*s["return_norm"]

        else:
            signal = 0.2*s["trust"] + 0.8*s["return_norm"]

        signals.append(signal ** power)

    total_weight = sum(signals)

    for i, s in enumerate(top_stocks):
        s["allocation"] = (signals[i] / total_weight) * 100

    # SHARE CALC
    total_invested = 0

    for s in top_stocks:
        allocated_amount = (s["allocation"] / 100) * amount_val
        shares = int(allocated_amount // s["price"])

        s["shares"] = shares
        s["invested_amount"] = round(shares * s["price"], 2)

        total_invested += s["invested_amount"]

    remaining_cash = amount_val - total_invested

    # SMART REINVESTMENT
    while True:
        for s in top_stocks:
            if total_invested > 0:
                s["gap"] = (s["allocation"]/100) - (s["invested_amount"]/total_invested)
            else:
                s["gap"] = 0

        best = max(top_stocks, key=lambda x: x["gap"])

        if remaining_cash >= best["price"]:
            best["shares"] += 1
            best["invested_amount"] += best["price"]
            total_invested += best["price"]
            remaining_cash -= best["price"]
            continue

        cheapest = min(top_stocks, key=lambda x: x["price"])

        if remaining_cash >= cheapest["price"]:
            cheapest["shares"] += 1
            cheapest["invested_amount"] += cheapest["price"]
            total_invested += cheapest["price"]
            remaining_cash -= cheapest["price"]
        else:
            break

    # FINAL NORMALIZATION
    for s in top_stocks:
        if total_invested > 0:
            s["allocation"] = round((s["invested_amount"]/total_invested)*100, 2)
        else:
            s["allocation"] = 0

    return top_stocks, round(total_invested,2), round(remaining_cash,2)


# ==============================
# EXPLANATION
# ==============================
def generate_explanation(risk, years, portfolio_trust, stocks):

    if risk == "low":
        style = "focused on stability and low volatility stocks"
    elif risk == "medium":
        style = "balanced between growth and stability"
    else:
        style = "focused on high growth opportunities with higher risk"

    top_stock = stocks[0]["name"] if stocks else "selected stocks"

    return f"""
    This portfolio is {style} based on your {years}-year investment horizon.

    Stocks are ranked using growth, stability and consistency.
    Higher trust stocks receive higher allocation.

    Portfolio trust score is {portfolio_trust}.

    {top_stock} is one of the top picks due to strong performance.
    """


# ==============================
# ROUTES
# ==============================
@app.route("/")
@app.route("/login", methods=["GET","POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email")
        password = request.form.get("password")

        try:
            res = supabase.auth.sign_in_with_password({
                "email": email,
                "password": password
            })

            if res.user:
                session["user"] = res.user.id
                return redirect(url_for("goals"))

        except Exception as e:
            return f"Login failed: {str(e)}"

    return render_template("login.html")


@app.route("/signup", methods=["GET","POST"])
def signup():
    if request.method == "POST":
        email = request.form.get("email")
        password = request.form.get("password")

        try:
            res = supabase.auth.sign_up({
                "email": email,
                "password": password
            })

            if res.user:
                return redirect(url_for("login"))

        except Exception as e:
            return f"Signup failed: {str(e)}"

    return render_template("signup.html")


@app.route("/goals")
def goals():
    if "user" not in session:
        return redirect(url_for("login"))

    return render_template("index.html")


@app.route("/success", methods=["GET", "POST"])
def success():

    if "user" not in session:
        return redirect(url_for("login"))

    amount = request.form.get("amount", "50000")
    risk = request.form.get("risk", "medium")
    years = int(request.form.get("years", 3))
    amount_val = float(amount)

    excluded_sectors = request.form.getlist("exclude_sectors")

    if market_data is None:
        return "Market data not available"

    stocks = compute_features(market_data, years, excluded_sectors)

    if len(stocks) < 3:
        return "Too many sectors excluded."

    stocks = rank_stocks(stocks, risk)

    top_stocks, total_invested, remaining_cash = allocate_portfolio(
        stocks, amount_val, risk
    )

    portfolio_trust = round(
        sum((s["allocation"]/100)*s["trust"] for s in top_stocks), 1
    )

    # PROJECTION
    total_low = 0
    total_high = 0

    for s in top_stocks:
        cagr = s["cagr"]
        s["projected_return"] = round(cagr * 100, 2)

        adj = 0.01 if risk=="low" else 0.015 if risk=="medium" else 0.02

        total_low += s["invested_amount"]*((1+cagr-adj)**years)
        total_high += s["invested_amount"]*((1+cagr+adj)**years)

    explanation = generate_explanation(risk, years, portfolio_trust, top_stocks)

    return render_template(
        "success.html",
        amount=amount,
        risk=risk,
        years=years,
        expected_low=round(total_low),
        expected_high=round(total_high),
        remaining_cash=remaining_cash,
        total_invested=total_invested,
        portfolio_trust=portfolio_trust,
        stocks=top_stocks,
        explanation=explanation
    )


@app.route("/logout")
def logout():
    session.pop("user", None)
    return redirect(url_for("login"))


if __name__ == "__main__":
    app.run(debug=True)