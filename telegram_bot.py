import logging
import os
import sqlite3
import uuid
import asyncio
from datetime import datetime, timedelta
import json
from dataclasses import dataclass, asdict
from typing import Dict, List, Optional
from enum import Enum
import threading
from queue import Queue, PriorityQueue
import time

from telegram import Update, ForceReply, ReplyKeyboardMarkup, KeyboardButton, ReplyKeyboardRemove
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, filters, CallbackContext, ConversationHandler, ContextTypes
from face_engine import FaceEngine
from config import TELEGRAM_BOT_TOKEN, DATABASE_PATH, SELFIES_FOLDER

# Configure logging
logging.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO)
logger = logging.getLogger(__name__)

# Define conversation states
NAME, CONTACT, PHOTO, PROCESSING, QUEUED = range(5)

THANK_YOU_MESSAGE = """
✨ Thank you for using FaceSnap! ✨

This project is proudly built by
👨‍💻 Naveen & Senin Ashraf (ADS)
🤝 With the support of ADTEC 

We appreciate your support and feedback! 🚀
"""

class QueueStatus(Enum):
    WAITING = "waiting"
    PROCESSING = "processing"
    SENDING = "sending"
    COMPLETED = "completed"
    FAILED = "failed"

@dataclass
class QueueItem:
    user_id: int
    chat_id: int
    priority: int
    created_at: datetime
    user_data: dict
    selfie_path: str
    status: QueueStatus = QueueStatus.WAITING
    estimated_processing_time: int = 30  # seconds
    estimated_wait_time: int = 0  # seconds
    
    def __lt__(self, other):
        # Higher priority first (lower number = higher priority)
        return self.priority < other.priority

class QueueManager:
    def __init__(self):
        self.queue = PriorityQueue()
        self.active_users: Dict[int, QueueItem] = {}
        self.processing_lock = asyncio.Lock()
        self.is_processing = False
        self.current_processor = None
        self.queue_stats = {
            'total_processed': 0,
            'average_processing_time': 30,
            'queue_length': 0
        }
        
    def add_to_queue(self, queue_item: QueueItem) -> int:
        """Add user to queue and return position"""
        self.queue.put(queue_item)
        self.active_users[queue_item.user_id] = queue_item
        self.queue_stats['queue_length'] = self.queue.qsize()
        return self.get_queue_position(queue_item.user_id)
    
    def get_queue_position(self, user_id: int) -> int:
        """Get user's position in queue"""
        position = 1
        temp_queue = PriorityQueue()
        
        # Move items to temp queue while counting
        while not self.queue.empty():
            item = self.queue.get()
            if item.user_id == user_id:
                temp_queue.put(item)
                break
            temp_queue.put(item)
            position += 1
        
        # Restore queue
        while not temp_queue.empty():
            self.queue.put(temp_queue.get())
        
        return position if user_id in self.active_users else -1
    
    def get_estimated_wait_time(self, user_id: int) -> int:
        """Calculate estimated wait time for user"""
        position = self.get_queue_position(user_id)
        if position <= 1:
            return 0
        
        # Estimate based on average processing time and queue position
        avg_time = self.queue_stats['average_processing_time']
        return (position - 1) * avg_time
    
    def get_next_item(self) -> Optional[QueueItem]:
        """Get next item from queue"""
        if self.queue.empty():
            return None
        
        item = self.queue.get()
        self.queue_stats['queue_length'] = self.queue.qsize()
        return item
    
    def update_processing_stats(self, processing_time: int):
        """Update processing statistics"""
        self.queue_stats['total_processed'] += 1
        # Calculate moving average
        total = self.queue_stats['total_processed']
        current_avg = self.queue_stats['average_processing_time']
        self.queue_stats['average_processing_time'] = (current_avg * (total - 1) + processing_time) // total
    
    def remove_user(self, user_id: int):
        """Remove user from active users"""
        if user_id in self.active_users:
            del self.active_users[user_id]
    
    def is_user_in_queue(self, user_id: int) -> bool:
        """Check if user is in queue"""
        return user_id in self.active_users

# Initialize face recognition engine and queue manager
face_engine = FaceEngine(DATABASE_PATH)
queue_manager = QueueManager()

