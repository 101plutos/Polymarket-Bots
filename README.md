# Polymarket-Bots

Variety of different Bots for Polymarket.

## Obsidian Integration

This project includes an Obsidian-friendly logging system to track your bots, trades, and daily performance in a local Markdown vault.

### Setup

1. The vault structure is located in `obsidian_vault/`.
2. You can open this folder directly in Obsidian as a Vault.

### Features

- **Bot Registry**: Automatically creates pages for each bot configuration in `obsidian_vault/Bots/`.
- **Trade Logging**: Logs every trade as a separate Markdown file with metadata (YAML frontmatter) in `obsidian_vault/Trades/`. This allows for powerful queries using the [Dataview plugin](https://github.com/blacksmithgu/obsidian-dataview).
- **Daily Summaries**: Aggregates daily PnL and trade counts in `obsidian_vault/Daily_Summaries/`.

### Usage

Use the `ObsidianLogger` class in your bot scripts:

```python
from src.obsidian_logger import ObsidianLogger

logger = ObsidianLogger()

# Log a trade
logger.log_trade(
    trade_id="12345",
    bot_name="MyBot",
    market="Presidential Election 2024",
    side="buy",
    amount=100,
    price=0.55
)
```

Run `python3 example_usage.py` to populate the vault with sample data.

### Recommended Obsidian Plugins

- **Dataview**: To query your trades and create dashboards.
- **Templater**: for advanced daily note templates.
