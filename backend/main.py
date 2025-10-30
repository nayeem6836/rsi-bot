# main.py - full FastAPI backend with Upstox integration
import asyncio
import uvicorn
from fastapi import FastAPI, BackgroundTasks, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, JSONResponse, RedirectResponse
from collections import deque
import pandas as pd
import json
import time
import logging
from threading import Lock
from urllib.parse import urlencode

# config, persistence, strategy, broker
from config import *
import db
from strategy import compute_rsi, target_total_lots_ce, target_total_lots_pe, should_exit_by_rsi
from broker import MockBroker
from upstox_broker import UpstoxBroker

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

app = FastAPI(title="Nifty RSI Options Bot - Backend (Upstox Integration)")

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ============================================================================
# HISTORICAL MODE CONFIGURATION
# ============================================================================
HISTORICAL_MODE = False
HISTORICAL_SPEED = 1000.0
# ============================================================================

# initialize DB
try:
    db.init_db()
    logger.info("Database initialized successfully")
except Exception as e:
    logger.error(f"Failed to initialize database: {e}")
    raise

# Global state with thread safety
PRICE_BUFFER_SIZE = max(200, RSI_PERIOD * 10)
price_buffer = deque(maxlen=PRICE_BUFFER_SIZE)
state_lock = Lock()
state = {
    "running": False,
    "last_rsi": None,
    "last_price": None,
    "current_ce_strike": None,
    "current_pe_strike": None,
    "open_positions": {},
    "daily_pnl": 0.0,
    "daily_loss_triggered": False,
    "logs": [],
    "upstox_authenticated": False
}

# Initialize broker based on config
if USE_UPSTOX:
    broker = UpstoxBroker(
        api_key=UPSTOX_API_KEY,
        api_secret=UPSTOX_API_SECRET,
        access_token=UPSTOX_ACCESS_TOKEN
    )
    logger.info("Using Upstox Broker")
else:
    broker = MockBroker()
    logger.info("Using Mock Broker")


# helper: convert lots -> contracts
def lots_to_contracts(lots: int) -> int:
    return lots * LOT_SIZE

def calculate_strikes(cmp: float) -> tuple:
    """Calculate CE and PE strike prices dynamically based on CMP."""
    ce_raw = cmp - STRIKE_OFFSET
    pe_raw = cmp + STRIKE_OFFSET
    
    ce_strike = round(ce_raw / STRIKE_ROUND_TO) * STRIKE_ROUND_TO
    pe_strike = round(pe_raw / STRIKE_ROUND_TO) * STRIKE_ROUND_TO
    
    return int(ce_strike), int(pe_strike)

def symbol_for(side: str, strike: int):
    return f"NIFTY_{strike}_{side}"

# ------- Trading helpers -------
async def open_lots(side: str, lots: int, current_rsi: float):
    """Place buy orders for `lots` and register positions."""
    if lots <= 0:
        return []

    try:
        with state_lock:
            strike = state["current_ce_strike"] if side == "CE" else state["current_pe_strike"]
        
        if strike is None:
            strike = DEFAULT_STRIKE_CE if side == "CE" else DEFAULT_STRIKE_PE
            logger.warning(f"Using fallback strike {strike} for {side}")
            with state_lock:
                state["logs"].append({
                    "when": time.time(), 
                    "action": "STRIKE_FALLBACK", 
                    "side": side, 
                    "strike": strike,
                    "reason": "No CMP available yet"
                })
        
        symbol = symbol_for(side, strike)
        contracts = lots_to_contracts(lots)
        
        pos = await broker.place_buy(symbol, contracts)
        
        position = {
            "order_id": pos["order_id"],
            "symbol": symbol,
            "type": side,
            "strike": strike,
            "lots": lots,
            "contracts": contracts,
            "entry_price": pos["entry_price"],
            "entry_rsi": current_rsi,
            "status": "OPEN",
            "entry_time": pos["entry_time"],
            "entry_cmp": state["last_price"]
        }
        
        with state_lock:
            state["open_positions"][position["order_id"]] = position
            state["logs"].append({
                "when": time.time(), 
                "action": "ENTRY", 
                "pos": position,
                "cmp": state["last_price"],
                "ce_strike": state["current_ce_strike"],
                "pe_strike": state["current_pe_strike"]
            })
        
        db.write_trade("ENTRY", symbol, side, lots, contracts, 
                      position["entry_price"], current_rsi, "STACK_ENTRY")
        
        logger.info(f"Opened {lots} lots of {side} at strike {strike}, price {position['entry_price']:.2f}, RSI {current_rsi:.2f}")
        return position
        
    except Exception as e:
        logger.error(f"Error opening lots: {e}")
        with state_lock:
            state["logs"].append({
                "when": time.time(),
                "action": "ERROR",
                "message": f"Failed to open {side} position: {str(e)}"
            })
        return None

