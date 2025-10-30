# strategy.py - RSI-based options stacking strategy
import pandas as pd
import numpy as np
from config import (
    RSI_PERIOD,
    CE_ENTRY_1, CE_ENTRY_2, CE_ENTRY_3, CE_EXIT_RSI,
    PE_ENTRY_1, PE_ENTRY_2, PE_ENTRY_3, PE_EXIT_RSI
)


def compute_rsi(series: pd.Series, period: int = RSI_PERIOD) -> float:
    """
    Calculate Relative Strength Index (RSI) using standard formula.
    
    Args:
        series: Pandas Series of prices (typically close prices)
        period: RSI calculation period (default from config)
    
    Returns:
        RSI value between 0-100, or None if insufficient data
    """
    if len(series) < period + 1:
        return None
    
    # Calculate price changes
    delta = series.diff()
    
    # Separate gains and losses
    gains = delta.where(delta > 0, 0.0)
    losses = -delta.where(delta < 0, 0.0)
    
    # Calculate average gains and losses using Wilder's smoothing
    avg_gain = gains.rolling(window=period, min_periods=period).mean().iloc[-1]
    avg_loss = losses.rolling(window=period, min_periods=period).mean().iloc[-1]
    
    # Handle division by zero
    if avg_loss == 0:
        return 100.0 if avg_gain > 0 else 50.0
    
    # Calculate RS and RSI
    rs = avg_gain / avg_loss
    rsi = 100.0 - (100.0 / (1.0 + rs))
    
    return round(rsi, 2)


def target_total_lots_ce(rsi: float) -> int:
    """
    Determine target CE (Call Option) lots based on RSI.
    Stack CE positions when market is extremely oversold (very low RSI).
    
    Strategy (from config):
    - RSI <= CE_ENTRY_3 (40): 4 lots CE [extreme oversold]
    - RSI <= CE_ENTRY_2 (45): 2 lots CE [very oversold]
    - RSI <= CE_ENTRY_1 (50): 1 lot CE [oversold]
    - Otherwise: 0 lots CE
    
    Args:
        rsi: Current RSI value
    
    Returns:
        Target total CE lots to hold
    """
    if rsi is None:
        return 0
    
    # 3-tier stacking based on extreme oversold conditions
    if rsi <= CE_ENTRY_3:  # <= 40 (most extreme)
        return 4
    elif rsi <= CE_ENTRY_2:  # <= 45
        return 2
    elif rsi <= CE_ENTRY_1:  # <= 50
        return 1
    else:
        return 0


def target_total_lots_pe(rsi: float) -> int:
    """
    Determine target PE (Put Option) lots based on RSI.
    Stack PE positions when market is extremely overbought (very high RSI).
    
    Strategy (from config):
    - RSI >= PE_ENTRY_3 (70): 4 lots PE [extreme overbought]
    - RSI >= PE_ENTRY_2 (65): 2 lots PE [very overbought]
    - RSI >= PE_ENTRY_1 (60): 1 lot PE [overbought]
    - Otherwise: 0 lots PE
    
    Args:
        rsi: Current RSI value
    
    Returns:
        Target total PE lots to hold
    """
    if rsi is None:
        return 0
    
    # 3-tier stacking based on extreme overbought conditions
    if rsi >= PE_ENTRY_3:  # >= 70 (most extreme)
        return 4
    elif rsi >= PE_ENTRY_2:  # >= 65
        return 2
    elif rsi >= PE_ENTRY_1:  # >= 60
        return 1
    else:
        return 0


def should_exit_by_rsi(side: str, current_rsi: float) -> bool:
    """
    Determine if a position should be exited based on RSI reversal.
    
    Exit Logic (from config):
    - CE positions: Exit when RSI > CE_EXIT_RSI (60) - market recovered
    - PE positions: Exit when RSI < PE_EXIT_RSI (55) - market recovered
    
    Args:
        side: Position type ("CE" or "PE")
        current_rsi: Current RSI value
    
    Returns:
        True if position should be exited, False otherwise
    """
    if current_rsi is None:
        return False
    
    if side == "CE":
        # Exit CE when RSI recovers above exit threshold
        return current_rsi > CE_EXIT_RSI
    elif side == "PE":
        # Exit PE when RSI drops below exit threshold
        return current_rsi < PE_EXIT_RSI
    else:
        return False