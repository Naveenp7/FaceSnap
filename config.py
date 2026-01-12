import os

# Telegram Bot Configuration
TELEGRAM_BOT_TOKEN = os.environ.get('TELEGRAM_BOT_TOKEN', '')

# Database Configuration
DATABASE_PATH = 'instance/facesnap.sqlite'

# File Storage Paths
UPLOAD_FOLDER = 'static/uploads'
FACES_FOLDER = 'static/faces'
SELFIES_FOLDER = 'static/selfies'
QRCODES_FOLDER = 'static/qrcodes'

# Face Recognition Settings
FACE_SIMILARITY_THRESHOLD = 0.5  # Lower values are more strict
FACE_DETECTION_MODEL = 'hog'  # 'hog' or 'cnn'
MAX_WORKERS = 4  # Number of parallel workers for face processing