async def close_position(order_id: str, reason: str, profit_pct: float = None):
    """Close a position and update PnL."""
    try:
        with state_lock:
            pos = state["open_positions"].get(order_id)
            if not pos or pos["status"] != "OPEN":
                return None
        
        closed = await broker.close_position(order_id)
        if not closed:
            return None
        
        with state_lock:
            pos["status"] = "CLOSED"
            pos["exit_price"] = closed.get("exit_price")
            pos["exit_time"] = closed.get("exit_time")
            pos["exit_reason"] = reason
            pos["exit_cmp"] = state["last_price"]

            pnl_value = (pos["exit_price"] - pos["entry_price"]) * pos["contracts"]
            state["daily_pnl"] += pnl_value
            
            if profit_pct is not None:
                pos["profit_pct"] = profit_pct

            state["logs"].append({
                "when": time.time(), 
                "action": "EXIT", 
                "pos": pos, 
                "pnl_value": pnl_value, 
                "profit_pct": profit_pct,
                "reason": reason,
                "cmp": state["last_price"]
            })

        db.write_trade("EXIT", pos["symbol"], pos["type"], pos["lots"], 
                      pos["contracts"], pos["exit_price"], state["last_rsi"], reason)
        
        profit_str = f", Profit: {profit_pct:.2f}%" if profit_pct else ""
        logger.info(f"Closed position {order_id}, Strike: {pos['strike']}, PnL: {pnl_value:.2f}{profit_str}, Reason: {reason}")
        return pos
        
    except Exception as e:
        logger.error(f"Error closing position {order_id}: {e}")
        return None

def current_lots_for_side(side: str) -> int:
    """Calculate current open lots for a side."""
    with state_lock:
        total = sum(p["lots"] for p in state["open_positions"].values() 
                   if p["status"] == "OPEN" and p["type"] == side)
    return total

async def check_exposure_allowed(side: str, lots_to_add: int) -> bool:
    """Check if additional exposure is within limits."""
    try:
        with state_lock:
            exposure_value = sum(
                p["entry_price"] * p["contracts"] 
                for p in state["open_positions"].values()
                if p["status"] == "OPEN" and p["type"] == side
            )
            
            strike = state["current_ce_strike"] if side == "CE" else state["current_pe_strike"]
        
        if strike is None:
            strike = DEFAULT_STRIKE_CE if side == "CE" else DEFAULT_STRIKE_PE
        
        symbol = symbol_for(side, strike)
        
        # Get estimated premium
        if USE_UPSTOX:
            est_premium = await broker.get_option_price(symbol)
        else:
            est_premium = broker.prices.get(symbol, 100.0)
            
        additional_value = lots_to_add * LOT_SIZE * est_premium
        projected = exposure_value + additional_value
        
        allowed = (projected / ACCOUNT_EQUITY) <= MAX_EXPOSURE_PER_SIDE_PCT
        
        if not allowed:
            logger.warning(f"{side} exposure limit would be exceeded: {projected/ACCOUNT_EQUITY:.2%} > {MAX_EXPOSURE_PER_SIDE_PCT:.2%}")
        
        return allowed
        
    except Exception as e:
        logger.error(f"Error checking exposure: {e}")
        return False

