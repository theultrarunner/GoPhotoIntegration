import requests
import hashlib
import os
import time
import logging
import base64 
import json 
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

# --- Configuration (EDIT THESE VALUES) ---

# Replace with your actual GoPhoto API key
API_KEY = "ffc721ab750a94908323a0e33c1e25422f9d3964e72df1ad0367e756c789e4bdbb8d8976f8645b04b2aa8f86e2e023d48e76a514444904837bcbf3cbe2a833ba.419ca7a969f2eedab77355d3eaab438895dd4e7f47aedebf"

# The full path to the folder the script should watch (e.g., /Users/Shared/GoPhoto_HotFolder)
# Make sure this folder exists on your MacBook Pro.
MONITOR_FOLDER = "/Users/Shared/GoPhoto_HotFolder"

# Optional: ID of an existing photoset to assign the photo to (Leave empty "" if not using)
PHOTOSET_ID = "" 

# Base API URL
BASE_URL = "https://api.us1.gophoto.app/v2"

# Setup logging
# Log level is set to DEBUG to ensure all request/response details are printed
logging.basicConfig(level=logging.DEBUG,
                    format='%(asctime)s - %(message)s - %(levelname)s', 
                    datefmt='%Y-%m-%d %H:%M:%S')

# --- Utility Functions ---

def calculate_md5(file_path):
    """Calculates the MD5 hash of a file (used for the image file hash)."""
    hash_md5 = hashlib.md5()
    try:
        # Open in binary mode ('rb')
        with open(file_path, "rb") as f:
            for chunk in iter(lambda: f.read(4096), b""):
                hash_md5.update(chunk)
        # Returns the hexadecimal digest
        return hash_md5.hexdigest() 
    except Exception as e:
        logging.error(f"Failed to calculate MD5 for {file_path}: {e}")
        return None

def hex_to_base64(hex_string):
    """Converts a hexadecimal string (like an MD5 hash) to a base64 encoded string."""
    try:
        # Convert hex string to raw bytes
        raw_bytes = bytes.fromhex(hex_string)
        # Base64 encode the bytes and decode to a UTF-8 string
        base64_string = base64.b64encode(raw_bytes).decode('utf-8')
        return base64_string
    except Exception as e:
        logging.error(f"Failed to convert hex to base64: {e}")
        return None

def calculate_string_md5_b64(input_string):
    """Calculates the Base64 MD5 hash of an input string (used for Step 3 Content-MD5 header)."""
    # Hash the string encoded as bytes (UTF-8 is standard)
    hash_md5 = hashlib.md5(input_string.encode('utf-8'))
    # Return the base64 encoded digest
    return base64.b64encode(hash_md5.digest()).decode('utf-8')

# --- NEW FILE STABILIZATION LOGIC ---
def wait_for_file_completion(file_path, timeout=30, interval=0.5):
    """
    Waits until the file size stabilizes (stops changing) to ensure the file 
    has been fully written by the system.
    Returns True if stable, False if timeout reached.
    """
    start_time = time.time()
    last_size = -1
    
    # Wait for the file size to stabilize for at least one interval (0.5s)
    while time.time() - start_time < timeout:
        current_size = -1
        try:
            # Check for file existence and get size
            if os.path.exists(file_path):
                current_size = os.path.getsize(file_path)
            
            # If the size is stable (same as last check) and non-zero, we are done.
            if current_size == last_size and current_size > 0:
                logging.info(f"File stabilization complete. Size: {current_size} bytes.")
                return True
            
            last_size = current_size
            time.sleep(interval)
            
        except OSError as e:
            # Handle cases where the file might be temporarily locked or moved
            logging.debug(f"OS Error while checking file size: {e}. Retrying.")
            time.sleep(interval)
            
    # If the loop finishes without returning True, it timed out
    logging.error(f"Timeout reached ({timeout}s) while waiting for file {file_path} to stabilize. Attempting upload anyway.")
    return False

# -------------------------------------


