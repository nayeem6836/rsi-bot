"""
Download 1 MONTH of NIFTY 50 historical data for paper trading.
"""
from datetime import datetime, timedelta
import pandas as pd
import yfinance as yf
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def download_nifty_data(days=30):
    """
    Download NIFTY 50 intraday data.
    
    Args:
        days: Number of days to download (default: 30 for 1 month)
    """
    logger.info(f"Downloading {days} days of NIFTY 50 data...")
    
    try:
        # NIFTY 50 symbol
        nifty = yf.Ticker("^NSEI")
        
        # Date range - going back further to ensure we get enough trading days
        end_date = datetime.now()
        start_date = end_date - timedelta(days=days + 10)  # Add buffer for weekends/holidays
        
        logger.info(f"Date range: {start_date.date()} to {end_date.date()}")
        
        # Download 5-minute interval data
        logger.info("Attempting to download 5-minute interval data...")
        data = nifty.history(
            start=start_date, 
            end=end_date, 
            interval='5m'
        )
        
        if len(data) == 0:
            logger.warning("5m interval failed. Trying 15m interval...")
            data = nifty.history(
                start=start_date, 
                end=end_date, 
                interval='15m'
            )
        
        if len(data) == 0:
            logger.warning("15m interval failed. Trying 1h interval...")
            data = nifty.history(
                start=start_date, 
                end=end_date, 
                interval='1h'
            )
        
        if len(data) == 0:
            logger.error("All intervals failed. Generating sample data...")
            return generate_sample_data(days=days)
        
        # Clean and format data
        data = data.reset_index()
        
        # Handle different datetime column names
        datetime_col = 'Datetime' if 'Datetime' in data.columns else 'Date'
        
        data = data.rename(columns={
            datetime_col: 'timestamp',
            'Open': 'open',
            'High': 'high', 
            'Low': 'low',
            'Close': 'close',
            'Volume': 'volume'
        })
        
        # Filter to only include market hours (9:15 AM - 3:30 PM IST)
        data['timestamp'] = pd.to_datetime(data['timestamp'])
        data['hour'] = data['timestamp'].dt.hour
        data['minute'] = data['timestamp'].dt.minute
        
        # Keep only market hours
        market_hours = (
            ((data['hour'] == 9) & (data['minute'] >= 15)) |
            ((data['hour'] >= 10) & (data['hour'] <= 14)) |
            ((data['hour'] == 15) & (data['minute'] <= 30))
        )
        
        data = data[market_hours].copy()
        data = data.drop(['hour', 'minute'], axis=1)
        
        # Save to CSV
        filename = 'nifty_historical.csv'
        data[['timestamp', 'open', 'high', 'low', 'close', 'volume']].to_csv(
            filename, 
            index=False
        )
        
        # Calculate statistics
        trading_days = data['timestamp'].dt.date.nunique()
        
        logger.info(f"\n{'='*60}")
        logger.info(f"✅ DOWNLOAD SUCCESSFUL")
        logger.info(f"{'='*60}")
        logger.info(f"Total Candles: {len(data)}")
        logger.info(f"Trading Days: {trading_days}")
        logger.info(f"Date Range: {data['timestamp'].iloc[0].date()} to {data['timestamp'].iloc[-1].date()}")
        logger.info(f"Price Range: ₹{data['close'].min():.2f} - ₹{data['close'].max():.2f}")
        logger.info(f"Avg Daily Candles: {len(data)/trading_days:.0f}")
        logger.info(f"Saved to: {filename}")
        logger.info(f"{'='*60}\n")
        
        return data
        
    except Exception as e:
        logger.error(f"❌ Error downloading data: {e}")
        logger.info("\n⚠️  Generating sample data instead...")
        return generate_sample_data(days=days)

