import urllib.request
import bz2
import os

def download_shape_predictor():
    """Download and extract the dlib shape predictor file"""
    
    url = "http://dlib.net/files/shape_predictor_68_face_landmarks.dat.bz2"
    bz2_filename = "shape_predictor_68_face_landmarks.dat.bz2"
    dat_filename = "shape_predictor_68_face_landmarks.dat"
    
    # Check if already exists
    if os.path.exists(dat_filename):
        print(f"{dat_filename} already exists!")
        return True
    
    try:
        print("Downloading shape predictor file...")
        urllib.request.urlretrieve(url, bz2_filename)
        print(f"Downloaded {bz2_filename}")
        
        print("Extracting bz2 file...")
        with bz2.BZ2File(bz2_filename, 'rb') as source:
            with open(dat_filename, 'wb') as target:
                target.write(source.read())
        
        print(f"Extracted to {dat_filename}")
        
        # Clean up the bz2 file
        os.remove(bz2_filename)
        print(f"Removed {bz2_filename}")
        
        # Verify the file size (should be around 99.7 MB)
        file_size = os.path.getsize(dat_filename) / (1024 * 1024)  # Convert to MB
        print(f"File size: {file_size:.1f} MB")
        
        if file_size > 90:  # Should be around 99.7 MB
            print("✅ Shape predictor file downloaded and extracted successfully!")
            return True
        else:
            print("❌ File seems too small, might be corrupted")
            return False
            
    except Exception as e:
        print(f"❌ Error downloading/extracting file: {e}")
        return False

if __name__ == "__main__":
    success = download_shape_predictor()
    if success:
        print("\nYou can now use the improved face detection engine!")
    else:
        print("\nThere was an issue. The face detection will still work without landmarks, but with reduced accuracy.")