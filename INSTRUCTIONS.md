# Polymarket to Notion Trade Tracker

This tool fetches your trading history from Polymarket and syncs it to a Notion database.

## Prerequisites

1.  **Polymarket API Credentials**:
    *   You need API keys for the Polymarket CLOB (Central Limit Order Book).
    *   You can generate these via the Polymarket UI or API if supported, or check [Polymarket API Docs](https://docs.polymarket.com/).
    *   Required: API Key, API Secret, Passphrase.
    *   Also required: Your Polygon Wallet Private Key (for signing requests, if needed by the client) and Wallet Address.

2.  **Notion Integration**:
    *   Go to [Notion Developers](https://www.notion.so/my-integrations) and create a new integration.
    *   Get the **Internal Integration Secret** (API Key).
    *   Create a new Database in Notion (Full Page or Inline).
    *   **Share** the database page with your new Integration (click "..." > "Add connections" > Select your integration).
    *   Get the **Database ID** from the URL (it's the long string between the workspace name and the `?`).

## Database Schema

Create the following properties in your Notion Database:

| Property Name | Type       |
| :--- | :--- |
| **Trade ID** | Text       |
| **Market**   | Title      |
| **Side**     | Select     |
| **Price**    | Number     |
| **Size**     | Number     |
| **Value**    | Number     |
| **Timestamp**| Date       |
| **Outcome**  | Text       |
| **Tx Hash**  | Text       |

## Setup

1.  **Install Dependencies**:
    ```bash
    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt
    ```

2.  **Configure Environment**:
    *   Copy `.env.example` to `.env`:
        ```bash
        cp .env.example .env
        ```
    *   Fill in your credentials in `.env`:
        ```
        POLY_KEY=...
        POLY_SECRET=...
        POLY_PASSPHRASE=...
        PRIVATE_KEY=...
        MAKER_ADDRESS=...
        NOTION_API_KEY=...
        NOTION_DATABASE_ID=...
        ```

## Usage

Run the sync script:

```bash
python sync.py
```

The script will:
1.  Fetch your trades from Polymarket.
2.  Check which ones are missing from Notion.
3.  Fetch market details for new trades.
4.  Add them to your Notion database.