def generate_sample_data(days=30):
    """
    Generate realistic sample data if download fails.
    Creates data for 1 month with realistic intraday patterns.
    """
    logger.info(f"Generating {days} days of sample historical data...")
    
    import numpy as np
    
    # Generate timestamps (5-min intervals during market hours)
    timestamps = []
    current_date = datetime.now() - timedelta(days=days)
    
    for day_offset in range(days + 10):  # Extra days to ensure enough trading days
        date = current_date + timedelta(days=day_offset)
        
        # Skip weekends
        if date.weekday() >= 5:
            continue
        
        # Market hours: 9:15 AM to 3:30 PM
        # 9:15-9:20, 9:20-9:25, ... 3:25-3:30 = 75 candles per day
        for hour in range(9, 16):
            for minute in range(0, 60, 5):
                # Skip before 9:15
                if hour == 9 and minute < 15:
                    continue
                # Skip after 3:30
                if hour == 15 and minute > 30:
                    continue
                
                ts = date.replace(hour=hour, minute=minute, second=0, microsecond=0)
                timestamps.append(ts)
    
    # Take only first 'days' trading days worth of data
    timestamps = timestamps[:days * 75]  # Approximately 75 candles per day
    num_candles = len(timestamps)
    
    logger.info(f"Generating {num_candles} candles...")
    
    # Generate realistic prices using geometric Brownian motion
    start_price = 24800
    
    # Realistic parameters for NIFTY 50
    daily_volatility = 0.01  # 1% daily volatility
    annual_return = 0.12     # 12% annual return
    
    # Convert to 5-minute returns
    dt = 5 / (6.5 * 60)  # 5 minutes as fraction of trading day
    drift = annual_return / 252 * dt  # Daily drift scaled
    diffusion = daily_volatility / np.sqrt(252) * np.sqrt(dt)
    
    # Generate random returns
    random_returns = np.random.normal(drift, diffusion, num_candles)
    
    # Calculate cumulative prices
    prices = start_price * np.exp(np.cumsum(random_returns))
    
    # Add intraday patterns (higher volatility at open/close)
    for i, ts in enumerate(timestamps):
        hour = ts.hour
        minute = ts.minute
        
        # Higher volatility at market open (9:15-10:00) and close (3:00-3:30)
        if (hour == 9) or (hour == 15):
            prices[i] *= (1 + np.random.normal(0, 0.002))  # Extra volatility
    
    # Generate OHLC from close prices
    opens = np.roll(prices, 1)
    opens[0] = start_price
    
    # Highs and lows with realistic spreads
    highs = prices * (1 + abs(np.random.normal(0, 0.001, num_candles)))
    lows = prices * (1 - abs(np.random.normal(0, 0.001, num_candles)))
    
    # Ensure H >= C >= L and H >= O >= L
    highs = np.maximum(highs, prices, opens)
    lows = np.minimum(lows, prices, opens)
    
    # Generate realistic volumes (higher at open/close)
    volumes = np.random.randint(100000, 300000, num_candles)
    for i, ts in enumerate(timestamps):
        hour = ts.hour
        if hour == 9 or hour == 15:
            volumes[i] = int(volumes[i] * 1.5)  # Higher volume at open/close
    
    # Create DataFrame
    data = pd.DataFrame({
        'timestamp': timestamps,
        'open': opens,
        'high': highs,
        'low': lows,
        'close': prices,
        'volume': volumes
    })
    
    # Save to CSV
    filename = 'nifty_historical.csv'
    data.to_csv(filename, index=False)
    
    trading_days = pd.to_datetime(data['timestamp']).dt.date.nunique()
    
    logger.info(f"\n{'='*60}")
    logger.info(f"✅ SAMPLE DATA GENERATED")
    logger.info(f"{'='*60}")
    logger.info(f"Total Candles: {len(data)}")
    logger.info(f"Trading Days: {trading_days}")
    logger.info(f"Date Range: {data['timestamp'].iloc[0]} to {data['timestamp'].iloc[-1]}")
    logger.info(f"Price Range: ₹{data['close'].min():.2f} - ₹{data['close'].max():.2f}")
    logger.info(f"Avg Price: ₹{data['close'].mean():.2f}")
    logger.info(f"Saved to: {filename}")
    logger.info(f"{'='*60}\n")
    
    return data

def analyze_data(filename='nifty_historical.csv'):
    """
    Analyze the downloaded historical data.
    """
    try:
        data = pd.read_csv(filename)
        data['timestamp'] = pd.to_datetime(data['timestamp'])
        
        print("\n" + "="*60)
        print("DATA ANALYSIS")
        print("="*60)
        
        # Basic stats
        print(f"\nBasic Statistics:")
        print(f"  Total Candles: {len(data)}")
        print(f"  Trading Days: {data['timestamp'].dt.date.nunique()}")
        print(f"  Avg Candles/Day: {len(data)/data['timestamp'].dt.date.nunique():.0f}")
        
        # Price stats
        print(f"\nPrice Statistics:")
        print(f"  Min: ₹{data['close'].min():.2f}")
        print(f"  Max: ₹{data['close'].max():.2f}")
        print(f"  Mean: ₹{data['close'].mean():.2f}")
        print(f"  Std Dev: ₹{data['close'].std():.2f}")
        print(f"  Range: ₹{data['close'].max() - data['close'].min():.2f}")
        
        # Volatility
        returns = data['close'].pct_change().dropna()
        daily_vol = returns.std() * np.sqrt(75)  # 75 candles per day
        annual_vol = daily_vol * np.sqrt(252)
        
        print(f"\nVolatility:")
        print(f"  5-min Return Std: {returns.std()*100:.3f}%")
        print(f"  Daily Volatility: {daily_vol*100:.2f}%")
        print(f"  Annualized Volatility: {annual_vol*100:.1f}%")
        
        # Date range
        print(f"\nDate Range:")
        print(f"  Start: {data['timestamp'].iloc[0]}")
        print(f"  End: {data['timestamp'].iloc[-1]}")
        print(f"  Duration: {(data['timestamp'].iloc[-1] - data['timestamp'].iloc[0]).days} days")
        
        print("="*60 + "\n")
        
    except Exception as e:
        print(f"Error analyzing data: {e}")

if __name__ == "__main__":
    import numpy as np
    
    print("="*60)
    print("NIFTY 50 HISTORICAL DATA DOWNLOADER")
    print("Downloading 1 MONTH of data...")
    print("="*60 + "\n")
    
    # Download 1 month of data
    data = download_nifty_data(days=30)
    
    # Analyze the data
    if data is not None:
        analyze_data('nifty_historical.csv')
        
        print("✅ READY FOR HISTORICAL TESTING!")
        print("\nNext steps:")
        print("  1. Edit main.py: Set HISTORICAL_MODE = True")
        print("  2. Terminal 1: python main.py")
        print("  3. Terminal 2: python test_historical.py")
        print("\n" + "="*60)