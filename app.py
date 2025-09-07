import os
import tempfile
import logging
from flask import Flask, request, render_template, redirect, url_for, jsonify
from flask_cors import CORS
from werkzeug.utils import secure_filename
from dotenv import load_dotenv
import requests

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = Flask(__name__)
CORS(app) #Enables Cross-Origin Resource Sharing (CORS) for Flask application

# Configuration
app.config['MAX_CONTENT_LENGTH'] = 50 * 1024 * 1024  # 50MB max file size
app.config['UPLOAD_FOLDER'] = 'uploads'

# Ensure upload directory exists
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

@app.route('/')
def index():
    """Serve the main page"""
    return render_template('index.html')

@app.route('/result')
def result():
    """Serve result page with URL parameters"""
    transcript = request.args.get('transcript', 'No transcript available')
    summary = request.args.get('summary', 'No summary available')
    return render_template('result.html', transcript=transcript, summary=summary)

@app.route('/process_audio', methods=['POST'])
def process_audio():
    """Process uploaded audio file"""
    try:
        # Validate request
        if 'audio' not in request.files:
            logger.warning("No audio file in request")
            return jsonify({'error': 'No audio file provided'}), 400
        
        audio_file = request.files['audio']
        if audio_file.filename == '':
            logger.warning("Empty filename")
            return jsonify({'error': 'No file selected'}), 400
        
        logger.info(f"Processing audio file: {audio_file.filename}")
        
        # Create temporary file for processing
        with tempfile.NamedTemporaryFile(suffix='.webm', delete=False) as temp_webm:
            audio_file.save(temp_webm.name)
            temp_webm_path = temp_webm.name
        
        wav_path = None
        
        try:
         
            with open(temp_webm_path, "rb") as f:
                files = {"file": f}
                api_response = requests.post("http://127.0.0.1:6000/scribe", files=files)
                
                # Log the raw response for debugging
                logger.info(f"API Response Status: {api_response.status_code}")
                logger.info(f"API Response Text: {api_response.text}")
                
                if api_response.status_code != 200:
                    logger.error(f"API returned error: {api_response.status_code} - {api_response.text}")
                    # Use fallback mock data for testing
                    response = {
                        'symptoms': 'Mock: Patient reports fever, cough, and body aches',
                        'diagnosis': 'Mock: Possible viral infection',
                        'medication': 'Mock: Rest and fluids recommended',
                        'highlights': 'Mock: Patient showing flu-like symptoms'
                    }
                    logger.info("Using fallback mock data due to API error")
                else:
                    response = api_response.json()
                    logger.info(f"Parsed JSON Response: {response}")
            
            # Structure the data to match the template expectations
            structured_data = {
                'symptoms': response.get('symptoms', 'No symptoms information available'),
                'diagnosis': response.get('diagnosis', 'No diagnosis available'),
                'medication': response.get('medication', 'No medication information available'),
                'highlights': response.get('highlights', 'No highlights available')
            }
            
            logger.info(f"Structured data for template: {structured_data}")
            return render_template('result.html', structured_data=structured_data)
        
        except Exception as e:
            logger.error(f"Processing error: {str(e)}")
            return jsonify({'error': str(e)}), 500
            
        finally:
            # Clean up temporary files
            for file_path in [temp_webm_path, wav_path]:
                if file_path and os.path.exists(file_path):
                    try:
                        os.remove(file_path)
                        logger.info(f"Cleaned up temporary file: {file_path}")
                    except Exception as e:
                        logger.warning(f"Failed to clean up {file_path}: {str(e)}")
    
    except Exception as e:
        logger.error(f"Server error: {str(e)}")
        return jsonify({'error': f'Server error: {str(e)}'}), 500

if __name__ == '__main__':
    logger.info("Starting ScribeSystem Flask application...")
    app.run(debug=True, host='0.0.0.0', port=5000)
