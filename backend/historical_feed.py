"""
Historical data replay for paper trading.
Replays past NIFTY data at adjustable speed.
"""
import pandas as pd
import asyncio
import logging
from datetime import datetime

logger = logging.getLogger(__name__)

class HistoricalDataFeed:
    """Replay historical market data."""
    
    def __init__(self, csv_file: str = 'nifty_historical.csv'):
        """
        Load historical data from CSV.
        
        Args:
            csv_file: Path to CSV with OHLCV data
        """
        try:
            self.data = pd.read_csv(csv_file)
            self.data['timestamp'] = pd.to_datetime(self.data['timestamp'])
            self.data = self.data.sort_values('timestamp')
            self.current_index = 0
            
            logger.info(f"Loaded {len(self.data)} candles from {csv_file}")
            logger.info(f"Date range: {self.data['timestamp'].iloc[0]} to {self.data['timestamp'].iloc[-1]}")
            logger.info(f"Price range: ₹{self.data['close'].min():.2f} - ₹{self.data['close'].max():.2f}")
            
        except Exception as e:
            logger.error(f"Failed to load historical data: {e}")
            raise
    
    async def start_feed(self, callback, speed_multiplier: float = 10.0, loop: bool = True):
        """
        Replay historical data.
        
        Args:
            callback: Async function to call with each price (close price)
            speed_multiplier: Replay speed (1.0 = real-time, 10.0 = 10x faster)
            loop: If True, restart from beginning when data ends
        """
        logger.info(f"Starting historical feed at {speed_multiplier}x speed")
        logger.info(f"Loop mode: {'ON' if loop else 'OFF'}")
        
        # 300 seconds = 5 minutes in real-time
        delay = 300 / speed_multiplier
        logger.info(f"Delay between candles: {delay:.2f} seconds")
        
        while True:
            if self.current_index >= len(self.data):
                if loop:
                    logger.info("Reached end of data, restarting from beginning...")
                    self.current_index = 0
                else:
                    logger.info("Reached end of data, stopping feed.")
                    break
            
            candle = self.data.iloc[self.current_index]
            
            # Log progress every 10 candles
            if self.current_index % 10 == 0:
                progress = (self.current_index / len(self.data)) * 100
                logger.info(f"Progress: {progress:.1f}% | Timestamp: {candle['timestamp']} | Price: ₹{candle['close']:.2f}")
            
            # Send close price to callback
            await callback(float(candle['close']))
            
            self.current_index += 1
            await asyncio.sleep(delay)
    
    def get_stats(self):
        """Get statistics about the loaded data."""
        return {
            'total_candles': len(self.data),
            'start_date': self.data['timestamp'].iloc[0],
            'end_date': self.data['timestamp'].iloc[-1],
            'min_price': self.data['close'].min(),
            'max_price': self.data['close'].max(),
            'avg_price': self.data['close'].mean(),
            'price_std': self.data['close'].std()
        }