def upload_photo(file_path):
    """
    Performs the 3-step GoPhoto Ingest API workflow for a single file.
    """
    logging.info(f"Starting upload process for: {file_path}")
    
    # Base API Headers for Step 1 and Step 3
    api_headers = {
        "X-GP-ApiKey": API_KEY,
        "Content-Type": "application/json",
        "User-Agent": "GoPhotoUploaderService/1.0 (Python requests)"
    }
    initialize_url = f"{BASE_URL}/photo/upload"
    
    # Initialize variables for error handling
    photo_id = "UNKNOWN"
    raw_signature = None 
    
    # ===============================================
    # Step 1: Initialize Upload 
    # ===============================================
    try:
        if API_KEY == "YOUR_GOPHOTO_API_KEY_HERE":
            logging.error("CRITICAL WARNING: API_KEY is still set to the placeholder value. This should be updated.")
        
        # LOGGING REQUEST (Step 1)
        logging.info(f"--- Step 1 Request (Initialize) ---")
        logging.info(f"URL: {initialize_url}")
        logging.info(f"Method: POST")
        logging.info(f"Headers: {api_headers}")

        # The payload for Step 1 should be empty according to the API structure
        response = requests.post(initialize_url, headers=api_headers, json={}) 
        
        # LOGGING RESPONSE (Step 1)
        logging.info(f"--- Step 1 Response ---")
        logging.info(f"Status: {response.status_code}")
        # Try to parse JSON response body for initialization success/fail details
        try:
            init_data = response.json()
            logging.info(f"Body: {init_data}")
        except json.JSONDecodeError:
            init_data = {}
            logging.info(f"Body: {response.text}")
            
        response.raise_for_status() 
        
        photo_id = init_data.get("photo")
        raw_signature = init_data.get("signature")
        signed_url = init_data.get("signedUrl")
        
        logging.info(f"Step 1: Initialization successful. Photo ID: {photo_id}")
        logging.debug(f"Step 1 Response Details: {init_data}") 
        
    except requests.exceptions.RequestException as e:
        logging.error(f"Step 1 Failed (Initialization). Error: {e}")
        return False

    # ===============================================
    # Step 2: Upload to AWS S3 
    # ===============================================
    
    # Calculate MD5 hash of the now-stabilized local file
    md5sum_hex = calculate_md5(file_path)
    if not md5sum_hex:
        return False
        
    md5sum_b64 = hex_to_base64(md5sum_hex)
    if not md5sum_b64:
        return False

    try:
        # Essential S3 headers for PUT request
        file_size = os.path.getsize(file_path)
        s3_headers = {
            'Content-Type': 'image/jpeg',
            'Content-Length': str(file_size), 
        }

        # LOGGING REQUEST (Step 2)
        logging.info(f"--- Step 2 Request (S3 Upload) ---")
        logging.info(f"URL: {signed_url}")
        logging.info(f"Method: PUT")
        logging.info(f"Headers: {s3_headers}")
        logging.info(f"File Size: {file_size} bytes")
        
        with open(file_path, 'rb') as f:
            s3_response = requests.put(signed_url, data=f, headers=s3_headers)
            
            # LOGGING RESPONSE (Step 2)
            logging.info("--- Step 2 Response ---")
            logging.info(f"Status: {s3_response.status_code}")
            logging.info(f"Body: {s3_response.text}") 
            
            s3_response.raise_for_status() 
            logging.info("Step 2: Upload to S3 successful.")
            
    except requests.exceptions.RequestException as e:
        error_text = getattr(e.response, 'text', 'No response body available.')
        logging.error(f"Step 2 Failed (S3 Upload). Error: {e}. Response: {error_text}")
        return False

    # ===============================================
    # Step 3: Confirm Upload
    # ===============================================

    confirmation_signature = raw_signature
    logging.debug(f"Signature for Step 3: Using full signature '{confirmation_signature}'")

    # Metadata array updated to use 'filename' key
    metadata_array = [
        {"key": "filename", "value": os.path.basename(file_path)}
    ]
    if PHOTOSET_ID:
        metadata_array.append({"key": "photoset_id", "value": PHOTOSET_ID})
    logging.debug(f"Metadata array for Step 3: {metadata_array}")

    # 1. Construct the final confirmation payload 
    confirm_payload = {
        "photo": photo_id,
        "signature": confirmation_signature, # Using the full signature string
        "md5sum": md5sum_hex, # Using the hex MD5 of the file (CONFIRMED CORRECT FORMAT)
        "meta": metadata_array 
    }
    
    # Use canonical JSON serialization (sorted keys, no whitespace) 
    payload_json = json.dumps(confirm_payload, separators=(',', ':'), sort_keys=True)
    
    # Update headers 
    step3_headers = api_headers.copy()
    # Content-MD5 header is removed from Step 3 to follow the curl example/API signature rules.
    step3_headers['Content-Length'] = str(len(payload_json))
    
    # LOGGING REQUEST (Step 3)
    logging.info(f"--- Step 3 Request (Confirmation) ---")
    logging.info(f"URL: {initialize_url}")
    logging.info(f"Method: PUT")
    logging.info(f"Headers: {step3_headers}")
    logging.info(f"Payload (Body): {payload_json}")
    
    try:
        # Use updated headers and explicit JSON serialization
        confirm_response = requests.put(initialize_url, headers=step3_headers, data=payload_json)
        
        # LOGGING RESPONSE (Step 3)
        logging.info(f"--- Step 3 Response ---")
        logging.info(f"Status: {confirm_response.status_code}")
        logging.info(f"Body: {confirm_response.text}") # API usually returns JSON response

        confirm_response.raise_for_status() 
        
        # --- VERIFICATION LOGIC ---
        logging.info(f"Step 3: Upload Confirmation successful (HTTP {confirm_response.status_code}).")
        logging.info(f"VERIFIED: Photo ID: {photo_id} is queued for processing.")
        # --- END VERIFICATION ---
        
        return True
        
    except requests.exceptions.RequestException as e:
        error_text = getattr(e.response, 'text', 'No response body available.')
        logging.error(f"Step 3 Failed (Confirmation). Error: {e}. Response: {error_text}")
        return False

