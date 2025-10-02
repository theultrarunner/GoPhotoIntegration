import os
import time
import hashlib
import requests
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

# Configuration
API_KEY = 'ffc721ab750a94908323a0e33c1e25422f9d3964e72df1ad0367e756c789e4bdbb8d8976f8645b04b2aa8f86e2e023d48e76a514444904837bcbf3cbe2a833ba.419ca7a969f2eedab77355d3eaab438895dd4e7f47aedebf'  # Replace with your GoPhoto API key
FOLDER_PATH = '/Users/Shared/GoPhoto_HotFolder'  # Replace with your folder path
API_URL = 'https://api.us1.gophoto.app/v2/photo/upload'
HEADERS = {
    'X-GP-ApiKey': API_KEY,
    'Content-Type': 'application/json'
}

# Create a photoset at startup for grouping uploads
def create_photoset():
    response = requests.post('https://api.us1.gophoto.app/v2/photoset', headers=HEADERS, json={})
    if response.status_code == 200:
        return response.json().get('id')
    else:
        print(f"Failed to create photoset: {response.text}")
        return None

PHOTOSET_ID = create_photoset()

def upload_photo(file_path):
    # Compute MD5 hash
    with open(file_path, 'rb') as f:
        file_data = f.read()
        md5_hash = hashlib.md5(file_data).hexdigest()

    # Step 1: Initialize upload
    try:
        init_response = requests.post(API_URL, headers=HEADERS, json={})
        init_response.raise_for_status()
        init_data = init_response.json()
        photo_id = init_data['photo']
        signature = init_data['signature']
        signed_url = init_data['signedUrl']
    except requests.exceptions.RequestException as e:
        print(f"Initialization failed for {file_path}: {e}")
        return False

    # Step 2: Upload to signed URL
    try:
        with open(file_path, 'rb') as f:
            upload_response = requests.put(signed_url, data=f)
        upload_response.raise_for_status()
    except requests.exceptions.RequestException as e:
        print(f"Upload failed for {file_path}: {e}")
        return False

    # Step 3: Confirm upload
    confirm_payload = {
        'photo': photo_id,
        'signature': signature,
        'md5sum': md5_hash
    }
    if PHOTOSET_ID:
        confirm_payload['photoset'] = PHOTOSET_ID  # Assign to photoset if created

    try:
        confirm_response = requests.put(API_URL, headers=HEADERS, json=confirm_payload)
        confirm_response.raise_for_status()
        print(f"Successfully uploaded and confirmed {file_path}")
        return True
    except requests.exceptions.RequestException as e:
        print(f"Confirmation failed for {file_path}: {e}")
        return False

# Event handler for watchdog
class NewFileHandler(FileSystemEventHandler):
    def on_created(self, event):
        if not event.is_directory and event.src_path.lower().endswith('.jpg'):
            if upload_photo(event.src_path):
                os.remove(event.src_path)
                print(f"Deleted local file: {event.src_path}")

if __name__ == '__main__':
    if not os.path.exists(FOLDER_PATH):
        print(f"Folder {FOLDER_PATH} does not exist. Exiting.")
        exit(1)

    event_handler = NewFileHandler()
    observer = Observer()
    observer.schedule(event_handler, FOLDER_PATH, recursive=False)
    observer.start()
    print(f"Monitoring folder: {FOLDER_PATH}")

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        observer.stop()
    observer.join()

    # Fallback Polling Loop (uncomment if watchdog is not working)
    # seen_files = set(os.listdir(FOLDER_PATH))
    # print(f"Monitoring folder: {FOLDER_PATH}")
    # while True:
    #     current_files = set(os.listdir(FOLDER_PATH))
    #     new_files = current_files - seen_files
    #     for filename in new_files:
    #         if filename.lower().endswith('.jpg'):
    #             file_path = os.path.join(FOLDER_PATH, filename)
    #             if upload_photo(file_path):
    #                 os.remove(file_path)
    #                 print(f"Deleted local file: {file_path}")
    #     seen_files = current_files
    #     time.sleep(1)