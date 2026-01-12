import cv2
import face_recognition
import numpy as np
from PIL import Image
import os

def debug_face_detection(image_path):
    """Debug face detection step by step"""
    print(f"=== Debugging Face Detection for: {image_path} ===")
    
    # Check if file exists
    if not os.path.exists(image_path):
        print(f"❌ File not found: {image_path}")
        return
    
    print(f"✅ File exists: {os.path.getsize(image_path)} bytes")
    
    try:
        # Load image
        pil_image = Image.open(image_path).convert('RGB')
        image = np.array(pil_image)
        print(f"✅ Image loaded: {image.shape}")
        
        # Test 1: Basic face_recognition detection
        print("\n--- Testing face_recognition library ---")
        try:
            face_locations = face_recognition.face_locations(image, model='hog')
            print(f"HOG model found: {len(face_locations)} faces")
            
            face_locations_cnn = face_recognition.face_locations(image, model='cnn')
            print(f"CNN model found: {len(face_locations_cnn)} faces")
            
            if face_locations:
                print("Face locations (HOG):", face_locations)
                
                # Try to get encodings
                encodings = face_recognition.face_encodings(image, face_locations)
                print(f"Generated {len(encodings)} face encodings")
                
        except Exception as e:
            print(f"❌ face_recognition failed: {e}")
        
        # Test 2: OpenCV detection
        print("\n--- Testing OpenCV detection ---")
        try:
            gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
            face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')
            
            # Try different parameters
            faces = face_cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=3, minSize=(30, 30))
            print(f"OpenCV (lenient) found: {len(faces)} faces")
            
            faces_strict = face_cascade.detectMultiScale(gray, scaleFactor=1.05, minNeighbors=6, minSize=(40, 40))
            print(f"OpenCV (strict) found: {len(faces_strict)} faces")
            
            if len(faces) > 0:
                print("OpenCV faces (lenient):", faces)
                
        except Exception as e:
            print(f"❌ OpenCV failed: {e}")
        
        # Test 3: MediaPipe detection
        print("\n--- Testing MediaPipe detection ---")
        try:
            import mediapipe as mp
            mp_face_detection = mp.solutions.face_detection
            detector = mp_face_detection.FaceDetection(model_selection=0, min_detection_confidence=0.3)
            
            image_bgr = cv2.cvtColor(image, cv2.COLOR_RGB2BGR)
            results = detector.process(image_bgr)
            
            if results.detections:
                print(f"MediaPipe found: {len(results.detections)} faces")
                for i, detection in enumerate(results.detections):
                    print(f"Face {i+1} confidence: {detection.score[0]:.3f}")
            else:
                print("MediaPipe found: 0 faces")
                
        except ImportError:
            print("MediaPipe not installed")
        except Exception as e:
            print(f"❌ MediaPipe failed: {e}")
        
        # Test 4: Image quality checks
        print("\n--- Image Quality Analysis ---")
        gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
        
        # Blur detection
        blur_score = cv2.Laplacian(gray, cv2.CV_64F).var()
        print(f"Blur score: {blur_score:.1f} (higher is better, >50 is good)")
        
        # Contrast
        contrast = gray.std()
        print(f"Contrast: {contrast:.1f} (higher is better, >20 is good)")
        
        # Brightness
        brightness = gray.mean()
        print(f"Brightness: {brightness:.1f} (50-200 is good)")
        
        # Edge density
        edges = cv2.Canny(gray, 50, 150)
        edge_density = np.sum(edges > 0) / edges.size
        print(f"Edge density: {edge_density:.3f} (>0.05 is good)")
        
        print("\n=== Debug Complete ===")
        
    except Exception as e:
        print(f"❌ Critical error: {e}")

def test_simple_detection(image_path):
    """Simple test with minimal validation"""
    try:
        image = face_recognition.load_image_file(image_path)
        face_locations = face_recognition.face_locations(image, model='hog')
        print(f"Simple detection found: {len(face_locations)} faces")
        
        if face_locations:
            encodings = face_recognition.face_encodings(image, face_locations)
            print(f"Encodings generated: {len(encodings)}")
            return True
        return False
        
    except Exception as e:
        print(f"Simple detection failed: {e}")
        return False

# Test the problematic image
if __name__ == "__main__":
    # Replace with your actual image path
    image_path = "C:\Allied\FaceSnap Latest\IMG_20240917_094519534_HDR.jpg"  # Fixed path separators
    
    print("Testing simple detection first...")
    success = test_simple_detection(image_path)
    
    if not success:
        print("\nRunning detailed debug...")
        debug_face_detection(image_path)
    else:
        print("✅ Simple detection works! The issue is in the validation pipeline.")