# --- Watchdog Event Handler (Updated to use wait_for_file_completion) ---

class PhotoUploadHandler(FileSystemEventHandler):
    """Handles file system events (specifically, file creation)."""

    def on_created(self, event):
        """Called when a file or directory is created."""
        
        if event.is_directory:
            return

        file_path = event.src_path
        file_extension = os.path.splitext(file_path)[1].lower()

        # Check for the target extension
        if file_extension in ('.jpg', '.jpeg'):
            logging.info(f"Detected new JPG file: {file_path}")
            
            # NEW: Wait for the file write operation to complete and stabilize.
            wait_for_file_completion(file_path)
            
            success = upload_photo(file_path)
            
            if success:
                try:
                    os.remove(file_path)
                    logging.info(f"Successfully deleted local file: {file_path}")
                except Exception as e:
                    logging.error(f"Failed to delete file {file_path}: {e}")
            else:
                logging.warning(f"Upload failed for {file_path}. File retained for manual inspection.")


# --- Main Application Loop (No changes) ---

if __name__ == "__main__":
    if API_KEY == "YOUR_GOPHOTO_API_KEY_HERE":
        logging.error("FATAL: Please update the API_KEY variable in the script.")
    
    if not os.path.exists(MONITOR_FOLDER):
        logging.error(f"FATAL: Monitoring folder not found: {MONITOR_FOLDER}. Please create it or correct the path.")
    
    event_handler = PhotoUploadHandler()
    observer = Observer()
    
    try:
        observer.schedule(event_handler, MONITOR_FOLDER, recursive=False)
        observer.start()
        logging.info(f"--- GoPhoto Uploader Service Started ---")
        logging.info(f"Monitoring folder: {MONITOR_FOLDER}")
        
        # Keep the main thread alive until interrupted
        while True:
            time.sleep(1)

    except KeyboardInterrupt:
        logging.info("Service stopping due to keyboard interrupt (Ctrl+C).")
    except Exception as e:
        logging.error(f"An unexpected error occurred: {e}")
    finally:
        observer.stop()
        observer.join()
        logging.info("--- GoPhoto Uploader Service Stopped ---")
