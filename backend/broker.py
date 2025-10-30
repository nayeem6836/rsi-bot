# broker.py - mock broker adapter for testing / paper trading
import asyncio
import time
import random
import logging
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)

class MockBroker:
    def __init__(self):
        self.positions = {}
        self.prices = {}
        logger.info("MockBroker initialized")

    async def place_buy(self, symbol: str, contracts: int) -> Dict[str, Any]:
        """Simulate a filled buy order."""
        try:
            if contracts <= 0:
                raise ValueError("Contracts must be positive")
            
            oid = f"MOCK-{int(time.time()*1000)}-{random.randint(100,999)}"
            entry_price = self.prices.get(symbol, round(random.uniform(80, 200), 2))
            
            pos = {
                "order_id": oid,
                "symbol": symbol,
                "side": "BUY",
                "contracts": contracts,
                "entry_price": entry_price,
                "status": "OPEN",
                "entry_time": time.time()
            }
            
            self.positions[oid] = pos
            self.prices.setdefault(symbol, entry_price)
            
            logger.info(f"Buy order placed: {symbol} x {contracts} @ {entry_price}")
            return pos
            
        except Exception as e:
            logger.error(f"Error placing buy order: {e}")
            raise

    async def get_option_price(self, symbol: str) -> float:
        """Return simulated LTP with random walk."""
        try:
            base = self.prices.get(symbol, 100.0)
            base = max(1.0, round(base * (1 + random.uniform(-0.02, 0.02)), 2))
            
            # Occasional larger moves
            if random.random() < 0.01:
                base = max(1.0, round(base * (1 + random.uniform(-0.2, 0.2)), 2))
            
            self.prices[symbol] = base
            await asyncio.sleep(0.01)
            return base
            
        except Exception as e:
            logger.error(f"Error getting option price: {e}")
            return 100.0

    async def close_position(self, order_id: str) -> Optional[Dict[str, Any]]:
        """Close a position and return exit details."""
        try:
            pos = self.positions.get(order_id)
            if not pos:
                logger.warning(f"Position {order_id} not found")
                return None
            
            if pos["status"] != "OPEN":
                logger.warning(f"Position {order_id} is not open")
                return None
            
            current_price = await self.get_option_price(pos["symbol"])
            pos["exit_price"] = current_price
            pos["status"] = "CLOSED"
            pos["exit_time"] = time.time()
            
            logger.info(f"Position closed: {order_id} @ {current_price}")
            return pos
            
        except Exception as e:
            logger.error(f"Error closing position {order_id}: {e}")
            return None

    async def list_open_positions(self):
        """Return all open positions."""
        return [p for p in self.positions.values() if p["status"] == "OPEN"]