
import os

os.environ["TF_CPP_MIN_LOG_LEVEL"] = "3"
os.environ["TF_ENABLE_ONEDNN_OPTS"] = "0"
os.environ["ABSL_MIN_LOG_LEVEL"] = "3"
os.environ["TOKENIZERS_PARALLELISM"] = "false"
os.environ["OMP_NUM_THREADS"] = "4"
os.environ["MKL_NUM_THREADS"] = "4"
os.environ["OPENBLAS_NUM_THREADS"] = "4"
os.environ["NUMEXPR_NUM_THREADS"] = "4"

import base64
import hashlib
import io
import re
import csv
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path

import chromadb
import requests
import serial
import torch


torch.set_num_threads(4)
try:
    torch.set_num_interop_threads(1)
except RuntimeError:
    pass

from flask import Flask, request, jsonify, render_template_string, session
from flask_cors import CORS
from faster_whisper import WhisperModel
from gtts import gTTS
from pypdf import PdfReader
from sklearn.feature_extraction.text import HashingVectorizer
from transformers import (
    AutoTokenizer,
    AutoModelForCausalLM,
    AutoModelForSeq2SeqLM,
)

BASE_DIR = Path(__file__).resolve().parent

PDF_FILE = BASE_DIR / "content.pdf"
CHROMA_DIR = BASE_DIR / "chroma_db"

WHISPER_DIR = Path(r"D:\Whispermodel")
TRANSLATION_DIR = Path(r"D:\TranslationModels\nllb-200-distilled-600M")
QWEN_DIR = Path(r"D:\llm_models\models--Qwen--Qwen2.5-0.5B-Instruct")

SERIAL_PORT = "COM3"
SERIAL_BAUDRATE = 115200
WEATHER_REFRESH_SECONDS = 900
COLLECTION_NAME = "agril_ingo_content"

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024
app.secret_key = os.environ.get(
    "FLASK_SECRET_KEY",
    "agril ingo-local-testing-key",
)
CORS(app)

SENSOR_DATA = {
    "soil_moisture": None,
    "temperature": None,
    "humidity": None,
    "mq135": None,
    "last_update": None,
    "connected": False,
}

WEATHER_DATA = {
    "temperature": None,
    "humidity": None,
    "apparent_temperature": None,
    "precipitation": None,
    "wind_speed": None,
    "weather_code": None,
    "updated_at": None,
    "location_received": False,
    "error": None,
}

CURRENT_LOCATION = {
    "latitude": None,
    "longitude": None,
}

SENSOR_LOCK = threading.Lock()
WEATHER_LOCK = threading.Lock()
LOCATION_LOCK = threading.Lock()

vectorizer = HashingVectorizer(
    n_features=2048,
    alternate_sign=False,
    norm="l2",
    ngram_range=(1, 2),
)


def load_models():
    print("Checking CUDA...", flush=True)

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA GPU is unavailable. Qwen requires CUDA.")

    if not PDF_FILE.is_file():
        raise FileNotFoundError(f"PDF not found: {PDF_FILE}")

    if not TRANSLATION_DIR.is_dir():
        raise FileNotFoundError(
            f"Translation model directory not found: {TRANSLATION_DIR}"
        )

    snapshots = sorted((QWEN_DIR / "snapshots").glob("*"))

    if not snapshots:
        raise FileNotFoundError(f"Qwen snapshot not found in {QWEN_DIR}")

    print("Loading local Qwen tokenizer...", flush=True)

    qwen_tokenizer = AutoTokenizer.from_pretrained(
        str(snapshots[0]),
        local_files_only=True,
    )

    print("Loading Qwen on GPU...", flush=True)

    qwen_model = AutoModelForCausalLM.from_pretrained(
        str(snapshots[0]),
        torch_dtype=torch.float16,
        local_files_only=True,
    ).to("cuda")

    qwen_model.eval()

    print(f"Qwen loaded on {torch.cuda.get_device_name(0)}.", flush=True)

    print("Loading Faster-Whisper on CPU...", flush=True)

    whisper_model = WhisperModel(
        "large-v3",
        device="cpu",
        compute_type="int8",
        download_root=str(WHISPER_DIR),
        cpu_threads=4,
        num_workers=1,
    )

    print("Faster-Whisper loaded.", flush=True)

    print("Loading local NLLB tokenizers...", flush=True)

    tamil_tokenizer = AutoTokenizer.from_pretrained(
        str(TRANSLATION_DIR),
        src_lang="tam_Taml",
        local_files_only=True,
    )

    english_tokenizer = AutoTokenizer.from_pretrained(
        str(TRANSLATION_DIR),
        src_lang="eng_Latn",
        local_files_only=True,
    )

    print("Loading NLLB weights on CPU...", flush=True)

    translation_model = AutoModelForSeq2SeqLM.from_pretrained(
        str(TRANSLATION_DIR),
        local_files_only=True,
        torch_dtype=torch.float32,
        low_cpu_mem_usage=False,
        use_safetensors=any(TRANSLATION_DIR.glob("*.safetensors")),
    )

    translation_model.to("cpu")
    translation_model.eval()

    print("NLLB loaded on CPU.", flush=True)

    return (
        qwen_tokenizer,
        qwen_model,
        whisper_model,
        tamil_tokenizer,
        english_tokenizer,
        translation_model,
    )


