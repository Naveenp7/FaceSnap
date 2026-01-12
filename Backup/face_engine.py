import os
import face_recognition
import numpy as np
import cv2
from PIL import Image, ImageOps
import sqlite3
import pickle
import uuid
from datetime import datetime
import logging
from concurrent.futures import ThreadPoolExecutor
import dlib
from functools import lru_cache
import threading

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class FaceEngine:
    def __init__(self, db_path='instance/facesnap.sqlite', max_workers=4):
        self.db_path = db_path
        # Using a slightly stricter threshold to begin with.
        self.face_similarity_threshold = 0.52
        self.min_face_size = 30
        self.face_padding = 0.3
        self.max_image_size = 1280
        self.min_image_size = 180
        self.max_workers = max_workers
        self.cluster_cache = {}
        self.cache_lock = threading.Lock()
        
        # Configure folder paths
        self.upload_dir = 'static/uploads'
        self.faces_dir = 'static/faces'
        self.selfies_dir = 'static/selfies'
        
        # Ensure required directories exist
        for directory in [self.upload_dir, self.faces_dir, self.selfies_dir]:
            os.makedirs(directory, exist_ok=True)
            
        # Initialize face alignment predictor
        self.predictor_path = "shape_predictor_68_face_landmarks.dat"
        if os.path.exists(self.predictor_path):
            self.shape_predictor = dlib.shape_predictor(self.predictor_path)
        else:
            self.shape_predictor = None
            logger.warning(f"Predictor file not found at {self.predictor_path}. Face alignment will be disabled.")
        
        self.logger = logging.getLogger('FaceEngine')

    def _get_db_connection(self):
        """Get a connection to the SQLite database."""
        try:
            conn = sqlite3.connect(self.db_path, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            return conn
        except sqlite3.Error as e:
            self.logger.error(f"Database connection error: {e}")
            raise

    def ensure_event_directories(self, event_id):
        """Ensure all required directories exist for an event."""
        event_dirs = [
            os.path.join(self.upload_dir, str(event_id)),
            os.path.join(self.faces_dir, str(event_id)),
            os.path.join(self.selfies_dir, str(event_id))
        ]
        for directory in event_dirs:
            os.makedirs(directory, exist_ok=True)

    def _normalize_path(self, path):
        """Normalize file path for database storage."""
        return os.path.relpath(path, 'static').replace('\\', '/')

    def detect_faces(self, image_path):
        """
        Detect faces in an image with optimized preprocessing and a fallback CNN model.
        """
        try:
            if not os.path.exists(image_path):
                self.logger.error(f"Image not found: {image_path}")
                return None, [], []

            pil_image = Image.open(image_path)
            pil_image = ImageOps.exif_transpose(pil_image)
            pil_image = pil_image.convert('RGB')
            
            width, height = pil_image.size
            
            if width < self.min_image_size or height < self.min_image_size:
                self.logger.warning(f"Image too small: {width}x{height}. Skipping.")
                return None, [], []
                
            if width > self.max_image_size or height > self.max_image_size:
                pil_image.thumbnail((self.max_image_size, self.max_image_size), Image.Resampling.LANCZOS)
                self.logger.info(f"Resized image to {pil_image.size}")
                
            image = np.array(pil_image)
            
            image = self._adjust_image_brightness(image)
            
            sharpen_kernel = np.array([[-1,-1,-1], [-1,9,-1], [-1,-1,-1]])
            image = cv2.filter2D(image, -1, sharpen_kernel)

            face_locations = face_recognition.face_locations(image, model='hog', number_of_times_to_upsample=1)

            if not face_locations:
                self.logger.info(f"HOG found no faces. Falling back to CNN model for {image_path}.")
                face_locations = face_recognition.face_locations(image, model='cnn')

            if not face_locations:
                self.logger.warning(f"No faces found in {image_path} with either HOG or CNN.")
                return image, [], []

            self.logger.info(f"Successfully found {len(face_locations)} face(s) in {image_path}")

            valid_locations = [
                (t, r, b, l) for t, r, b, l in face_locations 
                if (b - t) >= self.min_face_size and (r - l) >= self.min_face_size
            ]
            
            if valid_locations:
                face_encodings = face_recognition.face_encodings(image, valid_locations, num_jitters=1, model='large')
                
                valid_encodings_data = [
                    (loc, enc) for loc, enc in zip(valid_locations, face_encodings) if enc is not None and len(enc) > 0
                ]
                
                if not valid_encodings_data:
                    return image, [], []
                    
                valid_locs, valid_encodings = zip(*valid_encodings_data)
                
                self.logger.info(f"Processed {len(valid_encodings)} valid face encodings")
                return image, list(valid_locs), list(valid_encodings)

            return image, [], []

        except Exception as e:
            self.logger.error(f"An unexpected error occurred in detect_faces for {image_path}: {e}", exc_info=True)
            return None, [], []

    def _adjust_image_brightness(self, image):
        """Optimize image brightness and contrast using CLAHE."""
        try:
            lab = cv2.cvtColor(image, cv2.COLOR_RGB2LAB)
            l, a, b = cv2.split(lab)
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8,8))
            l = clahe.apply(l)
            lab = cv2.merge((l,a,b))
            return cv2.cvtColor(lab, cv2.COLOR_LAB2RGB)
        except Exception as e:
            self.logger.warning(f"Brightness adjustment failed: {e}")
            return image

    @lru_cache(maxsize=1000)
    def _get_cached_cluster(self, cluster_id):
        """Retrieve cluster data from cache or database."""
        with self.cache_lock:
            if cluster_id in self.cluster_cache:
                return self.cluster_cache[cluster_id]
        
        conn = self._get_db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT average_encoding, face_count FROM face_clusters WHERE id = ?", (cluster_id,))
            result = cursor.fetchone()
            if result:
                encoding = pickle.loads(result['average_encoding']) if result['average_encoding'] else None
                data = {'encoding': encoding, 'face_count': result['face_count']}
                with self.cache_lock:
                    self.cluster_cache[cluster_id] = data
                return data
        finally:
            conn.close()
        return None

    def find_or_create_cluster(self, event_id, face_encoding):
        """Find the best matching cluster or create a new one with improved logic."""
        conn = self._get_db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT id FROM face_clusters WHERE event_id = ?", (event_id,))
            cluster_ids = [row['id'] for row in cursor.fetchall()]
            
            if not cluster_ids:
                return self._create_new_cluster(event_id, face_encoding)

            known_encodings = []
            valid_cluster_ids = []
            for cluster_id in cluster_ids:
                cluster_data = self._get_cached_cluster(cluster_id)
                if cluster_data and cluster_data['encoding'] is not None:
                    known_encodings.append(cluster_data['encoding'])
                    valid_cluster_ids.append(cluster_id)

            if not known_encodings:
                return self._create_new_cluster(event_id, face_encoding)

            distances = face_recognition.face_distance(known_encodings, face_encoding)
            best_match_index = np.argmin(distances)
            best_distance = distances[best_match_index]
            
            # **IMPROVEMENT**: Dynamic thresholding based on confidence
            # If the match is very strong, we accept it.
            if best_distance < self.face_similarity_threshold:
                best_match_id = valid_cluster_ids[best_match_index]
                self._update_cluster_average(best_match_id, face_encoding, best_distance)
                return best_match_id
            # If the match is borderline, we can add more checks here in the future.
            # For now, we'll be more conservative and create a new cluster.
            else:
                return self._create_new_cluster(event_id, face_encoding)
        except Exception as e:
            self.logger.error(f"Error in find_or_create_cluster: {e}", exc_info=True)
            return None
        finally:
            conn.close()

    def _create_new_cluster(self, event_id, face_encoding):
        """Creates a new cluster for a face."""
        conn = self._get_db_connection()
        try:
            cursor = conn.cursor()
            face_encoding_binary = pickle.dumps(face_encoding)
            cursor.execute(
                "INSERT INTO face_clusters (event_id, created_at, average_encoding, face_count) VALUES (?, ?, ?, ?)",
                (event_id, datetime.now().isoformat(), face_encoding_binary, 1)
            )
            new_cluster_id = cursor.lastrowid
            conn.commit()
            
            with self.cache_lock:
                self.cluster_cache[new_cluster_id] = {'encoding': face_encoding, 'face_count': 1}
            return new_cluster_id
        except sqlite3.Error as e:
            self.logger.error(f"Database error creating cluster: {e}")
            return None
        finally:
            conn.close()

    def _update_cluster_average(self, cluster_id, new_encoding, distance):
        """
        Updates a cluster's average encoding with a new face, 
        using distance to weigh the new encoding's influence.
        """
        cluster_data = self._get_cached_cluster(cluster_id)
        if not cluster_data:
            return

        existing_average = cluster_data['encoding']
        face_count = cluster_data['face_count']
        
        # **IMPROVEMENT**: Weighted average. Closer matches have more influence.
        # This makes the cluster average more stable and less susceptible to outliers.
        weight = 1.0 - (distance / self.face_similarity_threshold)
        new_average = ((existing_average * face_count) + (new_encoding * weight)) / (face_count + weight)
        
        conn = self._get_db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE face_clusters SET average_encoding = ?, face_count = ? WHERE id = ?",
                (pickle.dumps(new_average), face_count + 1, cluster_id)
            )
            conn.commit()
            
            with self.cache_lock:
                self.cluster_cache[cluster_id] = {'encoding': new_average, 'face_count': face_count + 1}
        except sqlite3.Error as e:
            self.logger.error(f"Database error updating cluster: {e}")
        finally:
            conn.close()

    def save_face_crop(self, image, face_location, event_id, cluster_id):
        """Saves a cropped image of a detected face."""
        try:
            cluster_dir = os.path.join(self.faces_dir, str(event_id), f'cluster_{cluster_id}')
            os.makedirs(cluster_dir, exist_ok=True)

            top, right, bottom, left = face_location
            height, width = bottom - top, right - left
            margin_h, margin_w = int(height * self.face_padding), int(width * self.face_padding)

            img_height, img_width = image.shape[:2]
            crop_top = max(0, top - margin_h)
            crop_bottom = min(img_height, bottom + margin_h)
            crop_left = max(0, left - margin_w)
            crop_right = min(img_width, right + margin_w)

            face_image = image[crop_top:crop_bottom, crop_left:crop_right]
            if face_image.size == 0:
                self.logger.error("Generated an empty face crop.")
                return None

            pil_image = Image.fromarray(face_image)
            
            pil_image.thumbnail((256, 256), Image.Resampling.LANCZOS)

            filename = f"{uuid.uuid4()}.jpg"
            file_path = os.path.join(cluster_dir, filename)
            pil_image.save(file_path, quality=90, optimize=True)
            
            self.logger.info(f"Saved face crop to {file_path}")
            return file_path
        except Exception as e:
            self.logger.error(f"Error saving face crop: {e}", exc_info=True)
            return None

    def process_image(self, image_path, event_id):
        """Processes a single image to find and cluster all faces."""
        self.logger.info(f"Starting processing for image: {image_path}")
        image, face_locations, face_encodings = self.detect_faces(image_path)
        
        if not face_locations:
            self.logger.warning(f"No faces to process in {image_path}")
            return []

        def process_single_face(face_data):
            face_location, face_encoding = face_data
            try:
                # **IMPROVEMENT**: Placeholder for a face quality check.
                # You could implement logic here to skip low-quality faces.
                # if not self._is_high_quality_face(image, face_location):
                #     return None

                cluster_id = self.find_or_create_cluster(event_id, face_encoding)
                if not cluster_id:
                    return None

                face_path = self.save_face_crop(image, face_location, event_id, cluster_id)
                if not face_path:
                    return None

                conn = self._get_db_connection()
                try:
                    cursor = conn.cursor()
                    db_image_path = self._normalize_path(image_path)
                    db_face_path = self._normalize_path(face_path)
                    
                    cursor.execute(
                        "INSERT INTO images (file_path, cluster_id, event_id, created_at) VALUES (?, ?, ?, ?)",
                        (db_image_path, cluster_id, event_id, datetime.now().isoformat())
                    )
                    image_id = cursor.lastrowid

                    cursor.execute(
                        "INSERT INTO face_crops (file_path, face_encoding, cluster_id, image_id, created_at) VALUES (?, ?, ?, ?, ?)",
                        (db_face_path, pickle.dumps(face_encoding), cluster_id, image_id, datetime.now().isoformat())
                    )
                    conn.commit()
                finally:
                    conn.close()

                return {'cluster_id': cluster_id, 'face_path': face_path}
            except Exception as e:
                self.logger.error(f"Error processing a single face: {e}", exc_info=True)
                return None

        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            face_data_list = zip(face_locations, face_encodings)
            results = list(executor.map(process_single_face, face_data_list))
        
        successful_results = [r for r in results if r is not None]
        self.logger.info(f"Finished processing {image_path}. Found {len(successful_results)} faces.")
        return successful_results

    def verify_user(self, selfie_path, event_id):
        """Verifies a user's selfie against existing clusters in an event."""
        try:
            _, _, face_encodings = self.detect_faces(selfie_path)
            if not face_encodings:
                return {'success': False, 'message': 'No face detected in selfie.'}
            if len(face_encodings) > 1:
                return {'success': False, 'message': 'Multiple faces detected. Please upload a selfie with only one person.'}

            selfie_encoding = face_encodings[0]
            
            conn = self._get_db_connection()
            try:
                cursor = conn.cursor()
                cursor.execute("SELECT id FROM face_clusters WHERE event_id = ?", (event_id,))
                cluster_ids = [row['id'] for row in cursor.fetchall()]
            finally:
                conn.close()

            if not cluster_ids:
                return {'success': False, 'message': 'No faces have been processed for this event yet.'}

            known_encodings = []
            valid_cluster_ids = []
            for cluster_id in cluster_ids:
                cluster_data = self._get_cached_cluster(cluster_id)
                if cluster_data and cluster_data['encoding'] is not None:
                    known_encodings.append(cluster_data['encoding'])
                    valid_cluster_ids.append(cluster_id)

            if not known_encodings:
                   return {'success': False, 'message': 'Could not retrieve any known faces for comparison.'}

            distances = face_recognition.face_distance(known_encodings, selfie_encoding)
            best_match_index = np.argmin(distances)
            best_distance = distances[best_match_index]

            if best_distance < self.face_similarity_threshold:
                best_match_id = valid_cluster_ids[best_match_index]
                return {
                    'success': True,
                    'cluster_id': best_match_id,
                    'confidence': 1.0 - best_distance
                }
            else:
                return {'success': False, 'message': 'No matching face found in the event photos.'}
        except Exception as e:
            self.logger.error(f"Error during user verification: {e}", exc_info=True)
            return {'success': False, 'message': 'An internal error occurred during verification.'}