async def check_profit_targets():
    """Check if any open positions have reached the 10% profit target."""
    positions_to_close = []
    
    try:
        with state_lock:
            open_positions = [(oid, dict(pos)) for oid, pos in state["open_positions"].items() 
                            if pos["status"] == "OPEN"]
        
        for order_id, pos in open_positions:
            try:
                current_price = await broker.get_option_price(pos["symbol"])
                profit_pct = ((current_price - pos["entry_price"]) / pos["entry_price"]) * 100
                
                if profit_pct >= (PROFIT_TARGET_PCT * 100):
                    positions_to_close.append((order_id, profit_pct))
                    logger.info(f"Profit target reached for {order_id}: {profit_pct:.2f}%")
                    
            except Exception as e:
                logger.error(f"Error checking profit for position {order_id}: {e}")
                continue
        
        return positions_to_close
        
    except Exception as e:
        logger.error(f"Error in check_profit_targets: {e}")
        return []

async def check_and_exit_all(current_rsi: float):
    """Check exit conditions and close positions if needed."""
    try:
        # 1. Check profit targets first
        profit_exits = await check_profit_targets()
        for order_id, profit_pct in profit_exits:
            await close_position(order_id, "PROFIT_TARGET_10PCT", profit_pct=profit_pct)
        
        # 2. Check daily cap
        with state_lock:
            daily_pnl = state["daily_pnl"]
            
        if daily_pnl <= -MAX_DAILY_LOSS_PCT * ACCOUNT_EQUITY:
            with state_lock:
                state["daily_loss_triggered"] = True
                state["logs"].append({
                    "when": time.time(), 
                    "action": "DAILY_CAP_TRIGGER", 
                    "daily_pnl": daily_pnl
                })
                open_ids = [oid for oid, p in list(state["open_positions"].items()) 
                           if p["status"] == "OPEN"]
            
            logger.warning(f"Daily loss cap triggered: ₹{daily_pnl:.2f}")
            for oid in open_ids:
                await close_position(oid, "DAILY_CAP")
            return

        # 3. Check RSI-based exits
        to_close = []
        with state_lock:
            for oid, pos in list(state["open_positions"].items()):
                if pos["status"] == "OPEN" and should_exit_by_rsi(pos["type"], current_rsi):
                    to_close.append((oid, pos["type"]))
        
        if to_close:
            sides_to_exit = set(side for _, side in to_close)
            logger.info(f"RSI exit triggered for sides: {sides_to_exit}, RSI: {current_rsi:.2f}")
        
        for _, side in to_close:
            with state_lock:
                positions_to_close = [
                    oid for oid, pos in list(state["open_positions"].items())
                    if pos["status"] == "OPEN" and pos["type"] == side
                ]
            
            for oid in positions_to_close:
                await close_position(oid, "RSI_EXIT")
                
    except Exception as e:
        logger.error(f"Error in check_and_exit_all: {e}")

# background bot loop
bot_task = None

async def simulated_5min_feed(callback, start_price: float = SIMULATED_START_PRICE):
    """Simulate 5-min candles."""
    import random
    price = start_price
    
    while True:
        with state_lock:
            if not state["running"]:
                break
        
        try:
            price += random.uniform(-30, 30)
            price = max(price, 100)
            await callback(round(price, 2))
            await asyncio.sleep(SIMULATED_5MIN_SECONDS)
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.error(f"Error in simulated feed: {e}")
            break

