#!/usr/bin/env python
"""
Enhanced FaceSnap Telegram Bot Runner with Queue System

Run the FaceSnap Telegram Bot with queue management capabilities.
This script starts the Telegram bot for FaceSnap face verification with
intelligent queue processing to handle multiple concurrent users.

Features:
- Queue system for multiple users
- Priority-based processing
- Real-time queue status updates
- Automatic error recovery
- Performance monitoring
- Graceful shutdown handling

Usage:
    python run_telegram_bot.py

Environment variables:
    TELEGRAM_BOT_TOKEN: The Telegram bot token (required)
    DATABASE_PATH: Path to SQLite database (optional, defaults to instance/facesnap.sqlite)
    SELFIES_FOLDER: Path to selfies folder (optional, defaults to static/selfies)
"""

import os
import logging
import sys
import signal
import asyncio
from datetime import datetime
from dotenv import load_dotenv
from telegram_bot import FaceSnapBot, queue_manager

# Load environment variables from .env file
load_dotenv()

# Configure enhanced logging
def setup_logging():
    """Setup enhanced logging with file and console output"""
    log_format = '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    
    # Create logs directory if it doesn't exist
    os.makedirs('logs', exist_ok=True)
    
    # Configure root logger
    logging.basicConfig(
        level=logging.INFO,
        format=log_format,
        handlers=[
            logging.FileHandler(f'logs/telegram_bot_{datetime.now().strftime("%Y%m%d")}.log'),
            logging.StreamHandler(sys.stdout)
        ]
    )
    
    # Set specific log levels for different components
    logging.getLogger('telegram').setLevel(logging.WARNING)
    logging.getLogger('httpx').setLevel(logging.WARNING)
    logging.getLogger('urllib3').setLevel(logging.WARNING)

logger = logging.getLogger(__name__)

class BotManager:
    def __init__(self):
        self.bot = None
        self.running = False
        self.shutdown_event = asyncio.Event()
    
    async def start_bot(self):
        """Start the bot with proper error handling"""
        try:
            # Get bot token from environment variable
            telegram_bot_token = os.getenv("TELEGRAM_BOT_TOKEN")
            
            # Ensure the TELEGRAM_BOT_TOKEN is set
            if not telegram_bot_token:
                logger.error("TELEGRAM_BOT_TOKEN environment variable not set. Please set it before running the bot.")
                return False
            
            # Validate other environment variables
            database_path = os.getenv("DATABASE_PATH", "instance/facesnap.sqlite")
            selfies_folder = os.getenv("SELFIES_FOLDER", "static/selfies")
            
            logger.info(f"Starting FaceSnap Telegram Bot...")
            logger.info(f"Database path: {database_path}")
            logger.info(f"Selfies folder: {selfies_folder}")
            
            # Create bot instance
            self.bot = FaceSnapBot(telegram_bot_token)
            
            # Set running flag
            self.running = True
            
            # Start the bot in a controlled manner
            await self.bot.start_bot()
            
            return True
            
        except Exception as e:
            logger.error(f"Failed to start bot: {e}")
            return False
    
    async def shutdown(self):
        """Graceful shutdown of the bot"""
        logger.info("Initiating graceful shutdown...")
        
        if self.bot and self.running:
            try:
                # Stop accepting new requests
                self.running = False
                
                # Wait for current queue processing to complete
                max_wait_time = 300  # 5 minutes max wait
                wait_interval = 5
                waited = 0
                
                while queue_manager.is_processing and waited < max_wait_time:
                    logger.info(f"Waiting for current processing to complete... ({waited}s/{max_wait_time}s)")
                    await asyncio.sleep(wait_interval)
                    waited += wait_interval
                
                if queue_manager.is_processing:
                    logger.warning("Force shutdown - processing was still active")
                
                logger.info("Bot shutdown completed")
                
            except Exception as e:
                logger.error(f"Error during shutdown: {e}")
        
        # Set shutdown event
        self.shutdown_event.set()
    
    def setup_signal_handlers(self):
        """Setup signal handlers for graceful shutdown"""
        def signal_handler(sig, frame):
            logger.info(f"Received signal {sig}. Initiating shutdown...")
            asyncio.create_task(self.shutdown())
        
        # Register signal handlers
        signal.signal(signal.SIGINT, signal_handler)
        signal.signal(signal.SIGTERM, signal_handler)
    
    async def monitor_queue(self):
        """Monitor queue status and log statistics"""
        while self.running:
            try:
                # Log queue statistics every 5 minutes
                stats = queue_manager.queue_stats
                queue_size = stats['queue_length']
                avg_time = stats['average_processing_time']
                total_processed = stats['total_processed']
                
                if queue_size > 0 or total_processed > 0:
                    logger.info(
                        f"Queue Stats - Size: {queue_size}, "
                        f"Avg Processing Time: {avg_time}s, "
                        f"Total Processed: {total_processed}, "
                        f"Currently Processing: {queue_manager.is_processing}"
                    )
                
                # Check for stuck processing
                if queue_manager.is_processing and hasattr(self, 'last_processing_check'):
                    if self.last_processing_check == queue_manager.current_processor:
                        logger.warning("Possible stuck processing detected")
                
                self.last_processing_check = queue_manager.current_processor
                
                # Wait 5 minutes before next check
                await asyncio.sleep(300)
                
            except Exception as e:
                logger.error(f"Error in queue monitoring: {e}")
                await asyncio.sleep(60)  # Wait 1 minute on error

