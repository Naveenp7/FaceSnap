import os
import sys
from face_engine import FaceEngine
import logging

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger('test_face_processing')

def main():
    # Initialize face engine
    face_engine = FaceEngine('instance/facesnap.sqlite')
    
    # Test event ID - use an existing event ID
    event_id = 17  # Change this to an existing event ID
    
    # Ensure event directories exist
    face_engine.ensure_event_directories(event_id)
    
    # Get a test image path
    test_image = os.path.join('static', 'uploads', str(event_id), 'IMG_20250809_145053381_HDR_AE.jpg')
    
    if not os.path.exists(test_image):
        logger.error(f"Test image not found: {test_image}")
        return
    
    logger.info(f"Processing test image: {test_image}")
    
    # Process the image
    results = face_engine.process_image(test_image, event_id)
    
    # Log results
    logger.info(f"Processing results: {len(results)} faces detected")
    
    for i, result in enumerate(results):
        logger.info(f"Face {i+1}: Cluster ID: {result.get('cluster_id')}, Face path: {result.get('face_path')}")
    
    # Check if faces directory was created
    faces_dir = os.path.join('static', 'faces', str(event_id))
    if os.path.exists(faces_dir):
        logger.info(f"Faces directory exists: {faces_dir}")
        # List contents
        contents = os.listdir(faces_dir)
        logger.info(f"Contents: {contents}")
    else:
        logger.error(f"Faces directory not created: {faces_dir}")

if __name__ == "__main__":
    main()