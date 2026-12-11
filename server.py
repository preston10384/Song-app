"""Song -> sheet music server.

POST /transcribe  (multipart form, field "file": an audio file)
Returns MusicXML that the phone app can render as sheet music.
"""
import os
import tempfile

from basic_pitch.inference import predict
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from music21 import converter

app = FastAPI(title="Song to Sheet Music")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # tighten this before you go live
    allow_methods=["*"],
    allow_headers=["*"],
)

MAX_BYTES = 30 * 1024 * 1024  # 30 MB upload limit


@app.get("/health")
def health():
    return {"ok": True}


# Plain `def` (not async) so FastAPI runs the heavy work in a thread pool
@app.post("/transcribe")
def transcribe(file: UploadFile = File(...)):
    data = file.file.read()
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "File too large (max 30 MB).")
    if not data:
        raise HTTPException(400, "Empty file.")

    suffix = os.path.splitext(file.filename or "")[1] or ".wav"

    with tempfile.TemporaryDirectory() as tmp:
        audio_path = os.path.join(tmp, "input" + suffix)
        with open(audio_path, "wb") as f:
            f.write(data)

        # 1) Audio -> notes (Spotify Basic Pitch returns a PrettyMIDI object)
        try:
            _, midi_data, _ = predict(audio_path)
        except Exception as e:
            raise HTTPException(400, f"Could not read that audio file: {e}")

        if not midi_data.instruments or not any(
            i.notes for i in midi_data.instruments
        ):
            raise HTTPException(422, "No notes were detected in this audio.")

        midi_path = os.path.join(tmp, "notes.mid")
        midi_data.write(midi_path)

        # 2) Notes -> sheet music (music21 quantizes timing for readable notation)
        try:
            score = converter.parse(midi_path)
            xml_path = os.path.join(tmp, "score.musicxml")
            score.write("musicxml", fp=xml_path)
        except Exception as e:
            raise HTTPException(500, f"Could not build the score: {e}")

        with open(xml_path, "rb") as f:
            xml = f.read()

    return Response(
        content=xml,
        media_type="application/vnd.recordare.musicxml+xml",
        headers={"Content-Disposition": 'attachment; filename="score.musicxml"'},
    )