async def bot_loop():
    """Main trading bot loop."""
    
    async def on_5min_close(price):
        try:
            price_buffer.append(price)
            
            ce_strike, pe_strike = calculate_strikes(price)
            
            with state_lock:
                state["last_price"] = price
                state["current_ce_strike"] = ce_strike
                state["current_pe_strike"] = pe_strike
            
            if len(price_buffer) < RSI_PERIOD + 1:
                logger.info(f"Buffering prices: {len(price_buffer)}/{RSI_PERIOD + 1} | CMP: {price:.2f} | CE: {ce_strike} | PE: {pe_strike}")
                return
            
            series = pd.Series(list(price_buffer))
            rsi = compute_rsi(series)
            
            if pd.isna(rsi):
                logger.warning("RSI calculation returned NaN")
                return
            
            with state_lock:
                state["last_rsi"] = rsi
                daily_loss_triggered = state["daily_loss_triggered"]
            
            logger.info(f"CMP: {price:.2f} | RSI: {rsi:.2f} | CE: {ce_strike} | PE: {pe_strike}")

            await check_and_exit_all(rsi)
            
            if daily_loss_triggered:
                logger.warning("Daily loss triggered - no new positions")
                return

            # Entry decisions - CE side
            ce_target_total = target_total_lots_ce(rsi)
            current_ce = current_lots_for_side("CE")
            ce_to_buy = ce_target_total - current_ce
            
            if ce_to_buy > 0:
                logger.info(f"CE entry signal: RSI {rsi:.2f} | Target: {ce_target_total} lots | Current: {current_ce} | To buy: {ce_to_buy}")
                if await check_exposure_allowed("CE", ce_to_buy):
                    await open_lots("CE", ce_to_buy, rsi)

            # Entry decisions - PE side
            pe_target_total = target_total_lots_pe(rsi)
            current_pe = current_lots_for_side("PE")
            pe_to_buy = pe_target_total - current_pe
            
            if pe_to_buy > 0:
                logger.info(f"PE entry signal: RSI {rsi:.2f} | Target: {pe_target_total} lots | Current: {current_pe} | To buy: {pe_to_buy}")
                if await check_exposure_allowed("PE", pe_to_buy):
                    await open_lots("PE", pe_to_buy, rsi)
                    
        except Exception as e:
            logger.error(f"Error in on_5min_close: {e}", exc_info=True)

    try:
        if HISTORICAL_MODE:
            from historical_feed import HistoricalDataFeed
            logger.info("Starting bot with HISTORICAL data")
            feed = HistoricalDataFeed('nifty_historical.csv')
            await feed.start_feed(on_5min_close, speed_multiplier=HISTORICAL_SPEED)
        else:
            logger.info("Starting bot with SIMULATED data")
            with state_lock:
                start_price = state.get("last_price") or SIMULATED_START_PRICE
            await simulated_5min_feed(on_5min_close, start_price=start_price)
            
    except asyncio.CancelledError:
        logger.info("Bot loop cancelled")
    except Exception as e:
        logger.error(f"Bot loop error: {e}", exc_info=True)

# ============================================================================
# UPSTOX OAUTH ENDPOINTS
# ============================================================================

@app.get("/upstox/login")
async def upstox_login():
    """
    Redirect user to Upstox login page for OAuth authentication.
    Step 1 of OAuth flow.
    """
    params = {
        "client_id": UPSTOX_API_KEY,
        "redirect_uri": UPSTOX_REDIRECT_URI,
        "response_type": "code"
    }
    auth_url = f"https://api-v2.upstox.com/login/authorization/dialog?{urlencode(params)}"
    logger.info(f"Redirecting to Upstox login: {auth_url}")
    return RedirectResponse(url=auth_url)