(
    qwen_tokenizer,
    qwen_model,
    whisper_model,
    tamil_tokenizer,
    english_tokenizer,
    translation_model,
) = load_models()


def extract_pdf_chunks(pdf_path, chunk_size=1200, overlap=200):
    reader = PdfReader(str(pdf_path))
    chunks = []

    print(f"Reading {len(reader.pages)} PDF pages...", flush=True)

    for page_number, page in enumerate(reader.pages, start=1):
        text = page.extract_text()

        if not text or not text.strip():
            continue

        text = " ".join(text.split())

        for start in range(0, len(text), chunk_size - overlap):
            chunk = text[start:start + chunk_size].strip()

            if chunk:
                chunks.append({
                    "text": chunk,
                    "page": page_number,
                })

    if not chunks:
        raise ValueError(
            "No extractable text found in content.pdf. "
            "Scanned pages require OCR."
        )

    return chunks


def build_rag_index():
    print("Initializing ChromaDB...", flush=True)

    pdf_hash = hashlib.sha256(PDF_FILE.read_bytes()).hexdigest()
    client = chromadb.PersistentClient(path=str(CHROMA_DIR))

    try:
        collection = client.get_collection(COLLECTION_NAME)

        if collection.metadata.get("pdf_sha256") != pdf_hash:
            client.delete_collection(COLLECTION_NAME)
            collection = None

    except Exception:
        collection = None

    if collection is None:
        collection = client.create_collection(
            name=COLLECTION_NAME,
            metadata={
                "hnsw:space": "cosine",
                "pdf_sha256": pdf_hash,
            },
        )

    if collection.count() == 0:
        chunks = extract_pdf_chunks(PDF_FILE)

        for start in range(0, len(chunks), 100):
            batch = chunks[start:start + 100]
            texts = [item["text"] for item in batch]

            embeddings = vectorizer.transform(texts).toarray().tolist()

            collection.add(
                ids=[
                    f"pdf_{start + i}"
                    for i in range(len(batch))
                ],
                documents=texts,
                embeddings=embeddings,
                metadatas=[
                    {"page": item["page"]}
                    for item in batch
                ],
            )

            print(
                f"Indexed {min(start + 100, len(chunks))}/{len(chunks)} chunks",
                flush=True,
            )

    print(f"ChromaDB ready: {collection.count()} chunks.", flush=True)

    return client, collection


chroma_client, collection = build_rag_index()


def retrieve_context(query, top_k=5):
    if collection.count() == 0:
        return "No agricultural PDF information is indexed.", []

    embedding = vectorizer.transform([query]).toarray().tolist()

    result = collection.query(
        query_embeddings=embedding,
        n_results=min(top_k, collection.count()),
        include=["documents", "metadatas", "distances"],
    )

    documents = result.get("documents", [[]])[0]
    metadatas = result.get("metadatas", [[]])[0]

    passages = []
    pages = []

    for document, metadata in zip(documents, metadatas):
        page = metadata.get("page", "?")
        passages.append(f"[PDF page {page}]\n{document}")

        if page not in pages:
            pages.append(page)

    return "\n\n".join(passages), pages


def canonical_sensor_name(name):
    name = name.strip().lower().replace("_", " ")

    if "soil" in name and "moisture" in name:
        return "soil_moisture"

    if "temperature" in name or name in ("temp", "temp c"):
        return "temperature"

    if "humidity" in name:
        return "humidity"

    if "mq135" in name:
        return "mq135"

    return None


