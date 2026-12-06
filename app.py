import base64
import io
import os
import tempfile

from flask import Flask, render_template, request, redirect, url_for, session, jsonify
from google import genai
from dotenv import dotenv_values
from gtts import gTTS
from faster_whisper import WhisperModel


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ENV_PATH = os.path.join(BASE_DIR, ".env")
config = dotenv_values(ENV_PATH)

api_key = config.get("GEMINI_API_KEY")

if not api_key:
    raise RuntimeError("GEMINI_API_KEY not found in .env")


app = Flask(__name__)
app.secret_key = os.environ.get(
    "FLASK_SECRET_KEY",
    "agrilingo-secret-key"
)


client = genai.Client(api_key=api_key)
GEMINI_MODEL = "gemini-3.1-flash-lite"


print("Loading local Faster-Whisper model...")

whisper_model = WhisperModel(
    "base",
    device="cpu",
    compute_type="int8"
)

print("Local Faster-Whisper model loaded.")


users = {}


class VoicePipelineError(Exception):
    def __init__(self, message, status_code=502):
        super().__init__(message)
        self.status_code = status_code


def translate_text(text, source_language, target_language):
    prompt = f"""
Translate the following text from {source_language} to {target_language}.

Return only the translation, without explanations, labels, quotation marks,
or additional formatting.

Text:
{text}
"""

    try:
        response = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=prompt
        )
    except Exception as error:
        raise VoicePipelineError(
            "Gemini translation is unavailable."
        ) from error

    translated = (response.text or "").strip()

    if not translated:
        raise VoicePipelineError(
            "Translation returned an empty response."
        )

    return translated


def rag_query(english_text):
    return (
        "Your crop's water requirement depends on the crop type, "
        "soil condition, temperature, and current moisture level."
    )


def transcribe_tamil(audio_data, content_type):
    temp_path = None

    try:
        with tempfile.NamedTemporaryFile(
            suffix=".webm",
            delete=False
        ) as temp_file:
            temp_file.write(audio_data)
            temp_path = temp_file.name

        segments, info = whisper_model.transcribe(
            temp_path,
            language="ta",
            beam_size=3
        )

        transcript = " ".join(
            segment.text.strip()
            for segment in segments
        ).strip()

        return transcript

    except Exception as error:
        raise VoicePipelineError(
            "Local Tamil speech recognition failed."
        ) from error

    finally:
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)


def synthesize_tamil(text):
    try:
        audio_buffer = io.BytesIO()
        gTTS(text=text, lang="ta").write_to_fp(audio_buffer)
        return audio_buffer.getvalue()

    except Exception as error:
        raise VoicePipelineError(
            "Tamil text-to-speech is unavailable."
        ) from error


@app.route("/")
def home():
    return render_template("landing.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]

        if username in users and users[username] == password:
            session["username"] = username
            return redirect(url_for("dashboard"))

        return render_template(
            "login.html",
            error="Invalid username or password"
        )

    return render_template("login.html")


@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]

        if username in users:
            return render_template(
                "signup.html",
                error="Username already exists"
            )

        users[username] = password
        return redirect(url_for("login"))

    return render_template("signup.html")


@app.route("/dashboard")
def dashboard():
    if "username" not in session:
        return redirect(url_for("login"))

    return render_template(
        "dashboard.html",
        username=session["username"]
    )


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))


@app.route("/chat", methods=["POST"])
def chat():
    if "username" not in session:
        return jsonify({
            "error": "You must be logged in."
        }), 401

    data = request.get_json(silent=True)

    if not data:
        return jsonify({
            "error": "No message received."
        }), 400

    user_message = data.get("message", "").strip()

    if not user_message:
        return jsonify({
            "error": "Please enter a message."
        }), 400

    prompt = f"""
You are AgriLingo, an agricultural assistant designed to help farmers.

Give clear, practical and easy-to-understand answers.

You can help with:
- Soil moisture
- Humidity
- Temperature
- Irrigation
- Crop health
- Farming practices
- Basic agricultural concepts

IMPORTANT:
AgriLingo currently does NOT have live sensor data.
Do not pretend that you have sensor readings.
If the farmer asks about current farm conditions, explain that live sensor
data is not available yet.

Farmer's question:
{user_message}
"""

    try:
        response = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=prompt
        )

        return jsonify({
            "response": response.text
        })

    except Exception:
        app.logger.exception("Gemini chat failed")

        return jsonify({
            "error": "Gemini could not process the request."
        }), 500


@app.route("/speech", methods=["POST"])
def speech():
    if "username" not in session:
        return jsonify({
            "error": "You must be logged in."
        }), 401

    audio = request.files.get("audio")

    if audio is None or not audio.filename:
        return jsonify({
            "error": "No audio received."
        }), 400

    audio_data = audio.read()

    if not audio_data:
        return jsonify({
            "error": "The recorded audio is empty."
        }), 400

    try:
        tamil_transcript = transcribe_tamil(
            audio_data,
            audio.content_type
        )

        if not tamil_transcript:
            return jsonify({
                "error": "No Tamil speech was detected."
            }), 400

        english_translation = translate_text(
            tamil_transcript,
            "Tamil",
            "English"
        )

        english_rag_response = rag_query(english_translation)

        if (
            not isinstance(english_rag_response, str)
            or not english_rag_response.strip()
        ):
            raise VoicePipelineError(
                "The RAG system returned an invalid response."
            )

        tamil_response = translate_text(
            english_rag_response,
            "English",
            "Tamil"
        )

        audio_output = synthesize_tamil(tamil_response)

        return jsonify({
            "transcript": tamil_transcript,
            "english_translation": english_translation,
            "rag_response": english_rag_response,
            "tamil_response": tamil_response,
            "audio": base64.b64encode(
                audio_output
            ).decode("ascii"),
            "audio_mime_type": "audio/mpeg"
        })

    except VoicePipelineError as error:
        app.logger.exception("Voice pipeline stage failed")

        return jsonify({
            "error": str(error)
        }), error.status_code

    except Exception:
        app.logger.exception("Speech pipeline failed")

        return jsonify({
            "error": "Unable to complete the voice response."
        }), 500


if __name__ == "__main__":
    app.run(debug=True)