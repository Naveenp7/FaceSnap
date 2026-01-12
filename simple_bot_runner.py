#!/usr/bin/env python
"""
Simplified FaceSnap Telegram Bot Runner

A simple approach to running the bot with proper error handling and configuration.
"""

import os
import logging
import sys
import asyncio
from dotenv import load_dotenv

# Load environment variables first
load_dotenv()

# Configure logging with proper format
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('telegram_bot.log', encoding='utf-8'),
        logging.StreamHandler(sys.stdout)
    ]
)

logger = logging.getLogger(__name__)

def check_requirements():
    """Check if all required packages are installed"""
    required_packages = [
        ('telegram', 'python-telegram-bot'),
        ('httpx', 'httpx'),
        ('backoff', 'backoff'),
        ('PIL', 'Pillow'),
        ('deepface', 'deepface'),
        ('cv2', 'opencv-python'),
        ('sklearn', 'scikit-learn'),
        ('numpy', 'numpy'),
        ('dotenv', 'python-dotenv')
    ]
    
    missing_packages = []
    for import_name, package_name in required_packages:
        try:
            __import__(import_name)
        except ImportError:
            missing_packages.append(package_name)
    
    if missing_packages:
        logger.error(f"Missing required packages: {', '.join(missing_packages)}")
        logger.info("Install them using: pip install " + " ".join(missing_packages))
        return False
    
    return True

def check_configuration():
    """Check if all required configuration is present"""
    required_vars = [
        'TELEGRAM_BOT_TOKEN',
        'DATABASE_PATH',
        'SELFIES_FOLDER'
    ]
    
    missing_vars = []
    for var in required_vars:
        if not os.getenv(var):
            missing_vars.append(var)
    
    if missing_vars:
        logger.error(f"Missing required environment variables: {', '.join(missing_vars)}")
        logger.info("Please check your .env file or environment variables")
        return False
    
    return True

def check_files_and_folders():
    """Check if required files and folders exist"""
    database_path = os.getenv("DATABASE_PATH")
    selfies_folder = os.getenv("SELFIES_FOLDER")
    
    # Check if database file exists
    if not os.path.exists(database_path):
        logger.error(f"Database file not found: {database_path}")
        return False
    
    # Create selfies folder if it doesn't exist
    if not os.path.exists(selfies_folder):
        try:
            os.makedirs(selfies_folder, exist_ok=True)
            logger.info(f"Created selfies folder: {selfies_folder}")
        except Exception as e:
            logger.error(f"Failed to create selfies folder {selfies_folder}: {e}")
            return False
    
    return True

def main():
    """Main function to run the bot"""
    
    logger.info("Starting FaceSnap Telegram Bot...")
    
    # Pre-flight checks
    logger.info("Performing pre-flight checks...")
    
    if not check_requirements():
        logger.error("Requirements check failed")
        sys.exit(1)
    
    if not check_configuration():
        logger.error("Configuration check failed")
        sys.exit(1)
    
    if not check_files_and_folders():
        logger.error("Files and folders check failed")
        sys.exit(1)
    
    logger.info("All checks passed. Starting bot...")
    
    try:
        # Import after checks to avoid import errors
        from telegram_bot import FaceSnapBot
        
        # Get configuration
        telegram_bot_token = os.getenv("TELEGRAM_BOT_TOKEN")
        
        # Create bot instance
        bot = FaceSnapBot(telegram_bot_token)
        
        logger.info("Bot initialized successfully. Starting polling...")
        
        # Run the bot using asyncio
        asyncio.run(bot.application.run_polling(
            drop_pending_updates=True,
            close_loop=False
        ))
        
    except KeyboardInterrupt:
        logger.info("Bot stopped by user (Ctrl+C)")
    except ImportError as e:
        logger.error(f"Import error: {e}")
        logger.error("Make sure all required files are present and properly configured")
        sys.exit(1)
    except Exception as e:
        logger.error(f"Bot error: {e}")
        logger.exception("Full error details:")
        sys.exit(1)
    finally:
        logger.info("Bot shutdown complete")

if __name__ == '__main__':
    main()