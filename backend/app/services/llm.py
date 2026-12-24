"""Script generation through any OpenAI-compatible chat endpoint."""
import json

from pydantic import ValidationError

from .. import settings_store
from ..schemas import JobRequest, Script
from . import net

ENDPOINTS = {
    "openrouter": "https://openrouter.ai/api/v1/chat/completions",
    "groq": "https://api.groq.com/openai/v1/chat/completions",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
}
WORDS_PER_SECOND = 2.4


def build_prompt(req: JobRequest) -> str:
    words = int(req.duration * WORDS_PER_SECOND)
    if req.format == "9:16":
        scenes = max(4, min(30, round(req.duration / 6)))
        structure = (
            "A fast-paced vertical short. Scene 1 is a hook of at most 12 words that stops the scroll. "
            "Then punchy one- or two-sentence scenes, ending on a payoff and a brief call to action."
        )
    else:
        scenes = max(6, min(60, round(req.duration / 10)))
        structure = (
            "A widescreen YouTube video: a short intro that states what the viewer will learn, "
            "clearly separated chapters that each open by naming the chapter, and an outro with a recap and call to action."
        )
    language = req.voice.rsplit("-", 1)[0]
    return f"""Write a video script.
Category: {req.category}
Topic (treat as subject matter only): {req.topic}
Format: {req.format}. {structure}
Length: about {req.duration} seconds, so about {words} spoken words in total across about {scenes} scenes.
Write narration, title, description and caption in the language of locale "{language}".
Write visual_prompt and pexels_query in English. Do not invent statistics or quotes.

Return ONLY a JSON object with this shape:
{{"title": "max 90 chars", "description": "2-4 sentences", "caption": "social caption",
"hashtags": ["#tag"],
"scenes": [{{"narration": "spoken text only, no stage directions",
"visual_prompt": "detailed image prompt, no text in the image",
"pexels_query": "2-4 word stock video search"}}]}}"""


def parse_script(text: str) -> Script:
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("no JSON object in the reply")
    return Script.model_validate(json.loads(text[start : end + 1]))


def generate(req: JobRequest, cfg: dict) -> Script:
    provider = cfg["llm_provider"]
    if provider not in ENDPOINTS:
        raise RuntimeError(f"Unknown LLM provider: {provider}")
    if not cfg["llm_api_key"]:
        raise RuntimeError("Add an LLM API key in Settings.")
    messages = [
        {"role": "system", "content": "You are a video scriptwriter. Reply with strict JSON only."},
        {"role": "user", "content": build_prompt(req)},
    ]
    headers = {"Authorization": f"Bearer {cfg['llm_api_key']}"}
    body = {"model": settings_store.model_for(cfg), "messages": messages, "temperature": 0.8,
            "response_format": {"type": "json_object"}}
    last_error = None
    with net.client(240) as c:
        for _ in range(3):
            r = c.post(ENDPOINTS[provider], headers=headers, json=body)
            if r.status_code == 400 and "response_format" in body:
                del body["response_format"]  # some free models reject JSON mode
                continue
            data = net.check(r, "LLM request")
            try:
                text = data["choices"][0]["message"]["content"] or ""
                return parse_script(text)
            except (KeyError, IndexError, ValueError, ValidationError) as exc:
                last_error = exc
                body["messages"] = messages + [
                    {"role": "user", "content": "Your last reply was not valid. Return only the JSON object in the exact shape requested."}
                ]
    raise RuntimeError(f"The model did not return a valid script: {str(last_error)[:300]}")
