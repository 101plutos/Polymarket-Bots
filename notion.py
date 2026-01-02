from notion_client import Client
import config
from datetime import datetime

class NotionService:
    def __init__(self):
        if not config.NOTION_API_KEY:
            print("Warning: Notion API Key not found.")
            self.client = None
        else:
            self.client = Client(auth=config.NOTION_API_KEY)
            
    def get_database(self):
        if not self.client or not config.NOTION_DATABASE_ID:
            return None
        return self.client.databases.retrieve(database_id=config.NOTION_DATABASE_ID)

    def add_trade(self, trade: dict):
        if not self.client or not config.NOTION_DATABASE_ID:
            print("Notion client not ready")
            return

        # Map trade data to Notion properties
        # This mapping depends on the exact structure of 'trade' from Polymarket
        # and the schema of the Notion database.
        
        # Example Trade Data (Hypothetical):
        # {
        #   "id": "trade_123",
        #   "price": "0.50",
        #   "size": "100",
        #   "side": "BUY",
        #   "timestamp": "2023-01-01T12:00:00Z",
        #   "market_name": "Will Bitcoin hit 100k?",
        #   "outcome": "Yes",
        #   "transaction_hash": "0x..."
        # }
        
        try:
            properties = {
                "Trade ID": {"rich_text": [{"text": {"content": str(trade.get("id", ""))}}]},
                "Market": {"title": [{"text": {"content": trade.get("market_name", "Unknown Market")}}]},
                "Side": {"select": {"name": trade.get("side", "UNKNOWN")}},
                "Price": {"number": float(trade.get("price", 0))},
                "Size": {"number": float(trade.get("size", 0))},
                "Value": {"number": float(trade.get("size", 0)) * float(trade.get("price", 0))},
                "Timestamp": {"date": {"start": trade.get("timestamp")}},
                "Outcome": {"rich_text": [{"text": {"content": trade.get("outcome", "")}}]},
                "Tx Hash": {"rich_text": [{"text": {"content": trade.get("transaction_hash", "")}}]},
            }
            
            self.client.pages.create(
                parent={"database_id": config.NOTION_DATABASE_ID},
                properties=properties
            )
            print(f"Added trade {trade.get('id')} to Notion.")
        except Exception as e:
            print(f"Error adding trade to Notion: {e}")
            
    def trade_exists(self, trade_id: str) -> bool:
        """Check if trade already exists in Notion to avoid duplicates."""
        if not self.client or not config.NOTION_DATABASE_ID:
            return False
            
        try:
            response = self.client.databases.query(
                database_id=config.NOTION_DATABASE_ID,
                filter={
                    "property": "Trade ID",
                    "rich_text": {
                        "equals": trade_id
                    }
                }
            )
            return len(response.get("results", [])) > 0
        except Exception as e:
            print(f"Error checking trade existence: {e}")
            return False
