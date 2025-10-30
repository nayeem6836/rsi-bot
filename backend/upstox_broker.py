# upstox_broker.py - Upstox Sandbox broker adapter
import asyncio
import time
import logging
from typing import Dict, Any, Optional, List
import httpx
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)

class UpstoxBroker:
    """
    Upstox Sandbox Broker Integration
    Documentation: https://upstox.com/developer/api-documentation
    """
    
    def __init__(self, api_key: str, api_secret: str, access_token: str = None):
        self.api_key = api_key
        self.api_secret = api_secret
        self.access_token = access_token
        
        # Upstox Sandbox URLs
        self.base_url = "https://api-v2.upstox.com"
        self.login_url = "https://api-v2.upstox.com/login/authorization/dialog"
        
        self.positions = {}
        self.orders = {}
        self.prices_cache = {}
        self.last_price_update = {}
        
        self.client = httpx.AsyncClient(timeout=30.0)
        logger.info("UpstoxBroker initialized")
    
    def _get_headers(self) -> Dict[str, str]:
        """Get authorization headers for API requests."""
        return {
            "Accept": "application/json",
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json"
        }
    
    async def set_access_token(self, access_token: str):
        """Set access token after OAuth flow."""
        self.access_token = access_token
        logger.info("Access token updated")
    
    async def get_profile(self) -> Dict[str, Any]:
        """
        Get user profile to verify authentication.
        Endpoint: GET /user/profile
        """
        try:
            url = f"{self.base_url}/user/profile"
            response = await self.client.get(url, headers=self._get_headers())
            response.raise_for_status()
            data = response.json()
            logger.info(f"Profile fetched: {data.get('data', {}).get('user_name', 'Unknown')}")
            return data
        except Exception as e:
            logger.error(f"Error fetching profile: {e}")
            raise
    
    async def get_funds(self) -> Dict[str, Any]:
        """
        Get available funds and margin.
        Endpoint: GET /user/get-funds-and-margin
        """
        try:
            url = f"{self.base_url}/user/get-funds-and-margin"
            response = await self.client.get(url, headers=self._get_headers())
            response.raise_for_status()
            data = response.json()
            logger.info(f"Funds: {data}")
            return data
        except Exception as e:
            logger.error(f"Error fetching funds: {e}")
            return {"status": "error", "message": str(e)}
    
    def _build_instrument_key(self, symbol: str, strike: int, option_type: str, expiry: str) -> str:
        """
        Build Upstox instrument key for options.
        Format: NSE_FO|{symbol}{expiry}{strike}{CE/PE}
        Example: NSE_FO|NIFTY24JAN25000CE
        
        Args:
            symbol: NIFTY, BANKNIFTY, etc.
            strike: Strike price (e.g., 25000)
            option_type: CE or PE
            expiry: Expiry date in format DDMMMYY (e.g., 24JAN)
        """
        return f"NSE_FO|{symbol}{expiry}{strike}{option_type}"
    
    async def search_instruments(self, query: str) -> List[Dict[str, Any]]:
        """
        Search for instruments.
        Endpoint: GET /market-quote/search
        """
        try:
            url = f"{self.base_url}/market-quote/search"
            params = {"q": query}
            response = await self.client.get(url, headers=self._get_headers(), params=params)
            response.raise_for_status()
            data = response.json()
            return data.get("data", [])
        except Exception as e:
            logger.error(f"Error searching instruments: {e}")
            return []
    
    async def get_market_quote(self, instrument_key: str) -> Dict[str, Any]:
        """
        Get market quote for an instrument.
        Endpoint: GET /market-quote/quotes
        """
        try:
            url = f"{self.base_url}/market-quote/quotes"
            params = {"instrument_key": instrument_key}
            response = await self.client.get(url, headers=self._get_headers(), params=params)
            response.raise_for_status()
            data = response.json()
            
            # Cache the price
            if data.get("status") == "success" and data.get("data"):
                quote_data = data["data"].get(instrument_key, {})
                ltp = quote_data.get("last_price", 0)
                self.prices_cache[instrument_key] = ltp
                self.last_price_update[instrument_key] = time.time()
            
            return data
        except Exception as e:
            logger.error(f"Error fetching market quote for {instrument_key}: {e}")
            return {"status": "error", "message": str(e)}
    
    async def get_option_price(self, symbol: str) -> float:
        """
        Get current LTP for an option symbol.
        Symbol format: NIFTY_25000_CE or custom format from main.py
        """
        try:
            # Parse symbol (format: NIFTY_{strike}_{CE/PE})
            parts = symbol.split("_")
            if len(parts) != 3:
                logger.warning(f"Invalid symbol format: {symbol}")
                return self.prices_cache.get(symbol, 100.0)
            
            underlying = parts[0]
            strike = parts[1]
            option_type = parts[2]
            
            # Get current/next weekly expiry (you may need to adjust this)
            expiry = self._get_next_expiry()
            
            # Build instrument key
            instrument_key = self._build_instrument_key(underlying, int(strike), option_type, expiry)
            
            # Check cache first (valid for 5 seconds)
            if instrument_key in self.prices_cache:
                last_update = self.last_price_update.get(instrument_key, 0)
                if time.time() - last_update < 5:
                    return self.prices_cache[instrument_key]
            
            # Fetch fresh quote
            quote_data = await self.get_market_quote(instrument_key)
            if quote_data.get("status") == "success":
                price = quote_data.get("data", {}).get(instrument_key, {}).get("last_price", 100.0)
                return price
            
            # Fallback to cached price
            return self.prices_cache.get(instrument_key, 100.0)
            
        except Exception as e:
            logger.error(f"Error getting option price for {symbol}: {e}")
            return 100.0
    
    def _get_next_expiry(self) -> str:
        """
        Get next Thursday expiry in DDMMMYY format.
        For NIFTY weekly options.
        """
        today = datetime.now()
        days_ahead = (3 - today.weekday()) % 7  # 3 = Thursday
        if days_ahead == 0 and today.hour >= 15:  # After market close on Thursday
            days_ahead = 7
        next_thursday = today + timedelta(days=days_ahead)
        return next_thursday.strftime("%d%b").upper()
    
    async def place_buy(self, symbol: str, contracts: int, product: str = "I") -> Dict[str, Any]:
        """
        Place a BUY order for options.
        Endpoint: POST /order/place
        
        Args:
            symbol: Option symbol (NIFTY_25000_CE)
            contracts: Number of contracts (quantity = contracts * lot_size handled by caller)
            product: I (Intraday), D (Delivery), CO (Cover Order), OCO (One Cancels Other)
        """
        try:
            # Parse symbol
            parts = symbol.split("_")
            if len(parts) != 3:
                raise ValueError(f"Invalid symbol format: {symbol}")
            
            underlying = parts[0]
            strike = parts[1]
            option_type = parts[2]
            expiry = self._get_next_expiry()
            
            instrument_key = self._build_instrument_key(underlying, int(strike), option_type, expiry)
            
            # Get current price for logging
            current_price = await self.get_option_price(symbol)
            
            order_data = {
                "quantity": contracts,
                "product": product,
                "validity": "DAY",
                "price": 0,  # 0 for MARKET orders
                "tag": "RSI_BOT",
                "instrument_token": instrument_key,
                "order_type": "MARKET",
                "transaction_type": "BUY",
                "disclosed_quantity": 0,
                "trigger_price": 0,
                "is_amo": False
            }
            
            url = f"{self.base_url}/order/place"
            response = await self.client.post(
                url, 
                headers=self._get_headers(), 
                json=order_data
            )
            response.raise_for_status()
            result = response.json()
            
            if result.get("status") == "success":
                order_id = result.get("data", {}).get("order_id")
                
                # Store position
                pos = {
                    "order_id": order_id,
                    "symbol": symbol,
                    "instrument_key": instrument_key,
                    "side": "BUY",
                    "contracts": contracts,
                    "entry_price": current_price,
                    "status": "OPEN",
                    "entry_time": time.time()
                }
                
                self.positions[order_id] = pos
                self.orders[order_id] = result
                
                logger.info(f"BUY order placed: {symbol} x {contracts} @ {current_price}, Order ID: {order_id}")
                return pos
            else:
                logger.error(f"Order placement failed: {result}")
                raise Exception(f"Order failed: {result.get('message', 'Unknown error')}")
                
        except Exception as e:
            logger.error(f"Error placing buy order: {e}")
            raise
    
    async def close_position(self, order_id: str) -> Optional[Dict[str, Any]]:
        """
        Close an open position by placing a SELL order.
        """
        try:
            pos = self.positions.get(order_id)
            if not pos:
                logger.warning(f"Position {order_id} not found")
                return None
            
            if pos["status"] != "OPEN":
                logger.warning(f"Position {order_id} is not open")
                return None
            
            # Get current price
            current_price = await self.get_option_price(pos["symbol"])
            
            # Place SELL order
            order_data = {
                "quantity": pos["contracts"],
                "product": "I",
                "validity": "DAY",
                "price": 0,
                "tag": "RSI_BOT_EXIT",
                "instrument_token": pos["instrument_key"],
                "order_type": "MARKET",
                "transaction_type": "SELL",
                "disclosed_quantity": 0,
                "trigger_price": 0,
                "is_amo": False
            }
            
            url = f"{self.base_url}/order/place"
            response = await self.client.post(
                url,
                headers=self._get_headers(),
                json=order_data
            )
            response.raise_for_status()
            result = response.json()
            
            if result.get("status") == "success":
                pos["exit_price"] = current_price
                pos["status"] = "CLOSED"
                pos["exit_time"] = time.time()
                pos["exit_order_id"] = result.get("data", {}).get("order_id")
                
                logger.info(f"Position closed: {order_id} @ {current_price}")
                return pos
            else:
                logger.error(f"Exit order failed: {result}")
                return None
                
        except Exception as e:
            logger.error(f"Error closing position {order_id}: {e}")
            return None
    
    async def get_positions(self) -> List[Dict[str, Any]]:
        """
        Get all positions from Upstox.
        Endpoint: GET /portfolio/short-term-positions
        """
        try:
            url = f"{self.base_url}/portfolio/short-term-positions"
            response = await self.client.get(url, headers=self._get_headers())
            response.raise_for_status()
            data = response.json()
            return data.get("data", [])
        except Exception as e:
            logger.error(f"Error fetching positions: {e}")
            return []
    
    async def get_order_history(self, order_id: str = None) -> List[Dict[str, Any]]:
        """
        Get order history.
        Endpoint: GET /order/history or /order/details
        """
        try:
            if order_id:
                url = f"{self.base_url}/order/details"
                params = {"order_id": order_id}
            else:
                url = f"{self.base_url}/order/retrieve-all"
                params = {}
            
            response = await self.client.get(url, headers=self._get_headers(), params=params)
            response.raise_for_status()
            data = response.json()
            return data.get("data", [])
        except Exception as e:
            logger.error(f"Error fetching order history: {e}")
            return []
    
    async def cancel_order(self, order_id: str) -> Dict[str, Any]:
        """
        Cancel a pending order.
        Endpoint: DELETE /order/cancel
        """
        try:
            url = f"{self.base_url}/order/cancel"
            params = {"order_id": order_id}
            response = await self.client.delete(url, headers=self._get_headers(), params=params)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            logger.error(f"Error cancelling order {order_id}: {e}")
            return {"status": "error", "message": str(e)}
    
    async def list_open_positions(self) -> List[Dict[str, Any]]:
        """Return all open positions."""
        return [p for p in self.positions.values() if p["status"] == "OPEN"]
    
    async def close(self):
        """Close HTTP client."""
        await self.client.aclose()
        logger.info("UpstoxBroker client closed")