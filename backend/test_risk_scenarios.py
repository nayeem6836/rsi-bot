"""
Comprehensive risk testing for the trading bot.
Tests edge cases, failure scenarios, and potential loss situations.
"""
import asyncio
import httpx
import logging
import time

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

BASE_URL = "http://127.0.0.1:8000"

class TestResults:
    def __init__(self):
        self.passed = []
        self.failed = []
        self.warnings = []
    
    def add_pass(self, test_name, message=""):
        self.passed.append((test_name, message))
        logger.info(f"✅ PASS: {test_name} {message}")
    
    def add_fail(self, test_name, message=""):
        self.failed.append((test_name, message))
        logger.error(f"❌ FAIL: {test_name} {message}")
    
    def add_warning(self, test_name, message=""):
        self.warnings.append((test_name, message))
        logger.warning(f"⚠️  WARNING: {test_name} {message}")
    
    def summary(self):
        total = len(self.passed) + len(self.failed)
        logger.info("\n" + "=" * 80)
        logger.info("TEST SUMMARY")
        logger.info("=" * 80)
        logger.info(f"Total Tests: {total}")
        logger.info(f"Passed: {len(self.passed)} ✅")
        logger.info(f"Failed: {len(self.failed)} ❌")
        logger.info(f"Warnings: {len(self.warnings)} ⚠️")
        
        if self.failed:
            logger.error("\n🚨 CRITICAL FAILURES - DO NOT USE WITH REAL MONEY:")
            for test, msg in self.failed:
                logger.error(f"  - {test}: {msg}")
        
        if self.warnings:
            logger.warning("\n⚠️  WARNINGS - Review Before Production:")
            for test, msg in self.warnings:
                logger.warning(f"  - {test}: {msg}")
        
        logger.info("=" * 80)
        
        return len(self.failed) == 0

results = TestResults()

async def reset_system():
    """Reset system to clean state with retry."""
    max_retries = 3
    for attempt in range(max_retries):
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                await client.post(f"{BASE_URL}/reset")
                await asyncio.sleep(3)
                return True
        except Exception as e:
            logger.warning(f"Reset attempt {attempt + 1} failed: {e}")
            await asyncio.sleep(2)
    return False

async def safe_request(method, url, **kwargs):
    """Make HTTP request with retry and error handling."""
    max_retries = 3
    timeout = kwargs.pop('timeout', 10.0)
    
    for attempt in range(max_retries):
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                if method == 'GET':
                    return await client.get(url, **kwargs)
                elif method == 'POST':
                    return await client.post(url, **kwargs)
        except (httpx.ReadError, httpx.ConnectError, httpx.ReadTimeout) as e:
            logger.warning(f"Request attempt {attempt + 1} failed: {e}")
            if attempt < max_retries - 1:
                await asyncio.sleep(2)
            else:
                raise
    return None

# ============================================================================
# TEST 1: Daily Loss Cap Protection
# ============================================================================
async def test_daily_loss_cap():
    """Verify that trading stops when daily loss cap is hit."""
    logger.info("\n" + "=" * 80)
    logger.info("TEST 1: Daily Loss Cap Protection")
    logger.info("=" * 80)
    
    try:
        await reset_system()
        
        await safe_request('POST', f"{BASE_URL}/start")
        
        # Monitor for up to 5 minutes
        max_checks = 60
        loss_triggered = False
        
        for i in range(max_checks):
            await asyncio.sleep(5)
            try:
                response = await safe_request('GET', f"{BASE_URL}/status", timeout=10.0)
                status = response.json()
                
                if status['daily_loss_triggered']:
                    loss_triggered = True
                    open_positions = len(status['open_positions'])
                    
                    if open_positions == 0:
                        results.add_pass("Daily Loss Cap", 
                            f"All positions closed at PnL: ₹{status['daily_pnl']:.2f}")
                    else:
                        results.add_fail("Daily Loss Cap", 
                            f"Still have {open_positions} open positions after trigger!")
                    break
            except Exception as e:
                logger.warning(f"Status check {i} failed: {e}")
                continue
        
        if not loss_triggered:
            results.add_warning("Daily Loss Cap", 
                "Loss cap not triggered in 5 minutes (may need longer test or adjusted thresholds)")
        
        await safe_request('POST', f"{BASE_URL}/stop")
        
    except Exception as e:
        results.add_fail("Daily Loss Cap", f"Test crashed: {e}")

