import os
from dotenv import load_dotenv

load_dotenv()

# Polymarket Config
POLY_HOST = os.getenv("POLY_HOST", "https://clob.polymarket.com")
POLY_KEY = os.getenv("POLY_KEY")
POLY_SECRET = os.getenv("POLY_SECRET")
POLY_PASSPHRASE = os.getenv("POLY_PASSPHRASE")
CHAIN_ID = int(os.getenv("CHAIN_ID", "137")) # Polygon Mainnet
PRIVATE_KEY = os.getenv("PRIVATE_KEY") 
MAKER_ADDRESS = os.getenv("MAKER_ADDRESS")

# Notion Config
NOTION_API_KEY = os.getenv("NOTION_API_KEY")
NOTION_DATABASE_ID = os.getenv("NOTION_DATABASE_ID")