@app.get("/upstox/callback")
async def upstox_callback(code: str = None, error: str = None):
    """
    OAuth callback endpoint - receives authorization code from Upstox.
    Step 2 of OAuth flow - exchange code for access token.
    """
    if error:
        logger.error(f"OAuth error: {error}")
        return JSONResponse(
            status_code=400,
            content={"error": error, "message": "Authentication failed"}
        )
    
    if not code:
        logger.error("No authorization code received")
        return JSONResponse(
            status_code=400,
            content={"error": "missing_code", "message": "Authorization code missing"}
        )
    
    try:
        # Exchange code for access token
        import httpx
        async with httpx.AsyncClient() as client:
            token_url = "https://api-v2.upstox.com/login/authorization/token"
            token_data = {
                "code": code,
                "client_id": UPSTOX_API_KEY,
                "client_secret": UPSTOX_API_SECRET,
                "redirect_uri": UPSTOX_REDIRECT_URI,
                "grant_type": "authorization_code"
            }
            
            response = await client.post(token_url, data=token_data)
            response.raise_for_status()
            token_response = response.json()
            
            access_token = token_response.get("access_token")
            if not access_token:
                raise Exception("No access token in response")
            
            # Update broker with access token
            await broker.set_access_token(access_token)
            
            # Update state
            with state_lock:
                state["upstox_authenticated"] = True
            
            # Get user profile to verify
            profile = await broker.get_profile()
            
            logger.info(f"Successfully authenticated user: {profile.get('data', {}).get('user_name', 'Unknown')}")
            
            return {
                "status": "success",
                "message": "Successfully authenticated with Upstox",
                "user": profile.get("data", {}).get("user_name", "Unknown"),
                "access_token": access_token[:20] + "..."  # Show partial token
            }
            
    except Exception as e:
        logger.error(f"Token exchange failed: {e}")
        return JSONResponse(
            status_code=500,
            content={"error": "token_exchange_failed", "message": str(e)}
        )

@app.get("/upstox/profile")
async def get_upstox_profile():
    """Get Upstox user profile."""
    try:
        if not USE_UPSTOX:
            return {"error": "Upstox broker not enabled"}
        
        with state_lock:
            if not state["upstox_authenticated"]:
                raise HTTPException(status_code=401, detail="Not authenticated with Upstox")
        
        profile = await broker.get_profile()
        return profile
        
    except Exception as e:
        logger.error(f"Error fetching profile: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/upstox/funds")
async def get_upstox_funds():
    """Get Upstox funds and margin."""
    try:
        if not USE_UPSTOX:
            return {"error": "Upstox broker not enabled"}
        
        with state_lock:
            if not state["upstox_authenticated"]:
                raise HTTPException(status_code=401, detail="Not authenticated with Upstox")
        
        funds = await broker.get_funds()
        return funds
        
    except Exception as e:
        logger.error(f"Error fetching funds: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/upstox/positions")
