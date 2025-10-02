import os
import time
import requests
import hashlib # Required for calculating the MD5 hash
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

# --- CONFIGURATION ---
# IMPORTANT: Replace these with your actual credentials and folder path.
API_KEY = "ffc721ab750a94908323a0e33c1e25422f9d3964e72df1ad0367e756c789e4bdbb8d8976f8645b04b2aa8f86e2e023d48e76a514444904837bcbf3cbe2a833ba.419ca7a969f2eedab77355d3eaab438895dd4e7f47aedebf"
# The 'JOB_ID' will be used as the 'photoset' ID in the confirmation step.
JOB_ID = ""    # The Job/Photoset ID you want to upload to
FOLDER_TO_WATCH = "/Users/Shared/GoPhoto_HotFolder" # The full path to the folder to monitor
# --- END CONFIGURATION ---

# The GoPhoto API endpoint for initializing and confirming uploads.
API_URL = "https://api.us1.gophoto.app/v2/photo/upload"

def upload_photo(file_path):
    """
    Uploads a photo using the three-step process: initialize, upload, confirm.
    """
    if not os.path.basename(file_path).lower().endswith('.jpg'):
        return

    print(f"File detected: {os.path.basename(file_path)}. Starting upload process...")

    try:
        # --- Read file content and calculate MD5 hash ---
        with open(file_path, 'rb') as f:
            image_data = f.read()
        md5sum = hashlib.md5(image_data).hexdigest()
        print(f"  MD5 Hash: {md5sum}")

        # --- Step 1: Initialize the Upload ---
        print("  Step 1: Initializing upload...")
        init_headers = {'X-GP-ApiKey': API_KEY, 'Content-Type': 'application/json'}
        init_response = requests.post(API_URL, headers=init_headers)
        
        if init_response.status_code != 200:
            print(f"❌ ERROR: Failed to initialize upload. Status: {init_response.status_code}, Response: {init_response.text}")
            return
            
        init_data = init_response.json()
        photo_id = init_data['photo']
        signature = init_data['signature']
        signed_url = init_data['signedUrl']
        print("  ✅ Initialization successful.")

        # --- Step 2: Upload the File to the Signed URL (S3) ---
        print("  Step 2: Uploading binary data...")
        upload_headers = {'Content-Type': 'image/jpeg'}
        upload_response = requests.put(signed_url, data=image_data, headers=upload_headers)
        
        if upload_response.status_code != 200:
            print(f"❌ ERROR: File data upload failed. Status: {upload_response.status_code}, Response: {upload_response.text}")
            return
            
        print("  ✅ Binary data upload successful.")

        # --- Step 3: Confirm the Upload ---
        print("  Step 3: Confirming upload with API...")
        confirm_headers = {'X-GP-ApiKey': API_KEY, 'Content-Type': 'application/json'}
        confirm_payload = {
            "photo": photo_id,
            "signature": signature,
            "md5sum": md5sum,
            "photoset": JOB_ID, # Using JOB_ID as the photoset ID
            "meta": [] # Optional: Add metadata here if needed
        }
        confirm_response = requests.put(API_URL, headers=confirm_headers, json=confirm_payload)

        if confirm_response.status_code == 200:
            print(f"✅ Upload confirmed for {os.path.basename(file_path)}.")
            # If the final confirmation was successful, delete the local file.
            os.remove(file_path)
            print(f"🗑️  Local file deleted.")
        else:
            print(f"❌ ERROR: Upload confirmation failed. Status: {confirm_response.status_code}, Response: {confirm_response.text}")

    except requests.exceptions.RequestException as e:
        print(f"NETWORK ERROR: Could not connect. Please check your internet connection. Details: {e}")
    except FileNotFoundError:
        print(f"FILE ERROR: The file {file_path} was not found. It might have been moved.")
    except Exception as e:
        print(f"An unexpected error occurred: {e}")

# (The rest of the script remains the same as before)

class NewFileHandler(FileSystemEventHandler):
    """A handler for filesystem events, specifically for file creation."""
    def on_created(self, event):
        if not event.is_directory:
            upload_photo(event.src_path)

def start_monitoring(path):
    """Starts the folder monitoring process."""
    if not os.path.isdir(path):
        print(f"ERROR: The folder '{path}' does not exist.")
        print("Please create it or correct the FOLDER_TO_WATCH variable in the script.")
        return

    print("--------------------------------------------------")
    print("GoPhoto Auto Uploader (Updated)")
    print(f"Monitoring folder: {path}")
    print("Waiting for new .jpg files... (Press Ctrl+C to stop)")
    print("--------------------------------------------------")

    event_handler = NewFileHandler()
    observer = Observer()
    observer.schedule(event_handler, path, recursive=False)
    observer.start()

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        observer.stop()
        print("\nMonitoring stopped.")
    observer.join()

if __name__ == "__main__":
    start_monitoring(FOLDER_TO_WATCH)