def parse_sensor_value(value, field):
    value = str(value).strip().lower()
    value = re.sub(r"\s*(°c|c|%)\s*$", "", value)

    try:
        number = float(value)

        if number != number or number in (float("inf"), float("-inf")):
            if value == "nan" and field in ("temperature", "humidity"):
                return 0.0
            return None

        if field in ("soil_moisture", "mq135"):
            return int(number)

        return number

    except (ValueError, TypeError):
        return None


def update_sensor_data(values):
    updated = {}

    for field in ("soil_moisture", "temperature", "humidity", "mq135"):
        if field not in values:
            continue

        value = parse_sensor_value(values[field], field)

        if value is not None:
            updated[field] = value

    if updated:
        with SENSOR_LOCK:
            SENSOR_DATA.update(updated)
            SENSOR_DATA["last_update"] = datetime.now().isoformat(
                timespec="seconds"
            )


def parse_sensor_line(line, csv_header):
    line = line.strip()

    if not line:
        return csv_header

    if "," in line:
        fields = next(csv.reader([line]))
        names = [canonical_sensor_name(field) for field in fields]

        if any(name is not None for name in names):
            return names

        if csv_header and len(fields) == len(csv_header):
            update_sensor_data({
                name: value
                for name, value in zip(csv_header, fields)
                if name is not None
            })
            return csv_header

        if len(fields) == 4:
            # ESP32 CSV order: soil,mq135,temperature,humidity
            update_sensor_data({
                "soil_moisture": fields[0],
                "mq135": fields[1],
                "temperature": fields[2],
                "humidity": fields[3],
            })

        return csv_header

    match = re.match(r"^\s*([^:]+):\s*(.*?)\s*$", line)

    if match:
        field = canonical_sensor_name(match.group(1))

        if field:
            update_sensor_data({field: match.group(2)})

    return csv_header


def serial_sensor_worker():
    while True:
        try:
            with serial.Serial(
                SERIAL_PORT,
                SERIAL_BAUDRATE,
                timeout=1,
            ) as connection:

                with SENSOR_LOCK:
                    SENSOR_DATA["connected"] = True

                print(f"Connected to sensor board on {SERIAL_PORT}.", flush=True)

                csv_header = None

                while True:
                    raw_line = connection.readline()

                    if not raw_line:
                        continue

                    line = raw_line.decode(
                        "utf-8",
                        errors="ignore",
                    ).strip()

                    csv_header = parse_sensor_line(line, csv_header)

        except (serial.SerialException, OSError) as error:
            with SENSOR_LOCK:
                SENSOR_DATA["connected"] = False

            print(f"Serial unavailable; retrying: {error}", flush=True)
            time.sleep(5)


def fetch_weather(latitude, longitude):
    try:
        response = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": latitude,
                "longitude": longitude,
                "current": (
                    "temperature_2m,"
                    "relative_humidity_2m,"
                    "apparent_temperature,"
                    "precipitation,"
                    "wind_speed_10m,"
                    "weather_code"
                ),
                "timezone": "auto",
            },
            timeout=15,
        )

        response.raise_for_status()
        current = response.json().get("current", {})

        if not current:
            raise ValueError("Weather API returned no current conditions.")

        with WEATHER_LOCK:
            WEATHER_DATA.update({
                "temperature": current.get("temperature_2m"),
                "humidity": current.get("relative_humidity_2m"),
                "apparent_temperature": current.get("apparent_temperature"),
                "precipitation": current.get("precipitation"),
                "wind_speed": current.get("wind_speed_10m"),
                "weather_code": current.get("weather_code"),
                "updated_at": datetime.now().isoformat(timespec="seconds"),
                "location_received": True,
                "error": None,
            })

        print("Weather data updated.", flush=True)

    except Exception as error:
        with WEATHER_LOCK:
            WEATHER_DATA["error"] = str(error)

        print(f"Weather update failed: {error}", flush=True)


def weather_worker():
    while True:
        with LOCATION_LOCK:
            latitude = CURRENT_LOCATION["latitude"]
            longitude = CURRENT_LOCATION["longitude"]

        if latitude is not None and longitude is not None:
            fetch_weather(latitude, longitude)

        time.sleep(WEATHER_REFRESH_SECONDS)


