# test_bot.py - Test script for the trading bot
import asyncio
import httpx
import time
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

BASE_URL = "http://127.0.0.1:8000"

async def test_health():
    """Test health endpoint."""
    async with httpx.AsyncClient() as client:
        response = await client.get(f"{BASE_URL}/health")
        assert response.status_code == 200
        logger.info(f"Health check: {response.json()}")

async def test_start_stop():
    """Test starting and stopping the bot."""
    async with httpx.AsyncClient() as client:
        # Start bot
        response = await client.post(f"{BASE_URL}/start")
        assert response.status_code == 200
        data = response.json()
        assert data["ok"] == True
        logger.info("Bot started successfully")
        
        # Wait for some data
        await asyncio.sleep(10)
        
        # Check status
        response = await client.get(f"{BASE_URL}/status")
        assert response.status_code == 200
        status = response.json()
        logger.info(f"Status: Running={status['running']}, Price={status['last_price']}, RSI={status['last_rsi']}")
        
        # Stop bot
        response = await client.post(f"{BASE_URL}/stop")
        assert response.status_code == 200
        data = response.json()
        assert data["ok"] == True
        logger.info("Bot stopped successfully")

async def test_trades():
    """Test trades endpoint."""
    async with httpx.AsyncClient() as client:
        response = await client.get(f"{BASE_URL}/trades?limit=10")
        assert response.status_code == 200
        trades = response.json()
        logger.info(f"Retrieved {len(trades)} trades")
        for trade in trades[:3]:
            logger.info(f"  {trade['event_type']} {trade['symbol']} @ {trade['price']}")

async def test_full_cycle():
    """Test a complete bot cycle."""
    logger.info("=" * 60)
    logger.info("STARTING FULL CYCLE TEST")
    logger.info("=" * 60)
    
    async with httpx.AsyncClient(timeout=60.0) as client:
        # Reset
        logger.info("\n1. Resetting system...")
        response = await client.post(f"{BASE_URL}/reset")
        assert response.status_code == 200
        
        # Start
        logger.info("\n2. Starting bot...")
        response = await client.post(f"{BASE_URL}/start")
        assert response.status_code == 200
        
        # Monitor for 30 seconds
        logger.info("\n3. Monitoring bot for 30 seconds...")
        for i in range(6):
            await asyncio.sleep(5)
            response = await client.get(f"{BASE_URL}/status")
            status = response.json()
            logger.info(f"   [{i*5}s] Price: {status['last_price']}, RSI: {status['last_rsi']}, "
                       f"Positions: {len(status['open_positions'])}, PnL: {status['daily_pnl']:.2f}")
        
        # Stop
        logger.info("\n4. Stopping bot...")
        response = await client.post(f"{BASE_URL}/stop")
        assert response.status_code == 200
        
        # Final status
        logger.info("\n5. Final status...")
        response = await client.get(f"{BASE_URL}/status")
        status = response.json()
        logger.info(f"   Open Positions: {len(status['open_positions'])}")
        logger.info(f"   Daily PnL: {status['daily_pnl']:.2f}")
        logger.info(f"   Buffer Size: {status['buffer_size']}")
        
        # Get trades
        logger.info("\n6. Recent trades...")
        response = await client.get(f"{BASE_URL}/trades?limit=10")
        trades = response.json()
        logger.info(f"   Total trades: {len(trades)}")
        
        for trade in trades[:5]:
            logger.info(f"   {trade['event_type']:6s} {trade['symbol']:20s} "
                       f"{trade['side']:2s} {trade['lots']}L @ {trade['price']:6.2f} "
                       f"RSI:{trade['rsi']:.1f if trade['rsi'] else 'N/A'} - {trade['reason']}")
    
    logger.info("\n" + "=" * 60)
    logger.info("TEST COMPLETED SUCCESSFULLY")
    logger.info("=" * 60)

async def main():
    """Run all tests."""
    try:
        logger.info("Starting tests...")
        
        # Basic tests
        await test_health()
        await test_start_stop()
        await test_trades()
        
        # Full cycle test
        await test_full_cycle()
        
        logger.info("\n✅ All tests passed!")
        
    except Exception as e:
        logger.error(f"\n❌ Test failed: {e}", exc_info=True)
        raise

if __name__ == "__main__":
    asyncio.run(main())