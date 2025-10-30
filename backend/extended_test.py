import asyncio
import httpx
import logging
import time

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

BASE_URL = "http://127.0.0.1:8000"

async def extended_trading_test():
    """Run bot for 2 minutes to see actual trading."""
    logger.info("=" * 60)
    logger.info("EXTENDED TRADING TEST (2 minutes)")
    logger.info("=" * 60)
    
    async with httpx.AsyncClient(timeout=180.0) as client:
        # Reset
        logger.info("\n1. Resetting system...")
        await client.post(f"{BASE_URL}/reset")
        await asyncio.sleep(2)
        
        # Start bot
        logger.info("2. Starting bot...")
        response = await client.post(f"{BASE_URL}/start")
        logger.info(f"   {response.json()}")
        
        # Monitor for 2 minutes (24 checks, every 5 seconds)
        logger.info("\n3. Monitoring for 120 seconds...\n")
        logger.info(f"{'Time':>6s} | {'Price':>8s} | {'RSI':>6s} | {'Buffer':>7s} | {'Positions':>10s} | {'PnL':>10s}")
        logger.info("-" * 70)
        
        rsi_started = False
        first_trade_seen = False
        
        for i in range(24):
            await asyncio.sleep(5)
            
            try:
                response = await client.get(f"{BASE_URL}/status", timeout=5.0)
                status = response.json()
                
                time_str = f"{(i+1)*5}s"
                price = status['last_price']
                rsi = status['last_rsi']
                buffer_size = status.get('buffer_size', 0)
                positions = len(status['open_positions'])
                pnl = status['daily_pnl']
                buffer_ready = status.get('buffer_ready', False)
                
                price_str = f"{price:.2f}" if price else "N/A"
                rsi_str = f"{rsi:.2f}" if rsi else "N/A"
                buffer_str = f"{buffer_size}/15"
                pos_str = f"{positions}"
                pnl_str = f"₹{pnl:.2f}"
                
                logger.info(f"{time_str:>6s} | {price_str:>8s} | {rsi_str:>6s} | {buffer_str:>7s} | {pos_str:>10s} | {pnl_str:>10s}")
                
                # Highlight when RSI calculation starts
                if rsi and not rsi_started:
                    logger.info("   >>> RSI CALCULATION STARTED! <<<")
                    rsi_started = True
                
                # Highlight first trade
                if positions > 0 and not first_trade_seen:
                    logger.info("   >>> FIRST POSITION OPENED! <<<")
                    first_trade_seen = True
                    
                    # Show position details
                    for pos in status['open_positions']:
                        logger.info(f"       {pos['type']} {pos['lots']} lots @ ₹{pos['entry_price']:.2f} (Entry RSI: {pos['entry_rsi']:.2f})")
                
            except Exception as e:
                logger.warning(f"{time_str:>6s} | Error: {e}")
        
        logger.info("-" * 70)
        
        # Get final trades
        logger.info("\n4. Fetching trade history...")
        response = await client.get(f"{BASE_URL}/trades?limit=50")
        trades = response.json()
        
        if trades:
            logger.info(f"\n   Total Trades: {len(trades)}\n")
            logger.info(f"{'Type':>6s} | {'Symbol':>20s} | {'Side':>4s} | {'Lots':>4s} | {'Price':>8s} | {'RSI':>6s} | {'Reason':>20s}")
            logger.info("-" * 85)
            
            for trade in trades:
                rsi_str = f"{trade['rsi']:.2f}" if trade['rsi'] else "N/A"
                logger.info(f"{trade['event_type']:>6s} | {trade['symbol']:>20s} | {trade['side']:>4s} | "
                          f"{trade['lots']:>4d} | {trade['price']:>8.2f} | "
                          f"{rsi_str:>6s} | {trade['reason']:>20s}")
        else:
            logger.info("   No trades executed (RSI conditions not met)")
        
        # Stop bot
        logger.info("\n5. Stopping bot...")
        await client.post(f"{BASE_URL}/stop")
        
        # Final summary
        response = await client.get(f"{BASE_URL}/status")
        status = response.json()
        
        logger.info("\n" + "=" * 60)
        logger.info("FINAL SUMMARY")
        logger.info("=" * 60)
        logger.info(f"Total Trades Executed: {len(trades)}")
        logger.info(f"Final PnL: ₹{status['daily_pnl']:.2f}")
        logger.info(f"Open Positions: {len(status['open_positions'])}")
        logger.info("=" * 60)

if __name__ == "__main__":
    asyncio.run(extended_trading_test())