# config.py -- tweak these values to change behavior
TIMEFRAME_MINUTES = 5               # Strategy timeframe (5-min)
RSI_PERIOD = 14

# RSI thresholds
CE_ENTRY_1 = 50
CE_ENTRY_2 = 45
CE_ENTRY_3 = 40
CE_EXIT_RSI = 60  # Exit CE when RSI recovers above this

PE_ENTRY_1 = 60
PE_ENTRY_2 = 65
PE_ENTRY_3 = 70
PE_EXIT_RSI = 55  # Exit PE when RSI drops below this

# Strike selection (Dynamic strikes based on CMP)
STRIKE_OFFSET = 150         # Points offset from CMP (CE = CMP - 150, PE = CMP + 150)
STRIKE_ROUND_TO = 50        # Round strikes to nearest 50 points
DEFAULT_STRIKE_CE = 24700   # Fallback if no CMP available
DEFAULT_STRIKE_PE = 25000   # Fallback if no CMP available

# lot/contract sizing
LOT_SIZE = 50         # change to your broker's lot contracts

# Risk controls
MAX_DAILY_LOSS_PCT = 0.02     # 2% of account equity
MAX_EXPOSURE_PER_SIDE_PCT = 0.10
PROFIT_TARGET_PCT = 0.10      # 10% profit target - exit when position gains 10%

# Trading controls
ORDER_TYPE_ENTRY = "MARKET"   # MARKET or LIMIT
PRODUCT_TYPE = "I"            # I (Intraday), D (Delivery)

# Simulation settings (for fast testing)
SIMULATED_5MIN_SECONDS = 5    # in test mode a 5-min candle arrives every 5 seconds
SIMULATED_START_PRICE = 24850.0

# Persistence
DB_FILE = "trades.db"

# Account (paper)
ACCOUNT_EQUITY = 200000.0     # set pretend account equity for risk calcs

# Broker selection
USE_UPSTOX = True            # Set to True for Upstox, False for MockBroker

# Upstox API Credentials (Sandbox)
# Get these from: https://upstox.com/developer/apps
UPSTOX_API_KEY = "your_api_key_here"
UPSTOX_API_SECRET = "your_api_secret_here"
UPSTOX_ACCESS_TOKEN = None    # Will be set after OAuth login

# Upstox redirect URI (must match your app settings)
UPSTOX_REDIRECT_URI = "http://localhost:8000/upstox/callback"