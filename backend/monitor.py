import requests
import time
import os

def clear_screen():
    os.system('cls' if os.name == 'nt' else 'clear')

while True:
    clear_screen()
    try:
        response = requests.get("http://127.0.0.1:8000/status", timeout=2)
        status = response.json()
        
        print("=" * 60)
        print("NIFTY RSI BOT - LIVE MONITOR")
        print("=" * 60)
        print(f"Running: {status['running']}")
        print(f"Last Price: {status['last_price']}")
        print(f"Last RSI: {status['last_rsi']:.2f}" if status['last_rsi'] else "Last RSI: N/A")
        print(f"Daily PnL: ₹{status['daily_pnl']:.2f}")
        print(f"Open Positions: {len(status['open_positions'])}")
        print()
        
        if status['open_positions']:
            print("OPEN POSITIONS:")
            for pos in status['open_positions']:
                print(f"  {pos['type']} {pos['lots']}L @ {pos['entry_price']:.2f} (RSI: {pos['entry_rsi']:.1f})")
        
        print("\n[Press Ctrl+C to exit]")
        time.sleep(2)
        
    except KeyboardInterrupt:
        print("\nMonitor stopped.")
        break
    except Exception as e:
        print(f"Error: {e}")
        time.sleep(2)