def get_environment_context():
    with SENSOR_LOCK:
        sensors = SENSOR_DATA.copy()

    with WEATHER_LOCK:
        weather = WEATHER_DATA.copy()

    sensor_text = (
        f"Soil moisture raw reading: {sensors['soil_moisture']}; "
        f"DHT11 temperature: {sensors['temperature']} °C; "
        f"DHT11 humidity: {sensors['humidity']}%; "
        f"MQ135 raw reading: {sensors['mq135']}; "
        f"Serial connected: {sensors['connected']}; "
        f"Last sensor update: {sensors['last_update']}."
    )

    weather_text = (
        f"Weather temperature: {weather['temperature']} °C; "
        f"Outdoor relative humidity: {weather['humidity']}%; "
        f"Feels-like temperature: {weather['apparent_temperature']} °C; "
        f"Precipitation: {weather['precipitation']} mm; "
        f"Wind speed: {weather['wind_speed']} km/h; "
        f"Weather code: {weather['weather_code']}; "
        f"Last weather update: {weather['updated_at']}."
    )

    return (
        "CURRENT ENVIRONMENT DATA\n"
        + sensor_text
        + "\n"
        + weather_text
        + "\nUse the agricultural PDF and environment readings together. "
        "Distinguish outdoor weather from local DHT11 measurements. "
        "Soil moisture and MQ135 readings are raw sensor values, not "
        "calibrated percentages or gas concentrations. Do not infer "
        "irrigation needs from raw values without calibration and crop "
        "context. Missing readings must be described as unavailable. "
        "Do not invent sensor values or weather conditions."
    )


def generate_answer(user_message):
    context, source_pages = retrieve_context(user_message)
    environment = get_environment_context()

    messages = [
        {
            "role": "system",
            "content": (
                "You are AgriLingo, an agricultural assistant. "
                "Answer using retrieved agricultural PDF passages and "
                "the supplied current environment data. Give practical, "
                "clear answers. Do not invent facts, sensor readings, "
                "weather observations or citations. Cite relevant PDF "
                "passages using their exact page labels. If information "
                "is missing, explain the limitation.\n\n"
                "AGRICULTURAL PDF:\n"
                + context
                + "\n\n"
                + environment
            ),
        },
    ]

    history = session.get("chat_history", [])
    messages.extend(history[-8:])
    messages.append({"role": "user", "content": user_message})

    inputs = qwen_tokenizer.apply_chat_template(
        messages,
        add_generation_prompt=True,
        return_tensors="pt",
        return_dict=True,
    ).to("cuda")

    with torch.inference_mode():
        output = qwen_model.generate(
            **inputs,
            max_new_tokens=512,
            do_sample=False,
            pad_token_id=qwen_tokenizer.eos_token_id,
        )

    answer = qwen_tokenizer.decode(
        output[0][inputs["input_ids"].shape[1]:],
        skip_special_tokens=True,
    ).strip()

    if not answer:
        answer = "Sorry, I could not generate a response."

    history.extend([
        {"role": "user", "content": user_message},
        {"role": "assistant", "content": answer},
    ])

    session["chat_history"] = history[-10:]

    return answer, source_pages


def translate_text(text, source_language, target_language):
    language_codes = {
        "Tamil": "tam_Taml",
        "English": "eng_Latn",
    }

    if source_language not in language_codes or target_language not in language_codes:
        raise ValueError("Unsupported translation language.")

    tokenizer = (
        tamil_tokenizer
        if source_language == "Tamil"
        else english_tokenizer
    )

    inputs = tokenizer(
        text,
        return_tensors="pt",
        truncation=True,
        max_length=512,
    )

    with torch.inference_mode():
        output = translation_model.generate(
            **inputs,
            forced_bos_token_id=tokenizer.convert_tokens_to_ids(
                language_codes[target_language]
            ),
            max_new_tokens=256,
            num_beams=3,
        )

    return tokenizer.batch_decode(
        output,
        skip_special_tokens=True,
    )[0].strip()


def transcribe_tamil(audio_data):
    temp_path = None

    try:
        with tempfile.NamedTemporaryFile(
            suffix=".webm",
            delete=False,
        ) as temp_file:
            temp_file.write(audio_data)
            temp_path = temp_file.name

        if len(audio_data) < 2048:
            raise ValueError("Recording is too short or empty. Please record for at least 2 seconds.")

        segments, _ = whisper_model.transcribe(
            temp_path,
            language="ta",
            beam_size=1,
            best_of=1,
            language_detection_threshold=0.5,
            condition_on_previous_text=False,
            vad_filter=True,
            vad_parameters={
                "max_speech_duration_s": 15,
                "min_silence_duration_ms": 500,
            },
        )

        # Consume the generator here so transcription errors are caught by the caller.
        transcript_parts = []
        for segment in segments:
            if segment.text and segment.text.strip():
                transcript_parts.append(segment.text.strip())

        return " ".join(transcript_parts).strip()

    finally:
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)


