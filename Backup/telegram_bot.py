import logging
import os
import sqlite3
import uuid
import asyncio
from datetime import datetime
import json
from telegram import Update, ForceReply, ReplyKeyboardMarkup, KeyboardButton, ReplyKeyboardRemove
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, filters, CallbackContext, ConversationHandler, ContextTypes
from face_engine import FaceEngine
from config import TELEGRAM_BOT_TOKEN, DATABASE_PATH, SELFIES_FOLDER

# Configure logging
logging.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO)
logger = logging.getLogger(__name__)

# Define conversation states
NAME, CONTACT, PHOTO, PROCESSING = range(4)

# Initialize face recognition engine
face_engine = FaceEngine(DATABASE_PATH)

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
        
        # Add conversation handler
        conv_handler = ConversationHandler(
            entry_points=[CommandHandler('start', self.start), MessageHandler(filters.Regex('^hi$|^hello$|^hey$'), self.start)],
            states={
                NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, self.name)],
                CONTACT: [MessageHandler(filters.CONTACT, self.contact)],
                PHOTO: [MessageHandler(filters.PHOTO, self.photo)],
                PROCESSING: [MessageHandler(filters.TEXT, self.processing)],
            },
            fallbacks=[CommandHandler('cancel', self.cancel)],
        )
        
        self.dispatcher.add_handler(conv_handler)
        
        # Add error handler
        self.dispatcher.add_error_handler(self.error_handler)
    
    async def start(self, update: Update, context: CallbackContext) -> int:
        """Start the conversation and ask for the user's name."""
        user = update.effective_user
        await update.message.reply_text(
            f'Hi {user.first_name}! I\'m the FaceSnap verification bot. '
            'I can help you find your photos from events you\'ve attended.\n\n'
            'Please tell me your name so I can look you up.'
        )
        return NAME

    async def help_command(self, update: Update, context: CallbackContext) -> None:
        """Send a message when the command /help is issued."""
        await update.message.reply_text('Hello! Send me a selfie and I will find your photos from events.')
    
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
        """Handle the user's selfie photo and process it for verification."""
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
        
        # Store the selfie path in user_data
        context.user_data['selfie_path'] = selfie_path
        
        await update.message.reply_text(
            'Thanks for the selfie! I\'m processing your photo to find matches...'
        )
        
        # Process the selfie for all events (we'll refine this later)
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
                event_name = cursor.fetchone()['name']
                
                # Get total count of matched images
                cursor.execute(
                    "SELECT COUNT(*) as total FROM face_crops WHERE cluster_id = ?",
                    (cluster_id,)
                )
                total_images = cursor.fetchone()['total']
                
                # Send confirmation message
                await update.message.reply_text(
                    f'✅ Match found in event: {event_name} with {confidence:.1%} confidence!\n'
                    f'Found {total_images} photos of you. I\'ll send them all to you now...'
                )
                
                # Send the matched images
                await self.send_matched_images(update, context, event_id, cluster_id)
                
                # Log the access
                self.log_telegram_access(user.id, event_id, cluster_id, db)
                
                matches_found = True
                matched_events.append({
                    'event_id': event_id,
                    'event_name': event_name,
                    'cluster_id': cluster_id,
                    'confidence': confidence,
                    'total_images': total_images
                })
        
        if not matches_found:
            await update.message.reply_text(
                'Sorry, I couldn\'t find any matches for your face in our database. '
                'Please try again with a clearer selfie, or you might not be in our system yet.'
            )
        
        # Save user data to JSON
        user_info = {
            'user_id': user.id,
            'first_name': user.first_name,
            'last_name': user.last_name if user.last_name else None,
            'username': user.username if user.username else None,
            'provided_name': context.user_data['name'],
            'phone_number': context.user_data.get('phone'),
            'selfie_path': context.user_data['selfie_path'],
            'request_time': datetime.now().isoformat(),
            'matched_events': matched_events
        }
        
        # Create user data directory
        user_data_dir = 'user_data'
        os.makedirs(user_data_dir, exist_ok=True)
        
        # Generate unique filename
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        json_filename = f"user_{user.id}_{timestamp}.json"
        json_path = os.path.join(user_data_dir, json_filename)
        
        with open(json_path, 'w') as json_file:
            json.dump(user_info, json_file, indent=4)
        
        logger.info(f"User data saved to {json_path}")
        
        db.close()
        return ConversationHandler.END
    
    async def send_matched_images(self, update: Update, context: CallbackContext, event_id, cluster_id):
        """Send ALL matched images to the user with proper batching and rate limiting."""
        db = get_db()
        cursor = db.cursor()
        
        # Get ALL face crops for this cluster (removed LIMIT)
        face_crops = cursor.execute(
            "SELECT file_path, image_id FROM face_crops WHERE cluster_id = ? ORDER BY id",
            (cluster_id,)
        ).fetchall()
        
        if not face_crops:
            await update.message.reply_text('No images found for this match.')
            db.close()
            return
        
        total_images = len(face_crops)
        await update.message.reply_text(f'Preparing to send {total_images} photos from this event...')
        
        # Track sent images and errors
        sent_count = 0
        error_count = 0
        batch_size = 5  # Send images in batches to avoid overwhelming
        delay_between_batches = 2  # seconds
        delay_between_images = 0.5  # seconds
        
        # Process images in batches
        for i in range(0, len(face_crops), batch_size):
            batch = face_crops[i:i + batch_size]
            batch_num = (i // batch_size) + 1
            total_batches = (len(face_crops) + batch_size - 1) // batch_size
            
            # Send batch progress update
            if total_batches > 1:
                await update.message.reply_text(f'📦 Sending batch {batch_num}/{total_batches}...')
            
            # Process each image in the current batch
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
                            success = await self.send_single_image(update, context, file_path)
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
                    
                    # Small delay between individual images to avoid rate limits
                    if delay_between_images > 0:
                        await asyncio.sleep(delay_between_images)
                        
                except Exception as e:
                    logger.error(f"Error processing image {image_id}: {e}")
                    error_count += 1
            
            # Delay between batches (except for the last batch)
            if i + batch_size < len(face_crops) and delay_between_batches > 0:
                await asyncio.sleep(delay_between_batches)
        
        # Send completion summary
        summary_message = f'✅ Completed! Successfully sent {sent_count}/{total_images} photos.'
        if error_count > 0:
            summary_message += f'\n⚠️ {error_count} photos could not be sent due to errors.'
        
        await update.message.reply_text(summary_message)
        db.close()
    
    async def send_single_image(self, update: Update, context: CallbackContext, file_path):
        """Send a single image with proper error handling and size optimization."""
        try:
            logging.info(f"Attempting to send photo from path: {file_path}")
            
            # Check file size before processing
            file_size = os.path.getsize(file_path)
            max_file_size = 10 * 1024 * 1024  # 10 MB limit for photos
            
            if file_size > max_file_size:
                logging.warning(f"File size ({file_size / (1024 * 1024):.2f} MB) exceeds Telegram's limit. Processing: {file_path}")
                # Try to compress the image
                success = await self.send_compressed_image(update, context, file_path)
                return success
            else:
                # Try to optimize image dimensions
                success = await self.send_optimized_image(update, context, file_path)
                return success
                
        except Exception as e:
            logging.error(f"Error sending image {file_path}: {e}")
            return False
    
    async def send_optimized_image(self, update: Update, context: CallbackContext, file_path):
        """Send image with dimension optimization."""
        try:
            from PIL import Image
            import io
            
            # Open and check image
            img = Image.open(file_path)
            width, height = img.size
            max_dim = 1280  # Telegram recommended max dimension
            
            # Resize if necessary
            if width > max_dim or height > max_dim:
                if width > height:
                    new_width = max_dim
                    new_height = int(height * (max_dim / width))
                else:
                    new_height = max_dim
                    new_width = int(width * (max_dim / height))
                
                img = img.resize((new_width, new_height), Image.LANCZOS)
                
                # Save to buffer
                bio = io.BytesIO()
                img.save(bio, format='JPEG', quality=85, optimize=True)
                bio.seek(0)
                
                await context.bot.send_photo(chat_id=update.effective_chat.id, photo=bio)
                logging.info(f"Resized and sent photo: {file_path} to {new_width}x{new_height}")
            else:
                # Send original if dimensions are fine
                await context.bot.send_photo(chat_id=update.effective_chat.id, photo=open(file_path, 'rb'))
                logging.info(f"Sent original photo: {file_path}")
            
            return True
            
        except Exception as e:
            logging.error(f"Error optimizing image {file_path}: {e}")
            return False
    
    async def send_compressed_image(self, update: Update, context: CallbackContext, file_path):
        """Send heavily compressed version of large images."""
        try:
            from PIL import Image
            import io
            
            img = Image.open(file_path)
            
            # Aggressive compression for large files
            max_dim = 800  # Smaller max dimension
            width, height = img.size
            
            if width > max_dim or height > max_dim:
                if width > height:
                    new_width = max_dim
                    new_height = int(height * (max_dim / width))
                else:
                    new_height = max_dim
                    new_width = int(width * (max_dim / height))
                
                img = img.resize((new_width, new_height), Image.LANCZOS)
            
            # Compress with lower quality
            bio = io.BytesIO()
            img.save(bio, format='JPEG', quality=60, optimize=True)
            bio.seek(0)
            
            # Check if compressed size is acceptable
            if bio.getbuffer().nbytes <= 10 * 1024 * 1024:
                await context.bot.send_photo(chat_id=update.effective_chat.id, photo=bio)
                logging.info(f"Sent compressed photo: {file_path}")
                return True
            else:
                logging.warning(f"Even compressed image is too large: {file_path}")
                await update.message.reply_text(f"⚠️ Skipped one very large photo that couldn't be compressed enough for Telegram.")
                return False
                
        except Exception as e:
            logging.error(f"Error compressing image {file_path}: {e}")
            return False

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
        await update.message.reply_text('I\'m still processing your request. Please wait...')
        return PROCESSING
    
    async def cancel(self, update: Update, context: CallbackContext) -> int:
        """Cancel the conversation."""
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
        """Start the bot."""
        logger.info("Bot started. Press Ctrl+C to stop.")
        await self.application.run_polling()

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