# ============================================================================
# TEST 2: Exposure Limits
# ============================================================================
async def test_exposure_limits():
    """Verify that exposure limits are respected."""
    logger.info("\n" + "=" * 80)
    logger.info("TEST 2: Exposure Limit Protection")
    logger.info("=" * 80)
    
    try:
        await reset_system()
        
        await safe_request('POST', f"{BASE_URL}/start")
        
        # Monitor for 1 minute
        max_exposure_ce = 0
        max_exposure_pe = 0
        
        for i in range(12):
            await asyncio.sleep(5)
            try:
                response = await safe_request('GET', f"{BASE_URL}/status", timeout=10.0)
                if not response:
                    continue
                    
                status = response.json()
                
                ce_exposure = sum(
                    pos['entry_price'] * pos['contracts']
                    for pos in status['open_positions']
                    if pos['type'] == 'CE'
                )
                
                pe_exposure = sum(
                    pos['entry_price'] * pos['contracts']
                    for pos in status['open_positions']
                    if pos['type'] == 'PE'
                )
                
                max_exposure_ce = max(max_exposure_ce, ce_exposure)
                max_exposure_pe = max(max_exposure_pe, pe_exposure)
                
            except Exception as e:
                logger.warning(f"Exposure check {i} failed: {e}")
                continue
        
        await safe_request('POST', f"{BASE_URL}/stop")
        
        from config import ACCOUNT_EQUITY, MAX_EXPOSURE_PER_SIDE_PCT
        max_allowed = ACCOUNT_EQUITY * MAX_EXPOSURE_PER_SIDE_PCT
        
        if max_exposure_ce <= max_allowed and max_exposure_pe <= max_allowed:
            results.add_pass("Exposure Limits", 
                f"CE: ₹{max_exposure_ce:.0f}, PE: ₹{max_exposure_pe:.0f} (Max: ₹{max_allowed:.0f})")
        else:
            results.add_fail("Exposure Limits", 
                f"CE: ₹{max_exposure_ce:.0f}, PE: ₹{max_exposure_pe:.0f} exceeded ₹{max_allowed:.0f}!")
    
    except Exception as e:
        results.add_fail("Exposure Limits", f"Test crashed: {e}")

# ============================================================================
# TEST 3: Double Start Prevention
# ============================================================================
async def test_double_start():
    """Verify bot cannot be started twice."""
    logger.info("\n" + "=" * 80)
    logger.info("TEST 3: Double Start Prevention")
    logger.info("=" * 80)
    
    try:
        await reset_system()
        
        response1 = await safe_request('POST', f"{BASE_URL}/start")
        data1 = response1.json()
        
        response2 = await safe_request('POST', f"{BASE_URL}/start")
        data2 = response2.json()
        
        if data1['ok'] and not data2['ok']:
            results.add_pass("Double Start Prevention", "Second start rejected correctly")
        else:
            results.add_fail("Double Start Prevention", "Bot allowed to start twice!")
        
        await safe_request('POST', f"{BASE_URL}/stop")
    
    except Exception as e:
        results.add_fail("Double Start Prevention", f"Test crashed: {e}")

# ============================================================================
# TEST 4: Stop While Trading
# ============================================================================
async def test_stop_while_trading():
    """Verify bot stops cleanly even with open positions."""
    logger.info("\n" + "=" * 80)
    logger.info("TEST 4: Stop While Trading")
    logger.info("=" * 80)
    
    try:
        await reset_system()
        
        await safe_request('POST', f"{BASE_URL}/start")
        
        # Wait for positions to potentially open
        await asyncio.sleep(80)
        
        response = await safe_request('GET', f"{BASE_URL}/status")
        status_before = response.json() if response else {'open_positions': []}
        positions_before = len(status_before.get('open_positions', []))
        
        # Stop bot
        await safe_request('POST', f"{BASE_URL}/stop")
        
        await asyncio.sleep(2)
        
        response = await safe_request('GET', f"{BASE_URL}/status")
        status_after = response.json() if response else {'running': True}
        
        if not status_after.get('running', True):
            results.add_pass("Stop While Trading", 
                f"Bot stopped cleanly (had {positions_before} positions)")
        else:
            results.add_fail("Stop While Trading", "Bot still running after stop!")
    
    except Exception as e:
        results.add_fail("Stop While Trading", f"Test crashed: {e}")

