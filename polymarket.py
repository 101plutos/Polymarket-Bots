from py_clob_client.client import ClobClient
from py_clob_client.constants import PolygonConstants
import requests
import config

class PolymarketService:
    def __init__(self):
        if not config.POLY_KEY or not config.POLY_SECRET or not config.POLY_PASSPHRASE:
            print("Warning: Polymarket API credentials not found. Some features may not work.")
            self.client = None
        else:
            try:
                self.client = ClobClient(
                    host=config.POLY_HOST,
                    key=config.POLY_KEY,
                    secret=config.POLY_SECRET,
                    passphrase=config.POLY_PASSPHRASE,
                    chain_id=config.CHAIN_ID,
                    private_key=config.PRIVATE_KEY
                )
            except Exception as e:
                print(f"Error initializing Polymarket client: {e}")
                self.client = None

    def get_markets(self):
        """Fetch markets."""
        if not self.client:
            # Fallback to public request if client init failed (if supported) or just fail
            # Re-implement simple request for public data if needed, but for now just return empty
            print("Client not initialized")
            return []
        
        try:
            return self.client.get_markets()
        except Exception as e:
            print(f"Error fetching markets: {e}")
            return []

    def get_my_trades(self, maker_address: str = None):
        """
        Fetch trades.
        """
        if not self.client:
            print("Client not initialized")
            return []
            
        try:
            if maker_address:
                return self.client.get_trades(maker_address=maker_address)
            elif config.MAKER_ADDRESS:
                return self.client.get_trades(maker_address=config.MAKER_ADDRESS)
            else:
                print("Warning: maker_address not provided")
                return []
        except Exception as e:
            print(f"Error fetching trades: {e}")
            return []

    def get_token_metadata(self, token_id: str):
        """
        Fetch market metadata for a given token_id using Gamma API.
        """
        try:
            # Using Gamma API for rich metadata
            url = f"https://gamma-api.polymarket.com/markets?token_id={token_id}"
            response = requests.get(url)
            response.raise_for_status()
            data = response.json()
            if isinstance(data, list) and len(data) > 0:
                return data[0] # Returns market object
            return None
        except Exception as e:
            print(f"Error fetching token metadata for {token_id}: {e}")
            return None
