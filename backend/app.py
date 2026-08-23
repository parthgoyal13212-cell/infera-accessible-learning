
      from flask import Flask, request, jsonify
from flask_cors import CORS
import os
import requests
from dotenv import load_dotenv

# File reading libraries
import pdfplumber
import docx
from PIL import Image
import pytesseract

# Tell pytesseract where Tesseract is installed (only needed on Windows)
if os.name == "nt":
    pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

load_dotenv()  # reads the .env file and loads GROQ_API_KEY from it

app = Flask(__name__)
CORS(app)  # allows your website (running on a different port) to talk to this server

UPLOAD_FOLDER = "uploads"
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

# Key is now read from the .env file, not written here directly
GROQ_API_KEY = os.getenv("GROQ_API_KEY")

# Fallback word-swap simplifier — used automatically if the AI is rate-limited or fails
EASY_WORDS = {
    "utilize": "use", "commence": "start", "terminate": "end",
    "approximately": "about", "sufficient": "enough", "assistance": "help",
    "endeavor": "try", "demonstrate": "show", "acquire": "get",
    "subsequently": "later", "numerous": "many", "consequently": "so",
    "additional": "more", "individual": "person", "require": "need",
    "obtain": "get", "purchase": "buy", "immediately": "now"
}


def fallback_simplify(text):
    import re
    result = text
    for hard, easy in EASY_WORDS.items():
        result = re.sub(r'\b' + hard + r'\b', easy, result, flags=re.IGNORECASE)

    sentences = re.split(r'(?<=[.?!])\s+', result)
    bullets = []
    for s in sentences:
        s = s.strip()
        if s:
            bullets.append("- " + s)
    return "\n".join(bullets)


def read_pdf(filepath):
    text = ""
    with pdfplumber.open(filepath) as pdf:
        for page in pdf.pages:
            page_text = page.extract_text()
            if page_text:
                text += page_text + "\n"
    return text


def read_docx(filepath):
    doc = docx.Document(filepath)
    text = "\n".join([para.text for para in doc.paragraphs])
    return text


def read_txt(filepath):
    with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()


def read_image(filepath):
    image = Image.open(filepath)
    text = pytesseract.image_to_string(image)
    return text


@app.route("/extract-text", methods=["POST"])
def extract_text():
    if "file" not in request.files:
        return jsonify({"error": "No file uploaded"}), 400

    file = request.files["file"]
    filename = file.filename
    filepath = os.path.join(UPLOAD_FOLDER, filename)
    file.save(filepath)

    ext = filename.lower().split(".")[-1]

    try:
        if ext == "pdf":
            text = read_pdf(filepath)
        elif ext == "docx":
            text = read_docx(filepath)
        elif ext == "txt":
            text = read_txt(filepath)
        elif ext in ["jpg", "jpeg", "png"]:
            text = read_image(filepath)
        else:
            return jsonify({"error": "Unsupported file type: " + ext}), 400

        return jsonify({"text": text})

    except Exception as e:
        return jsonify({"error": str(e)}), 500

    finally:
        # clean up uploaded file after reading (ignore if Windows is still holding a lock on it)
        try:
            if os.path.exists(filepath):
                os.remove(filepath)
        except PermissionError:
            pass


@app.route("/simplify", methods=["POST"])
def simplify():
    data = request.get_json()
    text = data.get("text", "")

    if not text.strip():
        return jsonify({"error": "No text provided"}), 400

    try:
        response = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={
                "Authorization": "Bearer " + GROQ_API_KEY,
                "Content-Type": "application/json"
            },
            json={
                "model": "openai/gpt-oss-20b",
                "messages": [
                    {
                        "role": "user",
                        "content": "Rewrite the following text in very simple, easy-to-understand language for a student. Break it into short bullet points, one idea per line. Start each line with a dash (-). Use short sentences and everyday words:\n\n" + text
                    }
                ]
            }
        )
        result = response.json()

        if "choices" in result:
            simple_text = result["choices"][0]["message"]["content"]
            return jsonify({"simple_text": simple_text, "source": "ai"})
        else:
            print("GROQ ERROR:", result)  # shows in your Command Prompt window
            # Fall back to the free rule-based simplifier instead of failing
            return jsonify({"simple_text": fallback_simplify(text), "source": "fallback"})

    except Exception as e:
        print("SIMPLIFY EXCEPTION:", str(e))  # shows the real reason in Command Prompt
        # Fall back to the free rule-based simplifier instead of failing
        return jsonify({"simple_text": fallback_simplify(text), "source": "fallback"})


@app.route("/", methods=["GET"])
def home():
    return "Accessible Learning backend is running!"


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
