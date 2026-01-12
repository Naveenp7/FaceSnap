# FaceSnap

FaceSnap is a face recognition application built with Flask, featuring image upload, face clustering, verification, and integration with a Telegram bot for selfie processing.

## Features

- **Face Detection and Clustering**: Automatically detect faces in uploaded images and group them into clusters.
- **Image Upload and Gallery**: Upload multiple images and view them in a gallery.
- **Face Verification**: Verify faces against existing clusters.
- **Telegram Bot**: Process selfies sent via Telegram and match them to user profiles.
- **Web Dashboard**: Manage events, view clusters, and monitor uploads.

## Installation

1. Clone the repository:
   ```
   git clone <repository-url>
   cd facesnap
   ```

2. Create a virtual environment:
   ```
   python -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   ```

3. Install dependencies:
   ```
   pip install -r requirements.txt
   ```

4. Download the shape predictor model:
   ```
   python download_shape_predictor.py
   ```

5. Initialize the database:
   ```
   python init_db.py
   ```

## Configuration

- Update `config.py` with your settings, including Telegram bot token if using the bot.
- Configure paths in `config.py` as needed.

## Running the Application

- Start the web app:
  ```
  python app.py
  ```

- Run the Telegram bot:
  ```
  python run_telegram_bot.py
  ```

## Usage

- Access the web interface at `http://localhost:5000`
- Create events, upload images, and view clusters.
- Use the Telegram bot to send selfies for processing.

## Project Structure

- `app.py`: Main Flask application
- `face_engine.py`: Face detection and processing logic
- `telegram_bot.py`: Telegram bot implementation
- `static/`: Static files (CSS, JS, images)
- `templates/`: HTML templates
- `user_data/`: User-specific data files

## Contributing

Contributions are welcome! Please fork the repository and submit a pull request.

## License

This project is licensed under the MIT License.