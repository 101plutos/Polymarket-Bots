# Polymarket Bot Dashboard

## Active Bots

```dataview
TABLE strategy, status, created_at
FROM "Bots"
WHERE status = "active"
```

## Recent Trades

```dataview
TABLE date, time, bot, market, side, price, amount, value
FROM "Trades"
SORT date DESC, time DESC
LIMIT 20
```

## Daily PnL

```dataview
TABLE pnl as "PnL ($)", trade_count as "Trades"
FROM "Daily_Summaries"
SORT date DESC
```