async def main():
    """Main async function to run the bot"""
    setup_logging()
    logger.info("="*60)
    logger.info("Starting Enhanced FaceSnap Telegram Bot with Queue System")
    logger.info("="*60)
    
    # Create bot manager
    bot_manager = BotManager()
    
    # Setup signal handlers for graceful shutdown
    bot_manager.setup_signal_handlers()
    
    try:
        # Start monitoring task
        monitor_task = asyncio.create_task(bot_manager.monitor_queue())
        
        # Start the bot (this will run until interrupted)
        bot_task = asyncio.create_task(bot_manager.start_bot())
        
        # Wait for either task to complete or shutdown signal
        done, pending = await asyncio.wait(
            [bot_task, monitor_task, asyncio.create_task(bot_manager.shutdown_event.wait())],
            return_when=asyncio.FIRST_COMPLETED
        )
        
        # Cancel pending tasks
        for task in pending:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        
        # Check if bot task completed with an error
        for task in done:
            if task == bot_task and task.exception():
                logger.error(f"Bot task failed: {task.exception()}")
                
    except KeyboardInterrupt:
        logger.info("Keyboard interrupt received")
    except Exception as e:
        logger.error(f"Unexpected error in main: {e}")
    finally:
        # Ensure cleanup
        await bot_manager.shutdown()
        logger.info("Bot runner terminated")

def check_dependencies():
    """Check if all required dependencies are available"""
    required_modules = [
        'telegram',
        'PIL',
        'face_recognition',
        'cv2',
        'numpy',
        'sqlite3'
    ]
    
    missing_modules = []
    for module in required_modules:
        try:
            __import__(module)
        except ImportError:
            missing_modules.append(module)
    
    if missing_modules:
        logger.error(f"Missing required modules: {', '.join(missing_modules)}")
        logger.error("Please install missing dependencies using: pip install -r requirements.txt")
        return False
    
    return True

def check_environment():
    """Check if environment is properly configured"""
    required_env_vars = ['TELEGRAM_BOT_TOKEN']
    missing_vars = []
    
    for var in required_env_vars:
        if not os.getenv(var):
            missing_vars.append(var)
    
    if missing_vars:
        logger.error(f"Missing required environment variables: {', '.join(missing_vars)}")
        logger.error("Please set the required environment variables in your .env file")
        return False
    
    # Check if required directories exist or can be created
    required_dirs = [
        'logs',
        'user_data',
        'static/selfies/telegram',
        'instance'
    ]
    
    for dir_path in required_dirs:
        try:
            os.makedirs(dir_path, exist_ok=True)
        except Exception as e:
            logger.error(f"Cannot create required directory {dir_path}: {e}")
            return False
    
    return True

if __name__ == '__main__':
    # Pre-flight checks
    if not check_dependencies():
        sys.exit(1)
    
    if not check_environment():
        sys.exit(1)
    
    # Show startup information
    print("\n" + "="*60)
    print("FaceSnap Telegram Bot with Queue System")
    print("="*60)
    print("Features:")
    print("✓ Queue system for multiple concurrent users")
    print("✓ Real-time queue status and position updates")
    print("✓ Priority-based processing")
    print("✓ Automatic error recovery")
    print("✓ Performance monitoring")
    print("✓ Graceful shutdown handling")
    print("="*60)
    print("\nPress Ctrl+C to stop the bot")
    print("\n")
    
    # Run the bot
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nShutdown complete. Goodbye!")
    except Exception as e:
        logger.error(f"Fatal error: {e}")
        sys.exit(1)