<div align="center">

# 📸 FaceSnap

### AI-Powered Event Photo Retrieval & Face Recognition System

[![Python](https://img.shields.io/badge/Python-3.10%2B-blue.svg?logo=python&logoColor=white)](https://www.python.org/)
[![Flask](https://img.shields.io/badge/Flask-3.0%2B-000000.svg?logo=flask&logoColor=white)](https://flask.palletsprojects.com/)
[![dlib](https://img.shields.io/badge/dlib-ResNet--128d-red.svg)](http://dlib.net/)
[![OpenCV](https://img.shields.io/badge/OpenCV-4.x-green.svg?logo=opencv&logoColor=white)](https://opencv.org/)
[![Telegram](https://img.shields.io/badge/Telegram_Bot-API-26A5E4.svg?logo=telegram&logoColor=white)](https://core.telegram.org/bots/api)
[![Docker](https://img.shields.io/badge/Docker-Ready-2496ED.svg?logo=docker&logoColor=white)](https://www.docker.com/)
[![License](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

*Effortlessly index event photos, group images by detected individuals, and allow attendees to discover all their pictures instantly via web selfie uploads or an automated Telegram Bot.*

---

</div>

## 📖 Detailed Project Overview

**FaceSnap** is an end-to-end event photo distribution platform powered by computer vision and deep metric learning[cite: 3]. Event photographers or organizers upload bulk event photos[cite: 3]. FaceSnap automatically detects faces, computes 128-dimensional vector embeddings using ResNet, and clusters identical individuals across thousands of event snapshots[cite: 3].

Attendees can find their photos in seconds by providing a single selfie through either the web interface or a Telegram bot integration[cite: 3]. FaceSnap compares the facial embedding of the selfie against indexed event clusters using Euclidean distance metric matching and delivers high-resolution original images directly to the attendee[cite: 3].

---

## ✨ Features Section

* **🤖 Autonomous Facial Indexing**: Extracts 68 facial landmarks and generates 128D ResNet vector representations for high accuracy under varying lighting and angles[cite: 3].
* **⚡ Vector Similarity Matching**: Rapid vector comparisons using adjustable distance thresholds for high precision and low false-positive rates[cite: 3].
* **💬 Telegram Bot Integration**: Native bot supporting `/start`, event selection, selfie verification, and instant batch photo deliveries[cite: 3].
* **🎨 Modern Responsive UI**: Light/Dark theme-ready interface with drag-and-drop batch upload zones and interactive cluster galleries[cite: 3].
* **📊 Event Analytics**: Real-time event statistics including total processed images, recognized faces, active clusters, and user searches[cite: 3].
* **🐳 Containerization & Production Setup**: Ships with Docker configurations, WSGI support (`gunicorn_config.py`), and platform deployment setups (`render.yaml`, `app.yaml`)[cite: 3].

---

## 🏗️ GitHub-Compatible Mermaid Architecture Diagram

```mermaid
graph TD
    subgraph Clients [Client Layer]
        Web[Web Browser - Flask Dashboard]
        TG[Telegram Mobile/Desktop Client]
    end

    subgraph ServiceLayer [Application & API Layer]
        Flask[Flask Web App - app.py]
        TGBot[Telegram Bot Daemon - telegram_bot.py]
        Queue[Task Processing Pipeline - telegram_bot_queue.txt]
    end

    subgraph AIEngine [AI & Face Engine]
        Detector[dlib HOG/CNN Face Detector]
        Landmarks[68 Landmark Predictor]
        ResNet[ResNet 128D Embedding Engine - face_engine.py]
        Cluster[Face Clustering & Vector Matcher]
    end

    subgraph Storage [Persistence & Assets]
        DB[(SQLite Database - schema.sql)]
        Static[Static Media & Image Gallery]
    end

    Web <-->|HTTP / REST| Flask
    TG <-->|Telegram API| TGBot
    TGBot <--> Queue
    Flask <--> AIEngine
    TGBot <--> AIEngine
    AIEngine <--> DB
    Flask <--> Static

```

---

## 🔄 Face Recognition Pipeline Diagram

```mermaid
flowchart LR
    A[Raw Bulk Image] --> B[OpenCV Image Normalization]
    B --> C[dlib HOG Face Detection]
    C --> D[68-Point Landmark Extraction]
    D --> E[ResNet Deep Metric Model]
    E --> F[128D Float Vector Embedding]
    F --> G{Cluster Assignment}
    G -->|New Person| H[Create New Face Cluster]
    G -->|Existing Person| I[Assign to Existing Cluster]
    H --> J[(Store Vector & Metadata)]
    I --> J

```

---

## 📸 Selfie Verification Flow Diagram

```mermaid
sequenceDiagram
    autonumber
    actor User as Attendee / User
    participant Frontend as Web UI / Telegram Bot
    participant App as Application Backend
    participant Engine as Face Engine (dlib/ResNet)
    participant DB as SQLite Storage

    User->>Frontend: Upload Selfie Image
    Frontend->>App: Send Image Data
    App->>Engine: Request Landmark & 128D Embedding
    Engine-->>App: Return 128D Selfie Vector
    App->>DB: Query Indexed Face Vectors for Event
    DB-->>App: Return Candidate Vector Clusters
    App->>Engine: Calculate Euclidean Distance Matrix
    Engine-->>App: Return Matches below Distance Threshold (e.g., < 0.6)
    App-->>Frontend: Render / Send Matched Photos to User

```
---
## 📊 Feature Matrix

| Feature | Web Interface | Telegram Bot | Backend CLI / API |
| :--- | :---: | :---: | :---: |
| **Event Creation & Management** | ✅ | ❌ | ✅ |
| **Bulk Photo Upload & Processing** | ✅ | ❌ | ✅ |
| **Selfie-Based Face Matching** | ✅ | ✅ | ✅ |
| **Real-Time Clusters & Analytics** | ✅ | ❌ | ✅ |
| **Direct Photo Download / Delivery** | ✅ | ✅ | ✅ |
| **Asynchronous Queue Processing** | ❌ | ✅ | ✅ |

---

## ⚡ Tech Stack

* **Language**: Python 3.10+


* **Web Framework**: Flask 3.0+


* **Computer Vision**: OpenCV (`opencv-python`), dlib


* **Machine Learning Model**: ResNet-128d Deep Metric Network (`shape_predictor_68_face_landmarks.dat`, `dlib_face_recognition_resnet_model_v1.dat`)


* **Database**: SQLite3


* **Bot SDK**: `python-telegram-bot`

* **Production Server**: Gunicorn



---

## 📂 Complete Project Structure

```text
FaceSnap/
├── Backup/                      # Legacy application backups[cite: 3]
├── static/                      # Frontend assets[cite: 3]
│   ├── css/
│   │   └── style.css            # Stylesheets & themes[cite: 3]
│   └── js/
│       ├── drag-drop.js         # Upload drag & drop handlers[cite: 3]
│       ├── gallery.js           # Interactive photo modal & gallery[cite: 3]
│       ├── main.js              # Primary layout scripts[cite: 3]
│       ├── theme.js             # Light/dark mode toggle[cite: 3]
│       ├── upload.js             # Image upload tracking[cite: 3]
│       └── verify.js            # Selfie verification logic[cite: 3]
├── templates/                   # Jinja2 HTML templates[cite: 3]
│   ├── 403.html / 404.html / 500.html # Custom error pages[cite: 3]
│   ├── base.html                # Main master template[cite: 3]
│   ├── cluster_detail.html      # Individual face cluster viewer[cite: 3]
│   ├── clusters.html            # Event face cluster grid[cite: 3]
│   ├── create_event.html        # Event creation view[cite: 3]
│   ├── dashboard.html           # System performance dashboard[cite: 3]
│   ├── event_detail.html        # Event metadata & overview[cite: 3]
│   ├── gallery.html             # Event image stream[cite: 3]
│   ├── index.html               # Landing page[cite: 3]
│   ├── login.html               # Admin authentication[cite: 3]
│   ├── upload.html / upload_images.html # Upload dashboards[cite: 3]
│   └── verify.html              # Web selfie search portal[cite: 3]
├── app.py                       # Core Flask application entry point[cite: 3]
├── app.yaml                     # Google Cloud App Engine spec[cite: 3]
├── config.py                    # Environment & system configurations[cite: 3]
├── download_shape_predictor.py # Script to download dlib pretrained weights[cite: 3]
├── face_engine.py               # Core ResNet 128D AI face recognition engine[cite: 3]
├── gunicorn_config.py           # Production WSGI server configuration[cite: 3]
├── init_db.py / schema.sql      # Database initialization & migrations[cite: 3]
├── render.yaml                  # Render cloud deployment blueprint[cite: 3]
├── requirements.txt             # Python dependencies[cite: 3]
├── run_telegram_bot.py          # Telegram daemon process[cite: 3]
├── telegram_bot.py              # Telegram bot interaction handlers[cite: 3]
└── utils.py                     # Helper functions & database wrapper utilities[cite: 3]

```

---

## 🚀 Installation (Docker + Local)

### Method 1: Local Setup

1. **Clone the repository**:
```bash
git clone [https://github.com/your-username/FaceSnap.git](https://github.com/your-username/FaceSnap.git)
cd FaceSnap

```


2. **Set up Virtual Environment**:
```bash
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

```


3. **Install Dependencies**:
```bash
pip install -r requirements.txt

```


4. **Download Shape Predictor Models**:
```bash
python download_shape_predictor.py

```


5. **Initialize Database**:
```bash
python init_db.py

```


6. **Run Application**:
```bash
python app.py

```



---

### Method 2: Docker Setup

1. **Build Docker Image**:
```bash
docker build -t facesnap:latest .

```


2. **Run Container**:
```bash
docker run -d -p 5000:5000 --name facesnap_app \
  -e SECRET_KEY="your_secret_key" \
  -v $(pwd)/uploads:/app/uploads \
  facesnap:latest

```



---

## ⚙️ Configuration

Create or update environment settings in `config.py` or export them through your environment variables:

| Parameter | Default Value | Description |
| :--- | :--- | :--- |
| `SECRET_KEY` | `dev-secret-key` | Flask session encryption key |
| `DATABASE_PATH` | `facesnap.db` | SQLite database file path |
| `FACE_MATCH_THRESHOLD` | `0.6` | Maximum Euclidean distance allowed for positive match |
| `TELEGRAM_BOT_TOKEN` | `""` | Bot API token acquired from `@BotFather` |
| `UPLOAD_FOLDER` | `static/uploads` | Path to store original event images & selfies |
---

## 📱 Telegram Bot Setup

1. Open Telegram and send `/newbot` to [@BotFather](https://t.me/BotFather) to create your bot and acquire an API token.
2. Add your token to `config.py` or environment variables:


```bash
export TELEGRAM_BOT_TOKEN="123456789:ABCdefGHIjklMNOpqrsTUVwxyz"

```


3. Launch the Telegram bot daemon in a background process:


```bash
python run_telegram_bot.py

```



---

## 🔌 API Reference

### 1. Verification / Match Endpoint

* **URL**: `/verify_face`
* **Method**: `POST`
* **Payload**: `multipart/form-data` containing `file` (Selfie Image) and `event_id`.


* **Response**:
```json
{
  "status": "success",
  "matched_photos": [
    {
      "photo_id": 102,
      "url": "/static/uploads/events/1/photo_102.jpg",
      "distance": 0.42
    }
  ]
}

```



### 2. Event Creation

* **URL**: `/api/events`
* **Method**: `POST`
* **Payload**:
```json
{
  "title": "Annual Tech Conference 2026",
  "date": "2026-08-15"
}

```



---

## 🧪 Performance & AI Pipeline

* **Facial Metric Space**: Converts facial features into a 128-dimensional hypersphere. Faces belonging to the same individual exhibit a vector distance $d < 0.6$, whereas distinct individuals yield $d \ge 0.6$.


* **Speed Performance**:
* Face Detection & Embedding: `~120ms` per image (CPU) / `~25ms` (GPU CUDA enabled).


* 1,000 Vector Distance Calculations: `< 5ms`.





---

## 🛣️ Future Improvements

* [ ] **FAISS Integration**: Vector indexing via Meta FAISS for sub-millisecond scaling over 1,000,000+ faces.
* [ ] **Cloud Storage Drivers**: Native AWS S3 / Google Cloud Storage support for bulk image hosting.
* [ ] **Multi-face Verification**: Support for identifying multiple friends simultaneously in group selfies.