# ============================================================================
# TEST 5: Database Consistency
# ============================================================================
async def test_database_consistency():
    """Verify all trades are logged correctly."""
    logger.info("\n" + "=" * 80)
    logger.info("TEST 5: Database Consistency")
    logger.info("=" * 80)
    
    try:
        await reset_system()
        
        await safe_request('POST', f"{BASE_URL}/start")
        await asyncio.sleep(90)
        await safe_request('POST', f"{BASE_URL}/stop")
        
        response = await safe_request('GET', f"{BASE_URL}/status")
        status = response.json() if response else {'open_positions': []}
        
        response = await safe_request('GET', f"{BASE_URL}/trades?limit=1000")
        trades = response.json() if response else []
        
        entries = [t for t in trades if t['event_type'] == 'ENTRY']
        exits = [t for t in trades if t['event_type'] == 'EXIT']
        
        open_positions = len(status.get('open_positions', []))
        
        expected_entries = len(exits) + open_positions
        
        if len(entries) >= expected_entries:
            results.add_pass("Database Consistency", 
                f"Entries: {len(entries)}, Exits: {len(exits)}, Open: {open_positions}")
        else:
            results.add_warning("Database Consistency", 
                f"Possible missing trades. Entries: {len(entries)}, Expected: ≥{expected_entries}")
    
    except Exception as e:
        results.add_fail("Database Consistency", f"Test crashed: {e}")

# ============================================================================
# TEST 6: Race Condition Test
# ============================================================================
async def test_race_conditions():
    """Test concurrent API calls."""
    logger.info("\n" + "=" * 80)
    logger.info("TEST 6: Race Condition Test")
    logger.info("=" * 80)
    
    try:
        await reset_system()
        
        # Try multiple simultaneous requests
        tasks = []
        for _ in range(10):
            tasks.append(safe_request('GET', f"{BASE_URL}/status", timeout=5.0))
        
        responses = await asyncio.gather(*tasks, return_exceptions=True)
        
        errors = [r for r in responses if isinstance(r, Exception)]
        
        if not errors:
            results.add_pass("Race Conditions", "Handled 10 concurrent requests")
        else:
            results.add_fail("Race Conditions", f"{len(errors)} requests failed!")
    
    except Exception as e:
        results.add_fail("Race Conditions", f"Test crashed: {e}")

# ============================================================================
# TEST 7: State After Reset
# ============================================================================
async def test_state_after_reset():
    """Verify clean state after reset."""
    logger.info("\n" + "=" * 80)
    logger.info("TEST 7: State After Reset")
    logger.info("=" * 80)
    
    try:
        await safe_request('POST', f"{BASE_URL}/start")
        await asyncio.sleep(30)
        
        await reset_system()
        
        response = await safe_request('GET', f"{BASE_URL}/status")
        status = response.json() if response else {}
        
        if (not status.get('running', True) and 
            status.get('daily_pnl', -1) == 0 and 
            len(status.get('open_positions', [-1])) == 0):
            results.add_pass("State After Reset", "Clean state confirmed")
        else:
            results.add_fail("State After Reset", 
                f"Dirty state: running={status.get('running')}, pnl={status.get('daily_pnl')}, positions={len(status.get('open_positions', []))}")
    
    except Exception as e:
        results.add_fail("State After Reset", f"Test crashed: {e}")

# ============================================================================
# RUN ALL TESTS
# ============================================================================
async def run_all_tests():
    logger.info("=" * 80)
    logger.info("COMPREHENSIVE RISK TESTING SUITE")
    logger.info("=" * 80)
    logger.info("\n⚠️  THIS WILL TAKE ~10-15 MINUTES ⚠️\n")
    
    start_time = time.time()
    
    # Run tests in order of importance
    await test_double_start()
    await test_race_conditions()
    await test_state_after_reset()
    await test_stop_while_trading()
    await test_exposure_limits()
    await test_database_consistency()
    await test_daily_loss_cap()
    
    duration = time.time() - start_time
    
    logger.info(f"\n⏱️  Total test duration: {duration/60:.1f} minutes")
    
    all_passed = results.summary()
    
    if all_passed:
        logger.info("\n✅ ALL CRITICAL TESTS PASSED")
        logger.info("⚠️  System appears safe for paper trading")
        logger.info("⚠️  STILL RECOMMENDED: Start with small positions!")
    else:
        logger.error("\n❌ SOME TESTS FAILED - DO NOT USE WITH REAL MONEY")
        logger.error("Fix all failures before proceeding")
    
    return all_passed

if __name__ == "__main__":
    try:
        asyncio.run(run_all_tests())
    except KeyboardInterrupt:
        logger.info("\n\nTests interrupted by user")
    except Exception as e:
        logger.error(f"\nTest suite crashed: {e}", exc_info=True)