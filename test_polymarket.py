from polymarket import PolymarketClient

def test_fetch_markets():
    client = PolymarketClient()
    try:
        data = client.get_markets()
        print("Successfully fetched markets")
        # Print first market to see structure
        if "data" in data and len(data["data"]) > 0:
            print(data["data"][0])
        elif isinstance(data, list) and len(data) > 0:
            print(data[0])
        else:
            print("No markets found or unexpected format", data)
    except Exception as e:
        print(f"Error fetching markets: {e}")

def test_fetch_trades():
    client = PolymarketClient()
    try:
        trades = client.get_trades()
        print(f"Fetched {len(trades)} trades")
        if len(trades) > 0:
            print(trades[0])
    except Exception as e:
        print(f"Error fetching trades: {e}")

if __name__ == "__main__":
    # test_fetch_markets()
    test_fetch_trades()