# Database connection handling
def get_db():
    conn = sqlite3.connect(DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    return conn

class FaceSnapBot:
    def __init__(self, token):
        self.token = token
        self.application = ApplicationBuilder().token(token).build()
        self.dispatcher = self.application
        self.user_data = {}
        self.queue_processor_task = None
        self._setup_handlers()
    
    def _setup_handlers(self):
        """Setup all message and command handlers"""
        # Add conversation handler
        conv_handler = ConversationHandler(
            entry_points=[
                CommandHandler('start', self.start), 
                MessageHandler(filters.Regex('^hi$|^hello$|^hey$'), self.start)
            ],
            states={
                NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, self.name)],
                CONTACT: [MessageHandler(filters.CONTACT, self.contact)],
                PHOTO: [MessageHandler(filters.PHOTO, self.photo)],
                PROCESSING: [MessageHandler(filters.TEXT, self.processing)],
                QUEUED: [MessageHandler(filters.TEXT, self.queued_state)],
            },
            fallbacks=[
                CommandHandler('cancel', self.cancel), 
                CommandHandler('status', self.queue_status)
            ],
        )
        
        self.dispatcher.add_handler(conv_handler)
        self.dispatcher.add_handler(CommandHandler('queue', self.queue_status))
        
        # Add error handler
        self.dispatcher.add_error_handler(self.error_handler)
        
        # Initialize queue processor on startup
        self.application.post_init = self.post_init
    
    async def post_init(self, application):
        """Initialize queue processor after application starts"""
        await self.start_queue_processor()
    
    async def start_queue_processor(self):
        """Start the background queue processor"""
        if self.queue_processor_task is None or self.queue_processor_task.done():
            self.queue_processor_task = asyncio.create_task(self.process_queue())
            logger.info("Queue processor started")
    
    async def process_queue(self):
        """Background task to process the queue"""
        while True:
            try:
                if not queue_manager.is_processing:
                    queue_item = queue_manager.get_next_item()
                    
                    if queue_item:
                        queue_manager.is_processing = True
                        queue_manager.current_processor = queue_item.user_id
                        
                        # Update status
                        queue_item.status = QueueStatus.PROCESSING
                        
                        # Notify user that processing has started
                        try:
                            await self.application.bot.send_message(
                                chat_id=queue_item.chat_id,
                                text="Your request is now being processed! Searching for your photos..."
                            )
                        except Exception as e:
                            logger.error(f"Failed to send processing notification: {e}")
                        
                        # Process the user's request
                        start_time = time.time()
                        await self.process_user_verification(queue_item)
                        processing_time = int(time.time() - start_time)
                        
                        # Update stats and cleanup
                        queue_manager.update_processing_stats(processing_time)
                        queue_manager.remove_user(queue_item.user_id)
                        queue_manager.is_processing = False
                        queue_manager.current_processor = None
                        
                        # Brief pause before next processing
                        await asyncio.sleep(1)
                    else:
                        # No items in queue, wait before checking again
                        await asyncio.sleep(5)
                else:
                    # Already processing, wait
                    await asyncio.sleep(2)
                    
            except Exception as e:
                logger.error(f"Error in queue processor: {e}")
                queue_manager.is_processing = False
                queue_manager.current_processor = None
                await asyncio.sleep(5)
    
    async def start(self, update: Update, context: CallbackContext) -> int:
        """Start the conversation and ask for the user's name."""
        user = update.effective_user
        
        # Check if user is already in queue
        if queue_manager.is_user_in_queue(user.id):
            position = queue_manager.get_queue_position(user.id)
            wait_time = queue_manager.get_estimated_wait_time(user.id)
            await update.message.reply_text(
                f'You are already in the queue at position {position}. '
                f'Estimated wait time: {wait_time // 60} minutes {wait_time % 60} seconds. '
                f'Please wait for your turn.'
            )
            return QUEUED
        
        await update.message.reply_text(
            f'Hi {user.first_name}! I am the FaceSnap verification bot. '
            'I can help you find your photos from events you have attended.\n\n'
            'Please tell me your name so I can look you up.'
        )
        return NAME

    async def help_command(self, update: Update, context: CallbackContext) -> None:
        """Send a message when the command /help is issued."""
        await update.message.reply_text(
            'Hello! Send me a selfie and I will find your photos from events.\n\n'
            'Commands:\n'
            '/start - Begin verification process\n'
            '/queue - Check queue status\n'
            '/cancel - Cancel current operation\n'
            '/help - Show this help message'
        )
    
    async def queue_status(self, update: Update, context: CallbackContext) -> None:
        """Show queue status to user"""
        user_id = update.effective_user.id
        
        if queue_manager.is_user_in_queue(user_id):
            position = queue_manager.get_queue_position(user_id)
            wait_time = queue_manager.get_estimated_wait_time(user_id)
            
            if queue_manager.current_processor == user_id:
                status_msg = "Your request is currently being processed!"
            else:
                status_msg = (
                    f"Queue Status:\n"
                    f"Your position: {position}\n"
                    f"Estimated wait time: {wait_time // 60}m {wait_time % 60}s\n"
                    f"Total queue length: {queue_manager.queue_stats['queue_length']}"
                )
        else:
            status_msg = (
                f"Queue Status:\n"
                f"You are not in the queue.\n"
                f"Current queue length: {queue_manager.queue_stats['queue_length']}\n"
                f"Average processing time: {queue_manager.queue_stats['average_processing_time']}s"
            )
        
        await update.message.reply_text(status_msg)
    
    async def name(self, update: Update, context: CallbackContext) -> int:
        """Store the user's name and ask for contact."""
        user_name = update.message.text
        context.user_data['name'] = user_name
        
        await update.message.reply_text(
            f'Thanks, {user_name}! For verification, please share your contact.',
            reply_markup=ReplyKeyboardMarkup([[KeyboardButton("Share Contact", request_contact=True)]], one_time_keyboard=True)
        )
        return CONTACT
    
    async def contact(self, update: Update, context: CallbackContext) -> int:
        """Store the user's phone number and ask for a selfie."""
        contact = update.message.contact
        context.user_data['phone'] = contact.phone_number
        
        await update.message.reply_text(
            'Thanks for sharing your contact! Now, please send me a close-up selfie photo so I can verify your identity.',
            reply_markup=ReplyKeyboardRemove()
        )
        return PHOTO
    
    async def photo(self, update: Update, context: CallbackContext) -> int:
        """Handle the user's selfie photo and add to queue."""
        user = update.effective_user
        photo_file = await update.message.photo[-1].get_file()
        
        # Create directory for selfies if it doesn't exist
        selfie_dir = os.path.join(SELFIES_FOLDER, 'telegram')
        os.makedirs(selfie_dir, exist_ok=True)
        
        # Generate a unique filename for the selfie
        selfie_filename = f"{uuid.uuid4()}.jpg"
        selfie_path = os.path.join(selfie_dir, selfie_filename)
        
        # Download the photo
        await photo_file.download_to_drive(selfie_path)
        
        # Create queue item
        queue_item = QueueItem(
            user_id=user.id,
            chat_id=update.effective_chat.id,
            priority=1,  # Normal priority
            created_at=datetime.now(),
            user_data=context.user_data.copy(),
            selfie_path=selfie_path
        )
        
        # Add to queue
        position = queue_manager.add_to_queue(queue_item)
        wait_time = queue_manager.get_estimated_wait_time(user.id)
        
        # Start queue processor if not running
        await self.start_queue_processor()
        
        if position == 1 and not queue_manager.is_processing:
            await update.message.reply_text(
                'Photo received! Processing your verification now...'
            )
        else:
            await update.message.reply_text(
                f'Photo received and added to queue!\n'
                f'Your position: {position}\n'
                f'Estimated wait time: {wait_time // 60} minutes {wait_time % 60} seconds\n\n'
                f'I will notify you when it is your turn and when I start sending your photos!'
            )
        
        return QUEUED
    
    async def queued_state(self, update: Update, context: CallbackContext) -> int:
        """Handle messages while user is in queue."""
        user_id = update.effective_user.id
        
        if not queue_manager.is_user_in_queue(user_id):
            await update.message.reply_text(
                "Your processing has completed. Send 'hi' or /start to begin a new verification."
            )
            return ConversationHandler.END
        
        if queue_manager.current_processor == user_id:
            await update.message.reply_text(
                "Your request is currently being processed! Please wait for your photos..."
            )
        else:
            position = queue_manager.get_queue_position(user_id)
            wait_time = queue_manager.get_estimated_wait_time(user_id)
            await update.message.reply_text(
                f"You are still in queue at position {position}.\n"
                f"Estimated wait time: {wait_time // 60}m {wait_time % 60}s\n"
                f"I will notify you when it is your turn!"
            )
        
        return QUEUED
    
    async def process_user_verification(self, queue_item: QueueItem):
        """Process user verification from queue item"""
        try:
            user_data = queue_item.user_data
            selfie_path = queue_item.selfie_path
            chat_id = queue_item.chat_id
            user_id = queue_item.user_id
            
            # Update status
            queue_item.status = QueueStatus.PROCESSING
            
            # Process the selfie for all events
            db = get_db()
            cursor = db.cursor()
            
            # Get all events
            cursor.execute('SELECT id FROM events')
            events = cursor.fetchall()
            
            matches_found = False
            matched_events = []
            
            for event in events:
                event_id = event['id']
                # Verify the user's face
                verification_result = face_engine.verify_user(selfie_path, event_id)
                
                if verification_result['success']:
                    # User verified successfully
                    cluster_id = verification_result['cluster_id']
                    confidence = verification_result['confidence']
                    
                    # Get event details
                    cursor.execute('SELECT name FROM events WHERE id = ?', (event_id,))
                    event_result = cursor.fetchone()
                    if not event_result:
                        continue
                    event_name = event_result['name']
                    
                    # Get total count of matched images
                    cursor.execute(
                        "SELECT COUNT(*) as total FROM face_crops WHERE cluster_id = ?",
                        (cluster_id,)
                    )
                    total_result = cursor.fetchone()
                    total_images = total_result['total'] if total_result else 0
                    
                    if total_images > 0:
                        # Send confirmation message
                        await self.application.bot.send_message(
                            chat_id=chat_id,
                            text=(
                                f'Match found in event: {event_name} with {confidence:.1%} confidence!\n'
                                f'Found {total_images} photos of you. Starting to send them now...'
                            )
                        )
                        
                        # Update status to sending
                        queue_item.status = QueueStatus.SENDING
                        
                        # Send the matched images (maintaining current speed)
                        await self.send_matched_images_from_queue(chat_id, event_id, cluster_id)
                        
                        # Log the access
                        self.log_telegram_access(user_id, event_id, cluster_id, db)
                        
                        matches_found = True
                        matched_events.append({
                            'event_id': event_id,
                            'event_name': event_name,
                            'cluster_id': cluster_id,
                            'confidence': confidence,
                            'total_images': total_images
                        })
            
            if not matches_found:
                await self.application.bot.send_message(
                    chat_id=chat_id,
                    text=(
                        'Sorry, I could not find any matches for your face in our database. '
                        'Please try again with a clearer selfie, or you might not be in our system yet.'
                    )
                )
            
            # Save user data to JSON
            await self.save_user_data(user_id, user_data, selfie_path, matched_events)
            
            # Mark as completed
            queue_item.status = QueueStatus.COMPLETED
            db.close()
            
        except Exception as e:
            logger.error(f"Error processing user verification for user {queue_item.user_id}: {e}")
            queue_item.status = QueueStatus.FAILED
            try:
                await self.application.bot.send_message(
                    chat_id=queue_item.chat_id,
                    text="Sorry, there was an error processing your request. Please try again later."
                )
            except Exception as send_error:
                logger.error(f"Failed to send error message: {send_error}")
    
    async def send_matched_images_from_queue(self, chat_id, event_id, cluster_id):
        """Send matched images from queue processing (maintains current speed)"""
        db = get_db()
        cursor = db.cursor()
        
        # Get ALL face crops for this cluster
        face_crops = cursor.execute(
            "SELECT file_path, image_id FROM face_crops WHERE cluster_id = ? ORDER BY id",
            (cluster_id,)
        ).fetchall()
        
        if not face_crops:
            await self.application.bot.send_message(chat_id, 'No images found for this match.')
            db.close()
            return
        
        total_images = len(face_crops)
        await self.application.bot.send_message(
            chat_id, f'Preparing to send {total_images} photos from this event...'
        )
        
        # Track sent images and errors
        sent_count = 0
        error_count = 0
        batch_size = 5
        delay_between_batches = 2
        delay_between_images = 0.5
        
        # Process images in batches (same as current implementation)
        for i in range(0, len(face_crops), batch_size):
            batch = face_crops[i:i + batch_size]
            batch_num = (i // batch_size) + 1
            total_batches = (len(face_crops) + batch_size - 1) // batch_size
            
            if total_batches > 1:
                await self.application.bot.send_message(
                    chat_id, f'Sending batch {batch_num}/{total_batches}...'
                )
            
            for face_crop in batch:
                try:
                    image_id = face_crop['image_id']
                    original_image = cursor.execute(
                        "SELECT file_path FROM images WHERE id = ?",
                        (image_id,)
                    ).fetchone()
                    
                    if original_image:
                        file_path = os.path.join('static', original_image['file_path'])
                        if os.path.exists(file_path):
                            success = await self.send_single_image_to_chat(chat_id, file_path)
                            if success:
                                sent_count += 1
                            else:
                                error_count += 1
                        else:
                            logger.warning(f"Image file not found: {file_path}")
                            error_count += 1
                    else:
                        logger.warning(f"No original image found for image_id: {image_id}")
                        error_count += 1
                    
                    if delay_between_images > 0:
                        await asyncio.sleep(delay_between_images)
                        
                except Exception as e:
                    logger.error(f"Error processing image {image_id}: {e}")
                    error_count += 1
            
            if i + batch_size < len(face_crops) and delay_between_batches > 0:
                await asyncio.sleep(delay_between_batches)
        
        # Send completion summary
        summary_message = f'Completed! Successfully sent {sent_count}/{total_images} photos.'
        if error_count > 0:
            summary_message += f'\n{error_count} photos could not be sent due to errors.'
        
        await self.application.bot.send_message(chat_id, summary_message)
        await self.application.bot.send_message(chat_id, THANK_YOU_MESSAGE)
        db.close()
    
    async def send_single_image_to_chat(self, chat_id, file_path):
        """Send a single image to specific chat (for queue processing)"""
        try:
            logging.info(f"Attempting to send photo from path: {file_path}")
            
            file_size = os.path.getsize(file_path)
            max_file_size = 10 * 1024 * 1024  # 10 MB limit
            
            if file_size > max_file_size:
                logging.warning(f"File size ({file_size / (1024 * 1024):.2f} MB) exceeds limit. Processing: {file_path}")
                success = await self.send_compressed_image_to_chat(chat_id, file_path)
                return success
            else:
                success = await self.send_optimized_image_to_chat(chat_id, file_path)
                return success
                
        except Exception as e:
            logging.error(f"Error sending image {file_path}: {e}")
            return False
    
    async def send_optimized_image_to_chat(self, chat_id, file_path):
        """Send optimized image to specific chat"""
        try:
            from PIL import Image
            import io
            
            img = Image.open(file_path)
            width, height = img.size
            max_dim = 1280
            
            if width > max_dim or height > max_dim:
                if width > height:
                    new_width = max_dim
                    new_height = int(height * (max_dim / width))
                else:
                    new_height = max_dim
                    new_width = int(width * (max_dim / height))
                
                img = img.resize((new_width, new_height), Image.LANCZOS)
                
                bio = io.BytesIO()
                img.save(bio, format='JPEG', quality=85, optimize=True)
                bio.seek(0)
                
                await self.application.bot.send_photo(chat_id=chat_id, photo=bio)
                logging.info(f"Resized and sent photo: {file_path} to {new_width}x{new_height}")
            else:
                await self.application.bot.send_photo(chat_id=chat_id, photo=open(file_path, 'rb'))
                logging.info(f"Sent original photo: {file_path}")
            
            return True
            
        except Exception as e:
            logging.error(f"Error optimizing image {file_path}: {e}")
            return False
    
    async def send_compressed_image_to_chat(self, chat_id, file_path):
        """Send compressed image to specific chat"""
        try:
            from PIL import Image
            import io
            
            img = Image.open(file_path)
            max_dim = 800
            width, height = img.size
            
            if width > max_dim or height > max_dim:
                if width > height:
                    new_width = max_dim
                    new_height = int(height * (max_dim / width))
                else:
                    new_height = max_dim
                    new_width = int(width * (max_dim / height))
                
                img = img.resize((new_width, new_height), Image.LANCZOS)
            
            bio = io.BytesIO()
            img.save(bio, format='JPEG', quality=60, optimize=True)
            bio.seek(0)
            
            if bio.getbuffer().nbytes <= 10 * 1024 * 1024:
                await self.application.bot.send_photo(chat_id=chat_id, photo=bio)
                logging.info(f"Sent compressed photo: {file_path}")
                return True
            else:
                logging.warning(f"Even compressed image is too large: {file_path}")
                await self.application.bot.send_message(
                    chat_id, "Skipped one very large photo that could not be compressed enough for Telegram."
                )
                return False
                
        except Exception as e:
            logging.error(f"Error compressing image {file_path}: {e}")
            return False

    async def save_user_data(self, user_id, user_data, selfie_path, matched_events):
        """Save user data to JSON file"""
        try:
            user_info = {
                'user_id': user_id,
                'provided_name': user_data.get('name'),
                'phone_number': user_data.get('phone'),
                'selfie_path': selfie_path,
                'request_time': datetime.now().isoformat(),
                'matched_events': matched_events
            }
            
            user_data_dir = 'user_data'
            os.makedirs(user_data_dir, exist_ok=True)
            
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            json_filename = f"user_{user_id}_{timestamp}.json"
            json_path = os.path.join(user_data_dir, json_filename)
            
            with open(json_path, 'w') as json_file:
                json.dump(user_info, json_file, indent=4)
            
            logger.info(f"User data saved to {json_path}")
        except Exception as e:
            logger.error(f"Error saving user data: {e}")

    async def handle_text(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle any text message."""
        await update.message.reply_text("I only process photos. Please send me a photo.")
    
    def log_telegram_access(self, telegram_user_id, event_id, cluster_id, db):
        """Log the access via Telegram."""
        try:
            cursor = db.cursor()
            cursor.execute(
                'INSERT INTO access_logs (user_id, event_id, cluster_id, access_time, ip_address, access_method) VALUES (?, ?, ?, ?, ?, ?)',
                (telegram_user_id, event_id, cluster_id, datetime.now().isoformat(), 'telegram', 'telegram_bot')
            )
            db.commit()
        except sqlite3.Error as e:
            logger.error(f"Database error logging access: {e}")
    
    async def processing(self, update: Update, context: CallbackContext) -> int:
        """Handle any messages during processing."""
        await update.message.reply_text('I am still processing your request. Please wait...')
        return PROCESSING
    
    async def cancel(self, update: Update, context: CallbackContext) -> int:
        """Cancel the conversation and remove from queue."""
        user_id = update.effective_user.id
        
        # Remove from queue if present
        if queue_manager.is_user_in_queue(user_id):
            queue_manager.remove_user(user_id)
            await update.message.reply_text('Your request has been cancelled and removed from the queue. Send "hi" to start again.')
        else:
            await update.message.reply_text('Verification cancelled. Send "hi" to start again.')
        
        return ConversationHandler.END
    
    async def error_handler(self, update: Update, context: CallbackContext):
        """Handle errors in the dispatcher."""
        logger.error(f"Error: {context.error} - Update: {update}")
        if update and update.message:
            try:
                await update.message.reply_text('Sorry, something went wrong. Please try again later.')
            except Exception as e:
                logging.error(f"Could not send error message: {e}")
    
    async def start_bot(self):
        """Start the bot with simplified approach"""
        logger.info("Bot started with queue system. Press Ctrl+C to stop.")
        
        # The queue processor will be started via post_init
        # Just run the polling - the framework handles the event loop
        await self.application.run_polling(drop_pending_updates=True)

def main():
    # Get the token from configuration
    if not TELEGRAM_BOT_TOKEN:
        logger.error("No token provided. Set the TELEGRAM_BOT_TOKEN environment variable.")
        return
    
    # Create and start the bot
    bot = FaceSnapBot(TELEGRAM_BOT_TOKEN)
    asyncio.run(bot.start_bot())

if __name__ == '__main__':
    main()