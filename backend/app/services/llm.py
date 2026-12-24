"""Script generation: Claude through its SDK, everything else through an OpenAI-compatible chat endpoint."""
import json

from pydantic import ValidationError

from .. import settings_store
from ..schemas import JobRequest, Script
from . import net

ENDPOINTS = {
    "openrouter": "https://openrouter.ai/api/v1/chat/completions",
    "groq": "https://api.groq.com/openai/v1/chat/completions",
    "openai": "https://api.openai.com/v1/chat/completions",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
}
# Claude models that accept server-side fallbacks when a safety classifier declines a request.
CLAUDE_FALLBACK_MODELS = {"claude-opus-5-6", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-6",
                          "claude-sonnet-5-5", "claude-fable-5-2", "claude-fable-5-1"}
SYSTEM = "You are a video scriptwriter. Reply with strict JSON only."
RETRY = "Your last reply was not valid. Return only the JSON object in the exact shape requested."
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


def claude_client(api_key: str):
    import anthropic  # imported on use: it is a large module and most setups do not need it

    return anthropic.Anthropic(api_key=api_key)


def generate_claude(req: JobRequest, cfg: dict) -> Script:
    import anthropic

    model = settings_store.model_for(cfg)
    extra = {}
    if model in CLAUDE_FALLBACK_MODELS:
        extra = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
    prompt = build_prompt(req)
    last_error = None
    client = claude_client(cfg["llm_api_key"])
    for attempt in range(2):
        content = prompt if attempt == 0 else f"{prompt}\n\n{RETRY}"
        try:
            with client.beta.messages.stream(model=model, max_tokens=32000, system=SYSTEM,
                                             messages=[{"role": "user", "content": content}], **extra) as stream:
                message = stream.get_final_message()
        except anthropic.AuthenticationError:
            raise RuntimeError("Claude rejected the API key. Check it in Settings.") from None
        except anthropic.NotFoundError:
            raise RuntimeError(f"Claude has no model called {model}. Check the model name in Settings.") from None
        except anthropic.RateLimitError:
            raise RuntimeError("Claude rate limit reached. Wait a minute and try again.") from None
        except anthropic.APIStatusError as exc:
            raise RuntimeError(f"Claude request failed (HTTP {exc.status_code}): {exc.message[:400]}") from None
        except anthropic.APIConnectionError:
            raise RuntimeError("Could not reach the Claude API.") from None
        if message.stop_reason == "refusal":
            raise RuntimeError("Claude declined to write about this topic. Try rewording it.")
        try:
            return parse_script("".join(b.text for b in message.content if b.type == "text"))
        except (ValueError, ValidationError) as exc:
            last_error = exc
    raise RuntimeError(f"The model did not return a valid script: {str(last_error)[:300]}")


def generate(req: JobRequest, cfg: dict) -> Script:
    provider = cfg["llm_provider"]
    if not cfg["llm_api_key"]:
        raise RuntimeError("Add an LLM API key in Settings.")
    if provider == "anthropic":
        return generate_claude(req, cfg)
    if provider == "custom":
        if not cfg["llm_base_url"] or not cfg["llm_model"]:
            raise RuntimeError("A custom provider needs a base URL and a model name in Settings.")
        endpoint = f"{cfg['llm_base_url'].rstrip('/')}/chat/completions"
    elif provider in ENDPOINTS:
        endpoint = ENDPOINTS[provider]
    else:
        raise RuntimeError(f"Unknown LLM provider: {provider}")
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": build_prompt(req)},
    ]
    headers = {"Authorization": f"Bearer {cfg['llm_api_key']}"}
    body = {"model": settings_store.model_for(cfg), "messages": messages,
            "response_format": {"type": "json_object"}}
    if provider != "openai":  # its reasoning models only take the default
        body["temperature"] = 0.8
    last_error = None
    with net.client(240) as c:
        for _ in range(3):
            r = c.post(endpoint, headers=headers, json=body)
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
                    {"role": "user", "content": RETRY}
                ]
    raise RuntimeError(f"The model did not return a valid script: {str(last_error)[:300]}")
