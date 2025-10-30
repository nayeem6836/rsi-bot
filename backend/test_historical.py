"""
Test bot with 1 MONTH of historical data.
"""
import asyncio
import httpx
import logging
import time

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

BASE_URL = "http://127.0.0.1:8000"

async def test_historical():
    """Run bot on 1 month of historical data."""
    logger.info("=" * 80)
    logger.info("HISTORICAL BACKTEST (1 MONTH)")
    logger.info("=" * 80)
    
    async with httpx.AsyncClient(timeout=3600.0) as client:  # 1 hour timeout
        # Reset
        logger.info("\n1. Resetting system...")
        await client.post(f"{BASE_URL}/reset")
        await asyncio.sleep(2)
        
        # Start
        logger.info("\n2. Starting historical backtest...")
        logger.info("   Dataset: 1 month (~1,500-1,800 candles)")
        logger.info("   Speed: 10x (5 seconds per candle)")
        logger.info("   Estimated time: 15-20 minutes\n")
        
        start_time = time.time()
        await client.post(f"{BASE_URL}/start")
        
        # Monitor
        logger.info("3. Monitoring backtest progress...\n")
        logger.info(f"{'Time':>8s} | {'Price':>10s} | {'RSI':>6s} | {'Pos':>4s} | {'PnL':>12s} | {'Notes':>30s}")
        logger.info("-" * 90)
        
        previous_rsi = None
        check_count = 0
        max_checks = 300  # 25 minutes max (5 sec intervals)
        
        for i in range(max_checks):
            await asyncio.sleep(5)
            
            try:
                response = await client.get(f"{BASE_URL}/status", timeout=5.0)
                status = response.json()
                
                if not status['running']:
                    logger.info("Bot stopped (data replay complete)")
                    break
                
                check_count += 1
                
                # Show progress every 5 checks (25 seconds)
                if i % 5 == 0:
                    duration = time.time() - start_time
                    duration_str = f"{duration/60:.1f}m"
                    
                    price_str = f"₹{status['last_price']:.2f}" if status['last_price'] else "N/A"
                    rsi_str = f"{status['last_rsi']:.1f}" if status['last_rsi'] else "N/A"
                    pos_count = len(status['open_positions'])
                    pnl_str = f"₹{status['daily_pnl']:.2f}"
                    
                    # Add contextual notes
                    notes = ""
                    if status['last_rsi']:
                        rsi = status['last_rsi']
                        if rsi < 30:
                            notes = "Oversold zone"
                        elif rsi > 70:
                            notes = "Overbought zone"
                        elif 45 <= rsi <= 55:
                            notes = "Neutral zone"
                        
                        # Alert on significant RSI changes
                        if previous_rsi:
                            rsi_change = abs(rsi - previous_rsi)
                            if rsi_change > 15:
                                notes = f"Big RSI move: {previous_rsi:.1f}→{rsi:.1f}"
                    
                    if status['daily_loss_triggered']:
                        notes = "⚠️  DAILY LOSS CAP HIT"
                    
                    logger.info(f"{duration_str:>8s} | {price_str:>10s} | {rsi_str:>6s} | {pos_count:>4d} | {pnl_str:>12s} | {notes:>30s}")
                
                previous_rsi = status['last_rsi']
                
            except Exception as e:
                logger.warning(f"Status check failed: {e}")
        
        # Stop
        logger.info("\n" + "-" * 90)
        logger.info("4. Stopping bot...")
        await client.post(f"{BASE_URL}/stop")
        await asyncio.sleep(2)
        
        # Get final results
        logger.info("\n5. Fetching results...")
        response = await client.get(f"{BASE_URL}/status")
        status = response.json()
        
        response = await client.get(f"{BASE_URL}/trades?limit=2000")
        trades = response.json()
        
        duration = time.time() - start_time
        
        # Comprehensive Analysis
        logger.info("\n" + "=" * 80)
        logger.info("BACKTEST RESULTS - 1 MONTH")
        logger.info("=" * 80)
        
        # Overall metrics
        logger.info(f"\n📊 OVERALL METRICS")
        logger.info(f"Test Duration: {duration/60:.1f} minutes")
        logger.info(f"Total Trades: {len(trades)}")
        logger.info(f"Final PnL: ₹{status['daily_pnl']:.2f}")
        logger.info(f"Open Positions: {len(status['open_positions'])}")
        logger.info(f"Daily Loss Triggered: {'YES ⚠️' if status['daily_loss_triggered'] else 'NO ✅'}")
        
        # Trade breakdown
        entries = [t for t in trades if t['event_type'] == 'ENTRY']
        exits = [t for t in trades if t['event_type'] == 'EXIT']
        
        logger.info(f"\n📈 TRADE BREAKDOWN")
        logger.info(f"  Entries: {len(entries)}")
        logger.info(f"  Exits: {len(exits)}")
        logger.info(f"  Incomplete: {len(entries) - len(exits)}")
        
        # CE vs PE
        ce_trades = [t for t in trades if 'CE' in t['symbol']]
        pe_trades = [t for t in trades if 'PE' in t['symbol']]
        
        logger.info(f"\n📊 BY TYPE")
        logger.info(f"  CE (Call) Trades: {len(ce_trades)}")
        logger.info(f"  PE (Put) Trades: {len(pe_trades)}")
        
        # Entry/Exit analysis
        if exits:
            exit_reasons = {}
            for t in exits:
                reason = t['reason']
                exit_reasons[reason] = exit_reasons.get(reason, 0) + 1
            
            logger.info(f"\n🚪 EXIT REASONS")
            for reason, count in sorted(exit_reasons.items(), key=lambda x: x[1], reverse=True):
                logger.info(f"  {reason}: {count}")
        
        # RSI analysis
        entry_rsis = [t['rsi'] for t in entries if t['rsi']]
        exit_rsis = [t['rsi'] for t in exits if t['rsi']]
        
        if entry_rsis:
            logger.info(f"\n📉 RSI STATISTICS")
            logger.info(f"  Entry RSI Range: {min(entry_rsis):.1f} - {max(entry_rsis):.1f}")
            logger.info(f"  Avg Entry RSI: {sum(entry_rsis)/len(entry_rsis):.1f}")
        
        if exit_rsis:
            logger.info(f"  Exit RSI Range: {min(exit_rsis):.1f} - {max(exit_rsis):.1f}")
            logger.info(f"  Avg Exit RSI: {sum(exit_rsis)/len(exit_rsis):.1f}")
        
        # Sample trades
        if trades:
            logger.info(f"\n📝 SAMPLE TRADES (First 5 & Last 5)")
            logger.info(f"{'Type':>6s} | {'Symbol':>20s} | {'Side':>4s} | {'Lots':>4s} | {'Price':>8s} | {'RSI':>6s} | {'Reason':>20s}")
            logger.info("-" * 80)
            
            # First 5
            for trade in trades[-5:]:
                rsi_str = f"{trade['rsi']:.1f}" if trade['rsi'] else "N/A"
                logger.info(f"{trade['event_type']:>6s} | {trade['symbol']:>20s} | {trade['side']:>4s} | "
                          f"{trade['lots']:>4d} | {trade['price']:>8.2f} | {rsi_str:>6s} | {trade['reason']:>20s}")
            
            logger.info("...")
            
            # Last 5
            for trade in trades[:5]:
                rsi_str = f"{trade['rsi']:.1f}" if trade['rsi'] else "N/A"
                logger.info(f"{trade['event_type']:>6s} | {trade['symbol']:>20s} | {trade['side']:>4s} | "
                          f"{trade['lots']:>4d} | {trade['price']:>8.2f} | {rsi_str:>6s} | {trade['reason']:>20s}")
        
        logger.info("=" * 80)
        
        # Verdict
        logger.info(f"\n💡 VERDICT")
        if status['daily_pnl'] > 1000:
            logger.info("✅ HIGHLY PROFITABLE - Strategy performed very well!")
        elif status['daily_pnl'] > 0:
            logger.info("✅ PROFITABLE - Strategy made money")
        elif status['daily_pnl'] > -1000:
            logger.info("⚠️  SMALL LOSS - Strategy needs tuning")
        else:
            logger.info("❌ SIGNIFICANT LOSS - Strategy needs major revision")
        
        logger.info(f"\n⚠️  DISCLAIMER:")
        logger.info(f"  - Past performance doesn't guarantee future results")
        logger.info(f"  - Always test with small amounts first")
        logger.info(f"  - Markets can behave differently in real-time")
        
        logger.info("=" * 80 + "\n")

if __name__ == "__main__":
    asyncio.run(test_historical())