async def get_upstox_positions():
    """Get current positions from Upstox."""
    try:
        if not USE_UPSTOX:
            return {"error": "Upstox broker not enabled"}
        
        with state_lock:
            if not state["upstox_authenticated"]:
                raise HTTPException(status_code=401, detail="Not authenticated with Upstox")
        
        positions = await broker.get_positions()
        return {"status": "success", "data": positions}
        
    except Exception as e:
        logger.error(f"Error fetching positions: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ============================================================================
# EXISTING API ENDPOINTS
# ============================================================================

@app.get("/health")
async def health_check():
    """Health check endpoint."""
    with state_lock:
        upstox_auth = state.get("upstox_authenticated", False)
    
    return {
        "status": "healthy",
        "timestamp": time.time(),
        "db_connected": True,
        "mode": "HISTORICAL" if HISTORICAL_MODE else "SIMULATED",
        "broker": "Upstox" if USE_UPSTOX else "Mock",
        "upstox_authenticated": upstox_auth
    }

@app.post("/start")
async def start_bot():
    """Start the trading bot."""
    global bot_task
    
    try:
        # Check Upstox authentication
        if USE_UPSTOX:
            with state_lock:
                if not state["upstox_authenticated"]:
                    raise HTTPException(
                        status_code=401,
                        detail="Please authenticate with Upstox first. Visit /upstox/login"
                    )
        
        with state_lock:
            if state["running"]:
                return {"ok": False, "message": "Already running"}
            state["running"] = True
            state["daily_loss_triggered"] = False
        
        bot_task = asyncio.create_task(bot_loop())
        logger.info("Bot started successfully")
        return {"ok": True, "message": "Bot started successfully"}
        
    except Exception as e:
        logger.error(f"Error starting bot: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/stop")
async def stop_bot():
    """Stop the trading bot."""
    global bot_task
    
    try:
        with state_lock:
            if not state["running"]:
                return {"ok": False, "message": "Not running"}
            state["running"] = False
        
        if bot_task:
            bot_task.cancel()
            try:
                await bot_task
            except asyncio.CancelledError:
                pass
            bot_task = None
        
        logger.info("Bot stopped successfully")
        return {"ok": True, "message": "Bot stopped successfully"}
        
    except Exception as e:
        logger.error(f"Error stopping bot: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/status")
async def status():
    """Get current bot status."""
    with state_lock:
        return {
            "running": state["running"],
            "last_price": state["last_price"],
            "last_rsi": state["last_rsi"],
            "current_ce_strike": state["current_ce_strike"],
            "current_pe_strike": state["current_pe_strike"],
            "open_positions": list(state["open_positions"].values()),
            "daily_pnl": state["daily_pnl"],
            "daily_loss_triggered": state["daily_loss_triggered"],
            "logs_tail": state["logs"][-20:],
            "buffer_size": len(price_buffer),
            "buffer_ready": len(price_buffer) >= RSI_PERIOD + 1,
            "mode": "HISTORICAL" if HISTORICAL_MODE else "SIMULATED",
            "broker": "Upstox" if USE_UPSTOX else "Mock",
            "upstox_authenticated": state.get("upstox_authenticated", False),
            "profit_target_pct": PROFIT_TARGET_PCT * 100
        }

@app.get("/stream")
async def stream():
    """SSE stream for live updates."""
    async def event_generator():
        try:
            while True:
                with state_lock:
                    if not state["running"]:
                        break
                    
                    payload = {
                        "timestamp": time.time(),
                        "last_price": state["last_price"],
                        "last_rsi": state["last_rsi"],
                        "current_ce_strike": state["current_ce_strike"],
                        "current_pe_strike": state["current_pe_strike"],
                        "open_positions": list(state["open_positions"].values()),
                        "daily_pnl": state["daily_pnl"],
                        "daily_loss_triggered": state["daily_loss_triggered"],
                        "logs_tail": state["logs"][-10:]
                    }
                
                yield f"data: {json.dumps(payload)}\n\n"
                await asyncio.sleep(1)
                
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error(f"Stream error: {e}")

    return StreamingResponse(event_generator(), media_type="text/event-stream")

@app.get("/trades")
async def trades(limit: int = 200):
    """Get trade history."""
    try:
        rows = db.read_trades(limit)
        results = []
        for r in rows:
            results.append({
                "event_type": r[0],
                "symbol": r[1],
                "side": r[2],
                "lots": r[3],
                "contracts": r[4],
                "price": r[5],
                "rsi": r[6],
                "reason": r[7],
                "timestamp": r[8]
            })
        return results
    except Exception as e:
        logger.error(f"Error fetching trades: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/reset")
async def reset_all():
    """Reset all state and database."""
    global bot_task
    
    try:
        with state_lock:
            state["running"] = False
        
        if bot_task:
            bot_task.cancel()
            try:
                await bot_task
            except asyncio.CancelledError:
                pass
            bot_task = None
        
        with state_lock:
            state["last_rsi"] = None
            state["last_price"] = None
            state["current_ce_strike"] = None
            state["current_pe_strike"] = None
            state["open_positions"].clear()
            state["daily_pnl"] = 0.0
            state["daily_loss_triggered"] = False
            state["logs"].clear()
        
        price_buffer.clear()
        db.init_db()
        
        if USE_UPSTOX:
            broker.positions.clear()
            broker.orders.clear()
        else:
            broker.positions.clear()
            broker.prices.clear()
        
        logger.info("System reset completed successfully")
        return {"ok": True, "message": "System reset successfully"}
        
    except Exception as e:
        logger.error(f"Error during reset: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup on shutdown."""
    if USE_UPSTOX:
        await broker.close()
    logger.info("Application shutdown complete")

if __name__ == "__main__":
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)