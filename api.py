import os
import tempfile
import logging
from flask import Flask, request, render_template, redirect, url_for, jsonify
from flask_cors import CORS 
from werkzeug.utils import secure_filename
import google.generativeai as genai
from pydub import AudioSegment
import speech_recognition as sr
from dotenv import load_dotenv
from pydantic import BaseModel

load_dotenv()
# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__) 

app = Flask(__name__)
CORS(app)

class ScribeRequest(BaseModel):
    symptoms: str
    diagnosis: str
    medication: str
    highlights: str

app.config['MAX_CONTENT_LENGTH'] = 50 * 1024 * 1024  # 50MB max file size
app.config['UPLOAD_FOLDER'] = 'uploads'

# Ensure upload directory exists
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

# Configure Gemini AI
GEMINI_API_KEY = os.environ.get('GEMINI_API_KEY')
if GEMINI_API_KEY:
    genai.configure(api_key=GEMINI_API_KEY)
    logger.info("Gemini AI configured successfully")
else:
    logger.warning("GEMINI_API_KEY not found. AI summarization will be unavailable.")

def convert_to_wav(input_path):
    """Convert any audio file format to WAV format optimized for speech recognition"""
    try:
        # Determine output path with .wav extension
        base, _ = os.path.splitext(input_path)
        output_path = base + '.wav'

        # Load and convert audio (auto-detect format)
        audio = AudioSegment.from_file(input_path)

        # Optimize for speech recognition
        audio = audio.set_channels(1)  # Mono
        audio = audio.set_frame_rate(16000)  # 16kHz sample rate
        audio = audio.set_sample_width(2)  # 16-bit depth

        # Normalize audio
        audio = audio.normalize()

        # Export to WAV
        audio.export(output_path, format='wav')

        logger.info(f"Audio converted successfully: {input_path} -> {output_path}")
        return output_path

    except Exception as e:
        logger.error(f"Audio conversion failed: {str(e)}")
        raise Exception(f"Audio conversion failed: {str(e)}")

def transcribe_audio(audio_path):
    """Transcribe audio using Google Speech Recognition"""
    recognizer = sr.Recognizer()
    
    try:
        with sr.AudioFile(audio_path) as source:
            # Adjust for ambient noise
            recognizer.adjust_for_ambient_noise(source, duration=1)
            
            # Record audio data
            audio_data = recognizer.record(source)
            
            # Transcribe with Google Speech Recognition
            logger.info("Starting transcription...")
            text = recognizer.recognize_google(
                audio_data, 
                language='en-US',
                show_all=False
            )
            
            logger.info(f"Transcription successful: {len(text)} characters")
            return text
            
    except sr.UnknownValueError:
        error_msg = "Speech recognition could not understand the audio. Please ensure clear audio quality and try speaking more clearly."
        logger.warning(error_msg)
        return error_msg
        
    except sr.RequestError as e:
        error_msg = f"Could not request results from Google Speech Recognition service: {str(e)}"
        logger.error(error_msg)
        return error_msg
        
    except Exception as e:
        error_msg = f"Transcription error: {str(e)}"
        logger.error(error_msg)
        return error_msg

def generate_summary(text):
    print("in generate_summary", text)
    """Generate summary using Gemini AI"""
    if not GEMINI_API_KEY:
        return "AI summarization unavailable. Please configure GEMINI_API_KEY environment variable."
    
    if len(text.strip()) < 50:
        return "Text too short for meaningful summarization."
    
    try:
        
        prompt = f"""
        Transcript:
        "{text}"
        """
        instructions = """
        You are a medical scribe assistant. Given the transcript below, extract and summarize the following as a JSON object:
        {
          "symptoms": "Patient symptoms, complaints, and presenting concerns mentioned.",
          "diagnosis": "Diagnosis or main medical findings discussed.",
          "medication": "Medications mentioned, including dosage and instructions if available.",
          "highlights": "Concise summary of the main points and key highlights."
        }
        Only include medical information. Ignore unrelated content. Respond strictly in valid JSON matching the schema.
        """

        logger.info("Generating AI summary...")
        
        # Create model instance
        model = genai.GenerativeModel(
            model_name='gemini-1.5-flash',
            system_instruction=instructions
        )
        
        # Generate content
        response = model.generate_content(
            prompt,
            generation_config=genai.types.GenerationConfig(
                temperature=0.2,
                response_mime_type="application/json"
            )
        )
        
        # Parse the JSON response
        import json
        response_data = json.loads(response.text)
        summary = ScribeRequest(**response_data)
        
        logger.info(f"Summary generated successfully: {len(str(summary))} characters")
        print("Summary:", summary)
        return summary
        
    except Exception as e:
        error_msg = f"AI summarization failed: {str(e)}"
        logger.error(error_msg)
        return error_msg


@app.route('/', methods=['GET'])
def index():
    return "ScribeSystem API is running."

@app.route('/scribe', methods=['POST'])
def scribe():
    if 'file' not in request.files:
        return jsonify({'error': 'No file part in the request'}), 400

    file = request.files['file']
    if file.filename == '':
        return jsonify({'error': 'No selected file'}), 400

    filename = secure_filename(file.filename)

    try:
        # Use a temporary directory for file processing
        with tempfile.TemporaryDirectory() as tmpdir:
            file_path = os.path.join(tmpdir, filename)
            file.save(file_path)

            wav_path = convert_to_wav(file_path)
            transcript = transcribe_audio(wav_path)
            logger.info(f"Transcript: {transcript[:200]}...")  # Log first 200 chars
            
            summary = generate_summary(transcript)
            logger.info(f"Summary type: {type(summary)}")
            logger.info(f"Summary content: {summary}")
            
            # Check if summary is an error string
            if isinstance(summary, str):
                logger.error(f"Summary generation failed: {summary}")
                return jsonify({'error': summary}), 500
            
            # Convert to dict and return
            result = summary.model_dump()
            logger.info(f"Returning result: {result}")
            # Files in tmpdir are cleaned up automatically

        return jsonify(result), 200
    except Exception as e:
        logger.error(f"Processing error: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/health')
def health():
    return jsonify({'status': 'ok'})

@app.route('/api/summarize', methods=['POST'])
def summarize():
    data = request.get_json()
    text = data.get('text', '')
    summary = generate_summary(text)
    return jsonify({'summary': summary})

if __name__ == '__main__':
    app.run(debug=True, port=6000)