import pandas as pd
import yfinance as yf

print("Loading stock universe...")

universe = pd.read_csv("tickers.csv")
symbols = universe["symbol"].tolist()

print("Downloading market data...")

data = yf.download(symbols, period="5y", group_by="ticker")

data.to_pickle("market_data.pkl")

print("Market data saved to market_data.pkl")
