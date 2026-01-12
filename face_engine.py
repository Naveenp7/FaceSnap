import os
import numpy as np
import cv2
from PIL import Image, ImageOps
import sqlite3
import pickle
import uuid
from datetime import datetime
import logging
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import threading
from deepface import DeepFace
from sklearn.metrics.pairwise import cosine_similarity
from sklearn.cluster import AgglomerativeClustering

# Configure logging
logging.basicConfig(level=logging.DEBUG, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class FaceEngine:
    def __init__(self, db_path='instance/facesnap.sqlite', max_workers=4):
        self.db_path = db_path
        # Significantly relaxed thresholds for better recognition
        self.initial_face_similarity_threshold = 1.2  # Very lenient Euclidean for first match
        self.initial_cosine_similarity_threshold = 0.4  # Very lenient cosine for first match
        self.face_similarity_threshold = 1.1  # Relaxed Euclidean for verification
        self.cosine_similarity_threshold = 0.45  # Relaxed cosine for verification
        self.borderline_cosine_threshold = 0.35  # For fallback individual comparisons
        self.individual_cosine_threshold = 0.5  # For high-confidence individual matches
        self.individual_euclidean_threshold = 1.15  # For individual matches
        
        # Cross-cluster matching thresholds (for finding split clusters)
        self.cross_cluster_cosine_threshold = 0.55  # Higher threshold for cross-cluster matches
        self.cross_cluster_euclidean_threshold = 1.0
        
        self.min_face_size = 40
        self.face_padding = 0.3
        self.max_image_size = 1280
        self.min_image_size = 180
        self.max_workers = max_workers
        self.cluster_cache = {}
        self.cache_lock = threading.Lock()
        self.cluster_face_counts = {}
        
        # Quality thresholds - further lowered for better selfie acceptance
        self.min_face_confidence = 0.7  # Lowered from 0.8
        self.min_face_area = 30 * 30  # Lowered from 40*40
        self.max_pose_angle = 35  # Increased from 30
        
        # Configure folder paths
        self.upload_dir = 'static/uploads'
        self.faces_dir = 'static/faces'
        self.selfies_dir = 'static/selfies'
        
        for directory in [self.upload_dir, self.faces_dir, self.selfies_dir]:
            os.makedirs(directory, exist_ok=True)
            
        self.logger = logging.getLogger('ImprovedFaceEngine')
        
        # Force consistent model for embeddings
        self.primary_model = 'ArcFace'
        self.backup_model = 'Facenet'
        
        try:
            DeepFace.build_model(self.primary_model)
            DeepFace.build_model(self.backup_model)
            self.logger.info("DeepFace models loaded successfully.")
        except Exception as e:
            self.logger.warning(f"Could not pre-load DeepFace models: {e}")

    def _get_db_connection(self):
        try:
            conn = sqlite3.connect(self.db_path, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            return conn
        except sqlite3.Error as e:
            self.logger.error(f"Database connection error: {e}")
            raise

    def ensure_event_directories(self, event_id):
        event_dirs = [
            os.path.join(self.upload_dir, str(event_id)),
            os.path.join(self.faces_dir, str(event_id)),
            os.path.join(self.selfies_dir, str(event_id))
        ]
        for directory in event_dirs:
            os.makedirs(directory, exist_ok=True)

    def _normalize_path(self, path):
        return os.path.relpath(path, 'static').replace('\\', '/')

    def _calculate_face_quality_score(self, face_image, face_region=None):
        try:
            if len(face_image.shape) == 3:
                gray_face = cv2.cvtColor((face_image * 255).astype(np.uint8), cv2.COLOR_RGB2GRAY)
            else:
                gray_face = (face_image * 255).astype(np.uint8)
            
            laplacian_var = cv2.Laplacian(gray_face, cv2.CV_64F).var()
            sharpness_score = min(laplacian_var / 400.0, 1.0)  # Lowered threshold
            
            brightness = np.mean(gray_face)
            brightness_score = 1.0 - abs(brightness - 127) / 127.0
            
            contrast = np.std(gray_face)
            contrast_score = min(contrast / 45.0, 1.0)  # Lowered threshold
            
            face_area = face_image.shape[0] * face_image.shape[1]
            size_score = min(face_area / (120 * 120), 1.0)  # Lowered threshold
            
            quality_score = (
                sharpness_score * 0.25 +
                brightness_score * 0.25 +
                contrast_score * 0.25 +
                size_score * 0.25
            )
            
            return quality_score
            
        except Exception as e:
            self.logger.warning(f"Error calculating face quality: {e}")
            return 0.6  # Higher default score

    def _enhance_image(self, image_array):
        """Enhanced image preprocessing for better detection."""
        try:
            # More aggressive CLAHE for better contrast
            lab = cv2.cvtColor(image_array, cv2.COLOR_RGB2LAB)
            l, a, b = cv2.split(lab)
            clahe = cv2.createCLAHE(clipLimit=4.0, tileGridSize=(8, 8))  # Increased clipLimit
            l = clahe.apply(l)
            lab = cv2.merge((l, a, b))
            enhanced = cv2.cvtColor(lab, cv2.COLOR_LAB2RGB)
            
            # Bilateral filter for noise reduction while preserving edges
            enhanced = cv2.bilateralFilter(enhanced, 9, 75, 75)
            
            # Unsharp mask for sharpness
            gaussian = cv2.GaussianBlur(enhanced, (0, 0), sigmaX=1.5)
            unsharp = cv2.addWeighted(enhanced, 1.8, gaussian, -0.8, 0)
            
            return np.clip(unsharp, 0, 255).astype(np.uint8)
        except Exception as e:
            self.logger.warning(f"Error enhancing image: {e}")
            return image_array

    def detect_faces(self, image_path):
        try:
            if not os.path.exists(image_path):
                self.logger.error(f"Image not found: {image_path}")
                return [], []

            pil_image = Image.open(image_path)
            pil_image = ImageOps.exif_transpose(pil_image)
            pil_image = pil_image.convert('RGB')
            
            width, height = pil_image.size
            
            if width < self.min_image_size or height < self.min_image_size:
                # Try to upscale very small images
                scale_factor = max(self.min_image_size / width, self.min_image_size / height)
                new_size = (int(width * scale_factor), int(height * scale_factor))
                pil_image = pil_image.resize(new_size, Image.Resampling.LANCZOS)
                self.logger.info(f"Upscaled small image to {new_size}")
                
            if width > self.max_image_size or height > self.max_image_size:
                pil_image.thumbnail((self.max_image_size, self.max_image_size), Image.Resampling.LANCZOS)
                self.logger.info(f"Resized image to {pil_image.size}")
            
            image_array = np.array(pil_image)
            
            # Enhance image before detection
            image_array = self._enhance_image(image_array)
            
            face_objs = []
            # Try multiple backends with different parameters
            backends = ['retinaface', 'mtcnn', 'yunet', 'ssd', 'dlib']
            
            for backend in backends:
                try:
                    face_objs = DeepFace.extract_faces(
                        img_path=image_array, 
                        detector_backend=backend,
                        enforce_detection=False,
                        align=True,
                        expand_percentage=20  # More context around face
                    )
                    if face_objs:
                        self.logger.info(f"Detected {len(face_objs)} faces using backend: {backend}")
                        break
                except Exception as e:
                    self.logger.debug(f"Backend {backend} failed: {e}")
            
            if not face_objs:
                self.logger.warning(f"No faces detected in {image_path} with any backend")
                return [], []

            face_images = []
            face_encodings = []
            
            for i, face_obj in enumerate(face_objs):
                face_image = face_obj['face']
                
                if isinstance(face_image, Image.Image):
                    face_image = np.array(face_image)
                
                if face_image.max() <= 1.0:
                    face_display = (face_image * 255).astype(np.uint8)
                else:
                    face_display = face_image.astype(np.uint8)
                
                quality_score = self._calculate_face_quality_score(face_image)
                
                if quality_score < 0.15:  # Further lowered threshold
                    self.logger.info(f"Skipping very low quality face (score: {quality_score:.2f})")
                    continue
                
                face_height, face_width = face_image.shape[:2]
                if face_height < self.min_face_size or face_width < self.min_face_size:
                    self.logger.info(f"Skipping small face: {face_width}x{face_height}")
                    continue
                
                embedding = self._get_robust_face_embedding(face_image)
                if embedding is not None:
                    face_images.append(face_image)
                    face_encodings.append(embedding)
                    self.logger.debug(f"Added face {i+1} with quality score: {quality_score:.2f}")

            if not face_images:
                self.logger.warning(f"No valid faces found in {image_path}")
                return [], []

            self.logger.info(f"Successfully found {len(face_images)} face(s) in {image_path}")
            return face_images, face_encodings

        except Exception as e:
            self.logger.error(f"Error in detect_faces for {image_path}: {e}", exc_info=True)
            return [], []

    def _get_robust_face_embedding(self, face_image):
        """Get consistent face embedding using primary model with fallback"""
        try:
            # First try primary model
            result = DeepFace.represent(
                img_path=face_image,
                model_name=self.primary_model,
                enforce_detection=False,
                detector_backend='skip'
            )
            if result and len(result) > 0 and 'embedding' in result[0]:
                emb = np.array(result[0]['embedding'], dtype=np.float64)  # Ensure float64
                emb = emb / np.linalg.norm(emb)  # L2 normalization
                self.logger.debug(f"Got embedding from {self.primary_model}, shape: {emb.shape}")
                return emb
        except Exception as e:
            self.logger.debug(f"Primary model {self.primary_model} failed: {e}")
        
        # Try backup model
        try:
            result = DeepFace.represent(
                img_path=face_image,
                model_name=self.backup_model,
                enforce_detection=False,
                detector_backend='skip'
            )
            if result and len(result) > 0 and 'embedding' in result[0]:
                emb = np.array(result[0]['embedding'], dtype=np.float64)
                emb = emb / np.linalg.norm(emb)
                self.logger.debug(f"Got embedding from backup {self.backup_model}, shape: {emb.shape}")
                return emb
        except Exception as e:
            self.logger.debug(f"Backup model {self.backup_model} failed: {e}")
        
        self.logger.warning("Could not generate face embedding with any model")
        return None

    def _calculate_similarity_metrics(self, encoding1, encoding2):
        """Calculate comprehensive similarity metrics"""
        try:
            # Ensure both encodings are numpy arrays
            enc1 = np.array(encoding1, dtype=np.float64)
            enc2 = np.array(encoding2, dtype=np.float64)
            
            # Normalize encodings
            enc1 = enc1 / np.linalg.norm(enc1)
            enc2 = enc2 / np.linalg.norm(enc2)
            
            cosine_sim = np.dot(enc1, enc2)  # Cosine similarity (dot product of normalized vectors)
            euclidean_dist = np.linalg.norm(enc1 - enc2)
            cosine_dist = max(0, 1 - cosine_sim)  # Clip negative distances to 0
            
            return {
                'cosine_similarity': float(cosine_sim),
                'euclidean_distance': float(euclidean_dist),
                'combined_distance': float((cosine_dist + euclidean_dist) / 2)
            }
        except Exception as e:
            self.logger.error(f"Error calculating similarity metrics: {e}")
            return {
                'cosine_similarity': 0.0,
                'euclidean_distance': 2.0,
                'combined_distance': 1.0
            }

    def verify_user(self, selfie_path, event_id):
        """Enhanced user verification with cross-cluster matching"""
        try:
            face_images, face_encodings = self.detect_faces(selfie_path)
            
            if not face_encodings:
                return {'success': False, 'message': 'No face detected in selfie.'}
            if len(face_encodings) > 1:
                return {'success': False, 'message': 'Multiple faces detected. Please upload a selfie with only one person.'}

            selfie_encoding = face_encodings[0]
            quality_score = self._calculate_face_quality_score(face_images[0])
            
            self.logger.info(f"Selfie quality score: {quality_score:.3f}")
            
            # Dynamic thresholds based on quality
            cos_threshold = self.cosine_similarity_threshold if quality_score > 0.4 else self.borderline_cosine_threshold
            eucl_threshold = self.face_similarity_threshold if quality_score > 0.4 else 1.3
            
            conn = self._get_db_connection()
            try:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT id, average_encoding, face_count FROM face_clusters WHERE event_id = ?", 
                    (event_id,)
                )
                existing_clusters = cursor.fetchall()
            finally:
                conn.close()

            if not existing_clusters:
                return {'success': False, 'message': 'No faces have been processed for this event yet.'}

            all_matches = []
            
            # Check against cluster averages
            for cluster in existing_clusters:
                cluster_id = cluster['id']
                avg_encoding_binary = cluster['average_encoding']
                face_count = cluster['face_count'] or 0
                
                if not avg_encoding_binary:
                    continue
                
                existing_encoding = pickle.loads(avg_encoding_binary)
                metrics = self._calculate_similarity_metrics(selfie_encoding, existing_encoding)
                
                self.logger.debug(f"Cluster {cluster_id} avg metrics: cosine={metrics['cosine_similarity']:.3f}, eucl={metrics['euclidean_distance']:.3f}")
                
                eucl_sim = max(0, 1.0 - (metrics['euclidean_distance'] / 1.5))
                cos_sim = metrics['cosine_similarity']
                combined_score = (eucl_sim * 0.4) + (cos_sim * 0.6)
                
                if (cos_sim > cos_threshold and 
                    metrics['euclidean_distance'] < eucl_threshold):
                    
                    all_matches.append({
                        'cluster_id': cluster_id,
                        'confidence': combined_score,
                        'cosine_similarity': cos_sim,
                        'euclidean_distance': metrics['euclidean_distance'],
                        'match_type': 'cluster_average'
                    })
                
                # Also check individual encodings within promising clusters
                elif cos_sim > self.borderline_cosine_threshold:
                    individual_matches = self._check_all_individual_encodings(cluster_id, selfie_encoding)
                    all_matches.extend(individual_matches)
            
            # Sort matches by confidence
            all_matches.sort(key=lambda x: x['confidence'], reverse=True)
            
            if all_matches:
                # Return all high-confidence matches (could be from split clusters)
                high_confidence_matches = [
                    match for match in all_matches 
                    if match['confidence'] > 0.5  # Adjust threshold as needed
                ]
                
                if not high_confidence_matches:
                    high_confidence_matches = all_matches[:1]  # At least return the best match
                
                self.logger.info(f"Found {len(high_confidence_matches)} high-confidence matches")
                
                return {
                    'success': True,
                    'matches': high_confidence_matches,
                    'primary_cluster_id': high_confidence_matches[0]['cluster_id'],
                    'cluster_id': high_confidence_matches[0]['cluster_id'],  # For backward compatibility
                    'confidence': high_confidence_matches[0]['confidence'],
                    'details': {
                        'cosine_similarity': high_confidence_matches[0]['cosine_similarity'],
                        'euclidean_distance': high_confidence_matches[0]['euclidean_distance']
                    }
                }
            else:
                self.logger.warning(f"No matching cluster found for event {event_id}")
                return {'success': False, 'message': 'No matching face found in the event photos.'}
                
        except Exception as e:
            self.logger.error(f"Error during user verification: {e}", exc_info=True)
            return {'success': False, 'message': 'An internal error occurred during verification.'}

    def _check_all_individual_encodings(self, cluster_id, new_encoding):
        """Check against all individual encodings in a cluster"""
        matches = []
        conn = self._get_db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT face_encoding FROM face_crops WHERE cluster_id = ?",
                (cluster_id,)
            )
            rows = cursor.fetchall()
            
            for row in rows:
                try:
                    ind_encoding = pickle.loads(row['face_encoding'])
                    metrics = self._calculate_similarity_metrics(new_encoding, ind_encoding)
                    
                    eucl_sim = max(0, 1.0 - (metrics['euclidean_distance'] / 1.5))
                    cos_sim = metrics['cosine_similarity']
                    combined = (eucl_sim * 0.4) + (cos_sim * 0.6)
                    
                    if (cos_sim > self.individual_cosine_threshold and 
                        metrics['euclidean_distance'] < self.individual_euclidean_threshold):
                        
                        matches.append({
                            'cluster_id': cluster_id,
                            'confidence': combined,
                            'cosine_similarity': cos_sim,
                            'euclidean_distance': metrics['euclidean_distance'],
                            'match_type': 'individual_encoding'
                        })
                        
                except Exception as e:
                    self.logger.warning(f"Error processing individual encoding: {e}")
                    continue
            
            return matches
        finally:
            conn.close()

    # ... (rest of the methods remain the same, but with improved thresholds and logging)
    
    def find_or_create_cluster(self, event_id, face_encoding):
        conn = self._get_db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id, average_encoding, face_count FROM face_clusters WHERE event_id = ?", 
                (event_id,)
            )
            existing_clusters = cursor.fetchall()

            if not existing_clusters:
                return self._create_new_cluster(event_id, face_encoding)

            best_match = None
            best_similarity_score = 0.0
            
            for cluster in existing_clusters:
                cluster_id = cluster['id']
                avg_encoding_binary = cluster['average_encoding']
                face_count = cluster['face_count'] or 0
                
                if not avg_encoding_binary:
                    continue
                    
                existing_encoding = pickle.loads(avg_encoding_binary)
                metrics = self._calculate_similarity_metrics(face_encoding, existing_encoding)
                self.logger.debug(f"Cluster {cluster_id} avg metrics: cosine={metrics['cosine_similarity']:.3f}, eucl={metrics['euclidean_distance']:.3f}")
                
                use_initial_thresholds = face_count < 3
                cos_threshold = self.initial_cosine_similarity_threshold if use_initial_thresholds else self.cosine_similarity_threshold
                eucl_threshold = self.initial_face_similarity_threshold if use_initial_thresholds else self.face_similarity_threshold
                
                euclidean_similarity = max(0, 1.0 - (metrics['euclidean_distance'] / 1.5))
                cosine_similarity = metrics['cosine_similarity']
                combined_score = (euclidean_similarity * 0.4) + (cosine_similarity * 0.6)
                
                if (combined_score > best_similarity_score and 
                    cosine_similarity > cos_threshold and
                    metrics['euclidean_distance'] < eucl_threshold):
                    
                    best_similarity_score = combined_score
                    best_match = {
                        'cluster_id': cluster_id,
                        'distance': metrics['euclidean_distance'],
                        'cosine_sim': cosine_similarity,
                        'combined_score': combined_score
                    }
                
                elif (cosine_similarity > self.borderline_cosine_threshold and face_count > 1):
                    individual_matches = self._check_all_individual_encodings(cluster_id, face_encoding)
                    if individual_matches:
                        best_individual = max(individual_matches, key=lambda x: x['confidence'])
                        if best_individual['confidence'] > best_similarity_score:
                            best_similarity_score = best_individual['confidence']
                            best_match = {
                                'cluster_id': cluster_id,
                                'distance': best_individual['euclidean_distance'],
                                'cosine_sim': best_individual['cosine_similarity'],
                                'combined_score': best_individual['confidence']
                            }

            if best_match:
                self.logger.info(
                    f"Matched to cluster {best_match['cluster_id']} "
                    f"(cosine: {best_match['cosine_sim']:.3f}, "
                    f"euclidean: {best_match['distance']:.3f}, "
                    f"combined: {best_match['combined_score']:.3f})"
                )
                self._update_cluster_average(best_match['cluster_id'], face_encoding, best_match['distance'])
                return best_match['cluster_id']
            else:
                self.logger.info("No similar cluster found, creating new cluster")
                return self._create_new_cluster(event_id, face_encoding)
                
        except Exception as e:
            self.logger.error(f"Error in find_or_create_cluster: {e}", exc_info=True)
            return None
        finally:
            conn.close()

    def _create_new_cluster(self, event_id, face_encoding):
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
                self.cluster_face_counts[new_cluster_id] = 1
            
            self.logger.info(f"Created new cluster {new_cluster_id}")
            return new_cluster_id
            
        except sqlite3.Error as e:
            self.logger.error(f"Database error creating cluster: {e}")
            return None
        finally:
            conn.close()

    def _update_cluster_average(self, cluster_id, new_encoding, distance):
        cluster_data = self._get_cached_cluster(cluster_id)
        if not cluster_data:
            return

        existing_average = cluster_data['encoding']
        face_count = cluster_data['face_count']
        
        learning_rate = min(0.25, 1.0 / (face_count + 1))  # Slightly reduced learning rate
        if distance < 0.3:  # If very similar, update more
            learning_rate *= 1.2
        
        new_average = (1 - learning_rate) * existing_average + learning_rate * new_encoding
        new_average = new_average / np.linalg.norm(new_average)  # Ensure normalization
        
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
                self.cluster_face_counts[cluster_id] = face_count + 1
            
            self.logger.debug(f"Updated cluster {cluster_id} average (faces: {face_count + 1})")
            
        except sqlite3.Error as e:
            self.logger.error(f"Database error updating cluster: {e}")
        finally:
            conn.close()

    @lru_cache(maxsize=1000)
    def _get_cached_cluster(self, cluster_id):
        with self.cache_lock:
            if cluster_id in self.cluster_cache:
                return self.cluster_cache[cluster_id]
        
        conn = self._get_db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT average_encoding, face_count FROM face_clusters WHERE id = ?", 
                (cluster_id,)
            )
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

    def save_face_crop(self, face_image, event_id, cluster_id):
        try:
            cluster_dir = os.path.join(self.faces_dir, str(event_id), f'cluster_{cluster_id}')
            os.makedirs(cluster_dir, exist_ok=True)

            if face_image.size == 0:
                self.logger.error("Generated an empty face crop.")
                return None

            if face_image.dtype != np.uint8:
                if face_image.max() <= 1.0:
                    face_image = (face_image * 255).astype(np.uint8)
                else:
                    face_image = face_image.astype(np.uint8)
            
            face_image = self._enhance_face_image(face_image)
            
            pil_image = Image.fromarray(face_image)
            pil_image.thumbnail((256, 256), Image.Resampling.LANCZOS)

            filename = f"{uuid.uuid4()}.jpg"
            file_path = os.path.join(cluster_dir, filename)
            pil_image.save(file_path, quality=95, optimize=True)
            
            self.logger.info(f"Saved face crop to {file_path}")
            return file_path
            
        except Exception as e:
            self.logger.error(f"Error saving face crop: {e}", exc_info=True)
            return None

    def _enhance_face_image(self, face_image):
        try:
            lab = cv2.cvtColor(face_image, cv2.COLOR_RGB2LAB)
            l, a, b = cv2.split(lab)
            
            clahe = cv2.createCLAHE(clipLimit=1.5, tileGridSize=(4, 4))
            l = clahe.apply(l)
            
            lab = cv2.merge((l, a, b))
            enhanced = cv2.cvtColor(lab, cv2.COLOR_LAB2RGB)
            
            return enhanced
        except:
            return face_image

    def process_image(self, image_path, event_id):
        self.logger.info(f"Starting improved processing for image: {image_path}")
        face_images, face_encodings = self.detect_faces(image_path)
        
        if not face_images:
            self.logger.warning(f"No faces to process in {image_path}")
            return []

        def process_single_face(face_data):
            face_image, face_encoding = face_data
            try:
                cluster_id = self.find_or_create_cluster(event_id, face_encoding)
                if not cluster_id:
                    return None

                face_path = self.save_face_crop(face_image, event_id, cluster_id)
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
                        (db_face_path, sqlite3.Binary(pickle.dumps(face_encoding)), cluster_id, image_id, datetime.now().isoformat())
                    )
                    conn.commit()
                finally:
                    conn.close()

                return {'cluster_id': cluster_id, 'face_path': face_path}
                
            except Exception as e:
                self.logger.error(f"Error processing single face: {e}", exc_info=True)
                return None

        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            face_data_list = list(zip(face_images, face_encodings))
            results = list(executor.map(process_single_face, face_data_list))
        
        successful_results = [r for r in results if r is not None]
        self.logger.info(f"Finished processing {image_path}. Successfully clustered {len(successful_results)} faces.")
        self.post_process_clusters(event_id)  # Call after each image
        return successful_results

    def post_process_clusters(self, event_id):
        self.logger.info(f"Starting post-processing for event {event_id}")
    
        conn = self._get_db_connection()
        try:
            cursor = conn.cursor()
        
            # Fetch clusters with proper table aliasing
            cursor.execute(
                "SELECT fc.id, fc.average_encoding, fc.face_count FROM face_clusters AS fc WHERE fc.event_id = ?",
                (event_id,)
            )
            clusters = cursor.fetchall()
        
            if len(clusters) < 2:
                self.logger.info("Not enough clusters for post-processing")
                return
        
            # Merge similar clusters
            clusters_to_merge = []
            for i, cluster1 in enumerate(clusters):
                for j, cluster2 in enumerate(clusters[i+1:], i+1):
                    if cluster1['average_encoding'] and cluster2['average_encoding']:
                        encoding1 = pickle.loads(cluster1['average_encoding'])
                        encoding2 = pickle.loads(cluster2['average_encoding'])
                        metrics = self._calculate_similarity_metrics(encoding1, encoding2)
                        self.logger.debug(f"Post-process merge check {cluster1['id']} vs {cluster2['id']}: cosine={metrics['cosine_similarity']:.3f}, eucl={metrics['euclidean_distance']:.3f}")
                    
                        if (metrics['cosine_similarity'] > 0.85 and 
                            metrics['euclidean_distance'] < 0.45):
                            clusters_to_merge.append((cluster1['id'], cluster2['id'], metrics))
        
            for cluster1_id, cluster2_id, metrics in clusters_to_merge:
                self._merge_clusters(cluster1_id, cluster2_id)
                self.logger.info(f"Merged clusters {cluster1_id} and {cluster2_id} (similarity: {metrics['cosine_similarity']:.3f})")
        
            # Split mixed clusters
            cursor.execute("SELECT id FROM face_clusters WHERE event_id = ?", (event_id,))
            cluster_ids = [row['id'] for row in cursor.fetchall()]
        
            for cluster_id in cluster_ids:
                self._split_mixed_cluster(cluster_id, event_id)
        
        except Exception as e:
            self.logger.error(f"Error in post-processing: {e}", exc_info=True)
        finally:
            conn.close()

    def _split_mixed_cluster(self, cluster_id, event_id):
        self.logger.info(f"Attempting to split mixed cluster {cluster_id}")
        conn = self._get_db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT face_encoding FROM face_crops WHERE cluster_id = ?",
                (cluster_id,)
            )
            face_encodings = [pickle.loads(row[0]) for row in cursor.fetchall()]
        
            if len(face_encodings) < 2:
                self.logger.info(f"Cluster {cluster_id} has too few faces to split")
                return
        
            # Compute pairwise distances
            n_faces = len(face_encodings)
            distance_matrix = np.zeros((n_faces, n_faces))
            for i in range(n_faces):
                for j in range(i + 1, n_faces):
                    metrics = self._calculate_similarity_metrics(face_encodings[i], face_encodings[j])
                    distance_matrix[i, j] = metrics['combined_distance']
                    distance_matrix[j, i] = metrics['combined_distance']
        
            distance_matrix = np.clip(distance_matrix, 0, None)
        
            clustering = AgglomerativeClustering(
                n_clusters=None,
                distance_threshold=1.0,
                metric='precomputed',
                linkage='average'
            ).fit(distance_matrix)
        
            labels = clustering.labels_
            unique_labels = set(labels)
        
            if len(unique_labels) <= 1:
                self.logger.info(f"No split needed for cluster {cluster_id}")
                return
        
            for label in unique_labels:
                if label == -1:
                    continue
                new_cluster_id = self._create_new_cluster(event_id, face_encodings[0])
                mask = labels == label
                selected_encodings = [face_encodings[i] for i in range(n_faces) if mask[i]]
                if selected_encodings:
                    new_average = np.mean(selected_encodings, axis=0)
                    cursor.execute(
                        "UPDATE face_clusters SET average_encoding = ?, face_count = ? WHERE id = ?",
                        (pickle.dumps(new_average), len(selected_encodings), new_cluster_id)
                    )
                for i in range(n_faces):
                    if mask[i]:
                        cursor.execute(
                            "UPDATE face_crops SET cluster_id = ? WHERE cluster_id = ? AND face_encoding = ?",
                            (new_cluster_id, cluster_id, sqlite3.Binary(pickle.dumps(face_encodings[i])))
                        )
        
            cursor.execute("DELETE FROM face_clusters WHERE id = ? AND face_count = 0", (cluster_id,))
            conn.commit()
            self.logger.info(f"Successfully split cluster {cluster_id} into {len(unique_labels)} clusters")
    
        except Exception as e:
            self.logger.error(f"Error splitting cluster {cluster_id}: {e}", exc_info=True)
        finally:
            conn.close()

    def _merge_clusters(self, cluster1_id, cluster2_id):
        conn = self._get_db_connection()
        try:
            cursor = conn.cursor()
            
            cursor.execute(
                "UPDATE face_crops SET cluster_id = ? WHERE cluster_id = ?",
                (cluster1_id, cluster2_id)
            )
            
            cursor.execute(
                "UPDATE images SET cluster_id = ? WHERE cluster_id = ?",
                (cluster1_id, cluster2_id)
            )
            
            cursor.execute(
                "SELECT face_encoding FROM face_crops WHERE cluster_id = ?",
                (cluster1_id,)
            )
            
            encodings = []
            for row in cursor.fetchall():
                encoding = pickle.loads(row['face_encoding'])
                encodings.append(encoding)
            
            if encodings:
                new_average = np.mean(encodings, axis=0)
                cursor.execute(
                    "UPDATE face_clusters SET average_encoding = ?, face_count = ? WHERE id = ?",
                    (pickle.dumps(new_average), len(encodings), cluster1_id)
                )
            
            cursor.execute("DELETE FROM face_clusters WHERE id = ?", (cluster2_id,))
            
            conn.commit()
            
            with self.cache_lock:
                if cluster1_id in self.cluster_cache:
                    self.cluster_cache[cluster1_id] = {
                        'encoding': new_average,
                        'face_count': len(encodings)
                    }
                if cluster2_id in self.cluster_cache:
                    del self.cluster_cache[cluster2_id]
                    
        except Exception as e:
            self.logger.error(f"Error merging clusters: {e}")
        finally:
            conn.close()