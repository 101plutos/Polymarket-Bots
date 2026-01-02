import time
from polymarket import PolymarketService
from notion import NotionService
from datetime import datetime

def format_trade_for_notion(trade, market_data):
    # Extract relevant fields
    # Adjust these keys based on actual API response
    trade_id = trade.get("id") or trade.get("hash") or f"{trade.get('transaction_hash')}_{trade.get('log_index')}"
    
    price = float(trade.get("price", 0))
    size = float(trade.get("size", 0))
    side = trade.get("side", "UNKNOWN").upper()
    timestamp = trade.get("timestamp")
    
    # Convert timestamp to ISO 8601 if it's unix
    try:
        ts = float(timestamp)
        # If timestamp is likely in milliseconds (e.g. > 2000-01-01 in seconds is 946684800)
        # 10^10 is year 2286. 10^12 is milliseconds.
        if ts > 10**11:
            ts = ts / 1000
        timestamp = datetime.fromtimestamp(ts).isoformat()
    except (ValueError, TypeError):
        # If it's already a string or parseable format, leave it or handle specific string format
        pass
    
    market_title = "Unknown Market"
    outcome = "Unknown"
    
    if market_data:
        market_title = market_data.get("question", "Unknown Market")
        # Find outcome label
        token_id = trade.get("asset_id")
        tokens = market_data.get("tokens", [])
        for token in tokens:
            if token.get("token_id") == token_id:
                outcome = token.get("outcome", "Unknown")
                break
                
    return {
        "id": str(trade_id),
        "price": price,
        "size": size,
        "side": side,
        "timestamp": timestamp,
        "market_name": market_title,
        "outcome": outcome,
        "transaction_hash": trade.get("transaction_hash", "")
    }

def main():
    print("Starting Polymarket -> Notion Sync...")
    
    poly_service = PolymarketService()
    notion_service = NotionService()
    
    if not poly_service.client:
        print("Polymarket service not available. Exiting.")
        return

    if not notion_service.client:
        print("Notion service not available. Exiting.")
        return

    print("Fetching trades...")
    trades = poly_service.get_my_trades()
    print(f"Found {len(trades)} trades.")
    
    # Cache for market data to avoid repeated API calls
    market_cache = {}
    
    for trade in trades:
        try:
            trade_id = trade.get("id") or trade.get("hash")
            if not trade_id:
                # Try to construct ID
                trade_id = f"{trade.get('transaction_hash')}_{trade.get('log_index')}"
            
            if notion_service.trade_exists(str(trade_id)):
                print(f"Trade {trade_id} already exists in Notion. Skipping.")
                continue
                
            token_id = trade.get("asset_id")
            market_data = None
            
            if token_id:
                if token_id in market_cache:
                    market_data = market_cache[token_id]
                else:
                    print(f"Fetching metadata for token {token_id}...")
                    market_data = poly_service.get_token_metadata(token_id)
                    if market_data:
                        market_cache[token_id] = market_data
                    time.sleep(0.2) # Rate limit politeness
            
            notion_trade = format_trade_for_notion(trade, market_data)
            notion_service.add_trade(notion_trade)
            
        except Exception as e:
            print(f"Error processing trade {trade}: {e}")
            
    print("Sync complete.")

if __name__ == "__main__":
    main()
