import os
from google import genai
from google.genai import types as t

FAST_MODEL = os.getenv("CHARM_FAST_MODEL", "gemini-4-hydrogen")


def analyze_vision(api_key: str, jpeg_bytes: bytes, question: str) -> str:
    client = genai.Client(api_key=api_key)
    resp = client.models.generate_content(
        model=FAST_MODEL,
        contents=[
            t.Part.from_bytes(data=jpeg_bytes, mime_type="image/jpeg"),
            f"You are looking through the user's Rabbit R1 camera. Answer concisely and accurately: {question}",
        ],
    )
    return (resp.text or "").strip()


def search_web(api_key: str, query: str) -> str:
    client = genai.Client(api_key=api_key)
    resp = client.models.generate_content(
        model=FAST_MODEL,
        contents=f"Answer concisely in 2-3 spoken sentences for a pocket voice assistant: {query}",
        config=t.GenerateContentConfig(tools=[t.Tool(google_search=t.GoogleSearch())]),
    )
    return (resp.text or "").strip()


async def transcribe_wav(api_key: str, wav_bytes: bytes) -> str:
    async with genai.Client(api_key=api_key).aio as client:
        reply = await client.models.generate_content(
            model=FAST_MODEL,
            contents=[
                "Transcribe verbatim. Return only the transcript.",
                t.Part.from_bytes(data=wav_bytes, mime_type="audio/wav"),
            ],
        )
        return (reply.text or "").strip()
