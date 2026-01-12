#!/usr/bin/env python
"""
Run the FaceSnap Telegram Bot as a separate process.

This script starts the Telegram bot for FaceSnap face verification.
It can be run independently from the main Flask application.

Usage:
    python run_telegram_bot.py

Environment variables:
    TELEGRAM_BOT_TOKEN: The Telegram bot token (required)
"""

import os
import logging
import sys
from dotenv import load_dotenv
from telegram_bot import FaceSnapBot

# Load environment variables from .env file
load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

logger = logging.getLogger(__name__)

def main():
    logger.info("Starting FaceSnap Telegram Bot...")
    
    # Get bot token from environment variable
    telegram_bot_token = os.getenv("TELEGRAM_BOT_TOKEN")
    
    # Ensure the TELEGRAM_BOT_TOKEN is set
    if not telegram_bot_token:
        logger.error("TELEGRAM_BOT_TOKEN environment variable not set. Please set it before running the bot.")
        sys.exit(1)
    
    # Create bot instance
    bot_instance = FaceSnapBot(telegram_bot_token)
    
    try:
        # Start the bot using run_polling
        bot_instance.application.run_polling(drop_pending_updates=True)
    except KeyboardInterrupt:
        logger.info("Received keyboard interrupt")
        # Ensure proper shutdown
        bot_instance.application.stop()
        logger.info("Bot stopped successfully")
    except Exception as e:
        logger.error(f"Bot error: {e}", exc_info=True)
        # Attempt to stop the application gracefully
        bot_instance.application.stop()
        raise

if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        logger.info("Bot stopped by user")
    except Exception as e:
        logger.error(f"Bot crashed with error: {e}", exc_info=True)
        sys.exit(1)