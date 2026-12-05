import logging
import os

from mistralai.client import Mistral
from tenacity import retry, stop_after_attempt, wait_exponential

LOGGER = logging.getLogger("meeting-recorder")


CR_PROMPT = """Turn the meeting transcript below into clear, accurate meeting minutes in professional English.

The transcript may identify speakers as speaker_1, speaker_2, and so on. Group related points by topic, record the decisions and actions, and attribute statements to speakers when the transcript supports it. Keep important details, omit hesitations and unnecessary repetitions, and avoid inventing information.

Use Markdown without tables and include these sections:

1. Context
2. Topics discussed
3. Decisions
4. Action items, with owners when stated
5. Summary

Transcript:

{TRANSCRIPTION}
"""


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=2, min=2, max=30))
def transcribe(audio_path: str) -> str:
    LOGGER.info("Calling Mistral transcription API for %s", audio_path)
    with open(audio_path, "rb") as fp:
        with Mistral(api_key=os.environ["MISTRAL_API_KEY"]) as mistral:
            res = mistral.audio.transcriptions.complete(
                model="voxtral-mini-latest",
                diarize=True,
                file={"content": fp, "file_name": "audio.wav"},
                timestamp_granularities=["segment"],
            )

    segments = res.segments or []
    transcription = "\n".join(
        f"[{s.start}s -> {s.end}s] {s.speaker_id} : {s.text}" for s in segments
    ) or res.text
    if not transcription or not transcription.strip():
        raise ValueError("No speech was transcribed")

    LOGGER.info("Transcription complete (%d segments)", len(segments))
    return transcription


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=2, min=2, max=30))
def generate_report(transcript: str) -> str:
    LOGGER.info("Calling Mistral chat API for summary generation")
    with Mistral(api_key=os.environ["MISTRAL_API_KEY"]) as mistral:
        response = mistral.chat.complete(
            model="mistral-medium-latest",
            messages=[
                {"role": "user", "content": CR_PROMPT.format(TRANSCRIPTION=transcript)}
            ],
        )

    LOGGER.info("Summary generated")
    return response.choices[0].message.content