def synthesize_tamil(text):
    audio_buffer = io.BytesIO()
    gTTS(text=text, lang="ta").write_to_fp(audio_buffer)
    return audio_buffer.getvalue()


HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AgriLingo</title>
<style>
*{box-sizing:border-box}
body{font-family:Arial,sans-serif;max-width:800px;margin:35px auto;padding:0 16px;background:#f4f7f3;color:#202820}
h1{color:#247342;margin-bottom:5px}
.sub{color:#68736a;margin-bottom:20px}
.panel{background:white;border:1px solid #ddd;border-radius:10px;padding:14px;margin-bottom:14px}
#chat{background:white;border:1px solid #ddd;border-radius:12px;padding:16px;min-height:250px;max-height:420px;overflow-y:auto}
.msg{padding:12px;border-radius:9px;margin:10px 0;white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.5}
.user{background:#e5f3e8}
.bot{background:#f0f2f0}
textarea{width:100%;margin-top:12px;padding:12px;border:1px solid #cbd2cb;border-radius:8px;font:inherit;resize:vertical}
button{padding:10px 14px;margin:8px 5px 8px 0;border:0;border-radius:7px;background:#287747;color:white;cursor:pointer}
button:disabled{opacity:.5}
#status{font-size:13px;color:#68736a}
.sources{font-size:12px;color:#59665a;margin-top:8px}
#environment{white-space:pre-wrap;line-height:1.6;font-size:14px}
#voiceOutput{background:white;border-radius:8px;margin-top:12px;padding:12px;white-space:pre-wrap;overflow-wrap:anywhere}
audio{width:100%;margin-top:10px}
</style>
</head>
<body>
<h1>AgriLingo</h1>
<div class="sub">Agricultural assistant · Local Qwen + PDF RAG</div>

<div class="panel">
<strong>Environment</strong>
<p id="locationStatus">Requesting location permission...</p>
<div id="environment">Waiting for weather and sensor data...</div>
<button onclick="requestLocation()">Update my location</button>
<button onclick="refreshEnvironment()">Refresh readings</button>
</div>

<div id="chat"></div>
<textarea id="message" rows="3" placeholder="Ask about irrigation, soil, crops, weather..."></textarea>
<button id="send" onclick="sendMessage()">Send</button>
<button id="record" onclick="startRecording()">Record Tamil</button>
<button id="stop" onclick="stopRecording()" disabled>Stop</button>
<p id="status">Ready</p>
<div id="voiceOutput"></div>

<script>
const chat = document.getElementById('chat');
const statusText = document.getElementById('status');
const environment = document.getElementById('environment');
const locationStatus = document.getElementById('locationStatus');
const voiceOutput = document.getElementById('voiceOutput');

let recorder = null;
let chunks = [];

function addMessage(role, text, sources = []) {
    const div = document.createElement('div');
    div.className = 'msg ' + role;
    div.textContent = (role === 'user' ? 'You: ' : 'AgriLingo: ') + text;

    if (role === 'bot' && sources.length) {
        const sourceDiv = document.createElement('div');
        sourceDiv.className = 'sources';
        sourceDiv.textContent = 'PDF pages: ' +
            sources.map(page => 'Page ' + page).join(', ');
        div.appendChild(sourceDiv);
    }

    chat.appendChild(div);
    chat.scrollTop = chat.scrollHeight;
}

async function sendMessage() {
    const input = document.getElementById('message');
    const button = document.getElementById('send');
    const message = input.value.trim();

    if (!message) return;

    input.value = '';
    addMessage('user', message);
    statusText.textContent = 'Generating response...';
    button.disabled = true;

    try {
        const response = await fetch('/chat', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({message})
        });

        const data = await response.json();
        if (!response.ok) throw new Error(data.error || 'Request failed.');

        addMessage('bot', data.response, data.sources || []);
        statusText.textContent = 'Ready';
    } catch (error) {
        addMessage('bot', error.message);
        statusText.textContent = 'Request failed';
    } finally {
        button.disabled = false;
    }
}

document.getElementById('message').addEventListener('keydown', event => {
    if (event.key === 'Enter' && !event.shiftKey) {
        event.preventDefault();
        sendMessage();
    }
});

function requestLocation() {
    if (!navigator.geolocation) {
        locationStatus.textContent = 'Geolocation is not supported by this browser.';
        return;
    }

    locationStatus.textContent = 'Requesting your current location...';

    navigator.geolocation.getCurrentPosition(
        async position => {
            try {
                const response = await fetch('/location', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({
                        latitude: position.coords.latitude,
                        longitude: position.coords.longitude
                    })
                });

                const data = await response.json();

                if (!response.ok) throw new Error(data.error || 'Weather request failed.');

                locationStatus.textContent =
                    'Location received. Weather updated from your coordinates.';
                await refreshEnvironment();
            } catch (error) {
                locationStatus.textContent = error.message;
            }
        },
        error => {
            locationStatus.textContent =
                'Location unavailable: ' + error.message +
                '. Allow location access and try again.';
        },
        {enableHighAccuracy: false, timeout: 15000, maximumAge: 300000}
    );
}

async function refreshEnvironment() {
    try {
        const response = await fetch('/environment');
        const data = await response.json();

        const s = data.sensors;
        const w = data.weather;

        environment.textContent =
            'Soil moisture (raw): ' + (s.soil_moisture ?? 'Unavailable') + '\\n' +
            'DHT11 temperature: ' + (s.temperature ?? 'Unavailable') + ' °C\\n' +
            'DHT11 humidity: ' + (s.humidity ?? 'Unavailable') + '%\\n' +
            'MQ135 (raw): ' + (s.mq135 ?? 'Unavailable') + '\\n' +
            'COM5 connected: ' + s.connected + '\\n' +
            'Sensor updated: ' + (s.last_update ?? 'Not received') + '\\n\\n' +
            'Outdoor temperature: ' + (w.temperature ?? 'Unavailable') + ' °C\\n' +
            'Outdoor humidity: ' + (w.humidity ?? 'Unavailable') + '%\\n' +
            'Feels like: ' + (w.apparent_temperature ?? 'Unavailable') + ' °C\\n' +
            'Precipitation: ' + (w.precipitation ?? 'Unavailable') + ' mm\\n' +
            'Wind: ' + (w.wind_speed ?? 'Unavailable') + ' km/h\\n' +
            'Weather updated: ' + (w.updated_at ?? 'Not available') + '\\n' +
            'Weather status: ' + (w.error || 'OK');
    } catch (error) {
        environment.textContent = 'Unable to retrieve environment data: ' + error.message;
    }
}

async function startRecording() {
    try {
        const stream = await navigator.mediaDevices.getUserMedia({audio: true});
        const mimeType = MediaRecorder.isTypeSupported('audio/webm;codecs=opus')
            ? 'audio/webm;codecs=opus' : 'audio/webm';

        recorder = new MediaRecorder(stream, {mimeType});
        chunks = [];

        recorder.ondataavailable = event => {
            if (event.data.size) chunks.push(event.data);
        };

        recorder.onstop = async () => {
            stream.getTracks().forEach(track => track.stop());
            await sendAudio();
        };

        recorder.start();
        document.getElementById('record').disabled = true;
        document.getElementById('stop').disabled = false;
        statusText.textContent = 'Recording Tamil speech...';
    } catch (error) {
        statusText.textContent = 'Microphone error: ' + error.message;
    }
}

function stopRecording() {
    if (recorder && recorder.state !== 'inactive') recorder.stop();
    document.getElementById('record').disabled = false;
    document.getElementById('stop').disabled = true;
    statusText.textContent = 'Processing speech...';
}

async function sendAudio() {
    const form = new FormData();
    form.append('audio', new Blob(chunks, {type: 'audio/webm'}), 'recording.webm');

    try {
        const response = await fetch('/speech', {method: 'POST', body: form});
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || 'Speech request failed.');

        addMessage('user', data.transcript);
        addMessage('bot', data.tamil_response, data.sources || []);

        voiceOutput.replaceChildren();

        const translation = document.createElement('p');
        translation.textContent = 'English translation: ' + data.english_translation;
        voiceOutput.appendChild(translation);

        const answer = document.createElement('p');
        answer.textContent = 'English answer: ' + data.rag_response;
        voiceOutput.appendChild(answer);

        if (data.audio) {
            const player = document.createElement('audio');
            player.controls = true;
            player.src = 'data:' + data.audio_mime_type + ';base64,' + data.audio;
            voiceOutput.appendChild(player);
            statusText.textContent = 'Ready';
        } else {
            statusText.textContent = 'Voice output unavailable (no internet). Showing text only.';
        }
        await refreshEnvironment();
    } catch (error) {
        statusText.textContent = error.message;
    }
}

requestLocation();
refreshEnvironment();
setInterval(refreshEnvironment, 5000);
</script>
</body>
</html>
"""


@app.route("/")
def index():
    return render_template_string(HTML)


@app.route("/location", methods=["POST"])
def set_location():
    data = request.get_json(silent=True) or {}

    try:
        latitude = float(data["latitude"])
        longitude = float(data["longitude"])

        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            raise ValueError("Coordinates are out of range.")

    except (KeyError, TypeError, ValueError):
        return jsonify({"error": "Valid latitude and longitude are required."}), 400

    with LOCATION_LOCK:
        CURRENT_LOCATION["latitude"] = latitude
        CURRENT_LOCATION["longitude"] = longitude

    fetch_weather(latitude, longitude)

    with WEATHER_LOCK:
        if WEATHER_DATA["error"]:
            return jsonify({
                "error": "Location received, but weather retrieval failed: "
                         + WEATHER_DATA["error"]
            }), 502

    return jsonify({"message": "Location received and weather updated."})


@app.route("/environment", methods=["GET"])
def environment_endpoint():
    with SENSOR_LOCK:
        sensors = SENSOR_DATA.copy()

    with WEATHER_LOCK:
        weather = WEATHER_DATA.copy()

    return jsonify({
        "sensors": sensors,
        "weather": weather,
    })


@app.route("/chat", methods=["POST"])
def chat():
    data = request.get_json(silent=True) or {}
    message = data.get("message", "").strip()

    if not message:
        return jsonify({"error": "Please enter a message."}), 400

    try:
        response, sources = generate_answer(message)

        return jsonify({
            "response": response,
            "sources": sources,
        })

    except Exception:
        app.logger.exception("Chat request failed")
        return jsonify({
            "error": "Unable to generate a response. Check terminal logs."
        }), 500


@app.route("/speech", methods=["POST"])
def speech():
    audio = request.files.get("audio")

    if audio is None:
        return jsonify({"error": "No audio received."}), 400

    audio_data = audio.read()

    if not audio_data:
        return jsonify({"error": "Recorded audio is empty."}), 400

    try:
        transcript = transcribe_tamil(audio_data)

        if not transcript:
            return jsonify({"error": "No Tamil speech detected."}), 400

        english_translation = translate_text(
            transcript,
            "Tamil",
            "English",
        )

        answer, sources = generate_answer(english_translation)

        tamil_response = translate_text(
            answer,
            "English",
            "Tamil",
        )

        try:
            audio_output = synthesize_tamil(tamil_response)
            audio_base64 = base64.b64encode(audio_output).decode("ascii")
        except Exception:
            app.logger.warning("Tamil text-to-speech failed (no internet?)")
            audio_base64 = None

        return jsonify({
            "transcript": transcript,
            "english_translation": english_translation,
            "rag_response": answer,
            "tamil_response": tamil_response,
            "sources": sources,
            "audio": audio_base64,
            "audio_mime_type": "audio/mpeg",
        })

    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    except RuntimeError as error:
        app.logger.exception("Speech pipeline failed")
        if "mkl_malloc" in str(error).lower() or "memory" in str(error).lower():
            return jsonify({
                "error": (
                    "Whisper ran out of available CPU memory. Try a shorter "
                    "recording, close memory-heavy applications, and retry."
                )
            }), 503
        return jsonify({
            "error": "Unable to complete speech processing. Check terminal logs."
        }), 500
    except Exception:
        app.logger.exception("Speech pipeline failed")
        return jsonify({
            "error": "Unable to complete speech processing. Check terminal logs."
        }), 500


if __name__ == "__main__":
    threading.Thread(
        target=serial_sensor_worker,
        daemon=True,
        name="sensor-reader",
    ).start()

    threading.Thread(
        target=weather_worker,
        daemon=True,
        name="weather-reader",
    ).start()

    print("Starting AgriLingo Flask server...", flush=True)

    app.run(
        host="127.0.0.1",
        port=5000,
        debug=False,
        use_reloader=False,
        threaded=True,
    )
