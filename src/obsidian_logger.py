import os
import datetime
import json
from typing import Dict, Any, Optional

class ObsidianLogger:
    def __init__(self, vault_path: str = "obsidian_vault"):
        self.vault_path = vault_path
        self.trades_path = os.path.join(vault_path, "Trades")
        self.bots_path = os.path.join(vault_path, "Bots")
        self.daily_path = os.path.join(vault_path, "Daily_Summaries")
        
        self._ensure_directories()

    def _ensure_directories(self):
        for path in [self.trades_path, self.bots_path, self.daily_path]:
            os.makedirs(path, exist_ok=True)

    def _format_frontmatter(self, metadata: Dict[str, Any]) -> str:
        lines = ["---"]
        for key, value in metadata.items():
            if value is None:
                continue
            if isinstance(value, bool):
                val_str = "true" if value else "false"
            elif isinstance(value, (int, float)):
                val_str = str(value)
            elif isinstance(value, list):
                # Simple list formatting
                val_str = "\n" + "\n".join([f"  - {v}" for v in value])
                lines.append(f"{key}:{val_str}")
                continue
            else:
                val_str = f'"{value}"'
            lines.append(f"{key}: {val_str}")
        lines.append("---\n")
        return "\n".join(lines)

    def log_trade(self, 
                  trade_id: str, 
                  bot_name: str, 
                  market: str, 
                  side: str, 
                  amount: float, 
                  price: float, 
                  timestamp: Optional[datetime.datetime] = None,
                  tags: list = None):
        
        if timestamp is None:
            timestamp = datetime.datetime.now()
            
        date_str = timestamp.strftime("%Y-%m-%d")
        time_str = timestamp.strftime("%H:%M:%S")
        filename = f"{date_str}_{trade_id}.md"
        filepath = os.path.join(self.trades_path, filename)

        metadata = {
            "type": "trade",
            "trade_id": trade_id,
            "bot": bot_name,
            "market": market,
            "side": side,
            "amount": amount,
            "price": price,
            "value": amount * price,
            "date": date_str,
            "time": time_str,
            "status": "open",
            "tags": tags or ["trade"]
        }

        content = self._format_frontmatter(metadata)
        content += f"# Trade {trade_id}\n\n"
        content += f"**Bot:** [[{bot_name}]]\n"
        content += f"**Market:** {market}\n"
        content += f"**Side:** {side}\n"
        content += f"**Price:** ${price:.2f}\n"
        content += f"**Amount:** {amount}\n"
        content += f"**Total Value:** ${amount * price:.2f}\n\n"
        content += "## Notes\n\n"

        with open(filepath, "w") as f:
            f.write(content)
        
        print(f"Logged trade to {filepath}")
        return filepath

    def register_bot(self, bot_name: str, strategy: str, config: Dict[str, Any]):
        filename = f"{bot_name}.md"
        filepath = os.path.join(self.bots_path, filename)

        metadata = {
            "type": "bot",
            "name": bot_name,
            "strategy": strategy,
            "status": "active",
            "created_at": datetime.datetime.now().strftime("%Y-%m-%d")
        }

        content = self._format_frontmatter(metadata)
        content += f"# Bot: {bot_name}\n\n"
        content += f"**Strategy:** {strategy}\n\n"
        content += "## Configuration\n\n"
        content += "```json\n"
        content += json.dumps(config, indent=2)
        content += "\n```\n\n"
        content += "## Performance Notes\n\n"

        with open(filepath, "w") as f:
            f.write(content)
            
        print(f"Registered bot to {filepath}")
        return filepath

    def update_daily_summary(self, date: datetime.date, pnl: float, trade_count: int):
        date_str = date.strftime("%Y-%m-%d")
        filename = f"{date_str}.md"
        filepath = os.path.join(self.daily_path, filename)

        # Check if file exists to preserve manual notes, or just overwrite/append
        # For simplicity, we'll write/overwrite the frontmatter and stats, but try to keep notes if possible?
        # A simpler approach for a bot is to append a log entry to a daily note.
        # But here we act as a structured logger.
        
        metadata = {
            "type": "daily_summary",
            "date": date_str,
            "pnl": pnl,
            "trade_count": trade_count
        }
        
        content = self._format_frontmatter(metadata)
        content += f"# Daily Summary: {date_str}\n\n"
        content += f"**PnL:** ${pnl:.2f}\n"
        content += f"**Trades Executed:** {trade_count}\n\n"
        content += "## Logs\n"

        if os.path.exists(filepath):
             # Just append if it exists, or maybe we want to update the metadata? 
             # Updating metadata in a flat file is tricky without parsing.
             # Let's just overwrite for this "Version 1" implementation.
             pass

        with open(filepath, "w") as f:
            f.write(content)
            
        print(f"Updated daily summary at {filepath}")
        return filepath
