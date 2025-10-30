# Upstox Integration Setup Guide

## Step 1: Create Upstox Developer Account

1. Go to [Upstox Developer Portal](https://upstox.com/developer/)
2. Sign up / Login with your Upstox account
3. Navigate to "My Apps"

## Step 2: Create New App

1. Click "Create App"
2. Fill in details:
   - **App Name**: RSI Options Bot
   - **Redirect URI**: `http://localhost:8000/upstox/callback`
   - **Description**: Automated options trading bot
3. Save and note down:
   - **API Key** (Client ID)
   - **API Secret**

## Step 3: Configure credentials

Edit `config.py`:

```python
# Upstox API Credentials
UPSTOX_API_KEY = "your_api_key_here"  # Replace with your API Key
UPSTOX_API_SECRET = "your_api_secret_here"  # Replace with your API Secret
UPSTOX_REDIRECT_URI = "http://localhost:8000/upstox/callback"

# Enable Upstox
USE_UPSTOX = True