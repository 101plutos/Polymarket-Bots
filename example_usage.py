from src.obsidian_logger import ObsidianLogger
import random
import datetime

def simulate_activity():
    logger = ObsidianLogger()
    
    # 1. Register Bots
    bots = ["ArbitrageBot_Alpha", "MarketMaker_Beta", "TrendFollower_Gamma"]
    for bot in bots:
        logger.register_bot(
            bot_name=bot,
            strategy="Standard Deviation Reversion" if "Alpha" in bot else "Liquidity Provision",
            config={"risk_level": "medium", "max_position": 1000}
        )

    # 2. Simulate Trades for today
    trades_today = 5
    total_pnl = 0.0
    
    for i in range(trades_today):
        bot = random.choice(bots)
        side = random.choice(["buy", "sell"])
        price = random.uniform(0.10, 0.90)
        amount = random.randint(10, 500)
        trade_id = f"TRD-{random.randint(1000, 9999)}"
        
        logger.log_trade(
            trade_id=trade_id,
            bot_name=bot,
            market="Will Trump win 2024?",
            side=side,
            amount=amount,
            price=price,
            tags=["simulation", "polymarket"]
        )
        
        # Simplified PnL calculation simulation
        pnl_impact = (random.random() - 0.45) * amount * 0.1 # Slight edge
        total_pnl += pnl_impact

    # 3. Update Daily Summary
    logger.update_daily_summary(
        date=datetime.date.today(),
        pnl=total_pnl,
        trade_count=trades_today
    )

if __name__ == "__main__":
    simulate_activity()
