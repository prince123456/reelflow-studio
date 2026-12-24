from typing import Literal

from pydantic import BaseModel, Field, field_validator

Platform = Literal["instagram", "facebook", "youtube"]


class JobRequest(BaseModel):
    format: Literal["9:16", "16:9"] = "9:16"
    category: str = Field("Motivation", max_length=60)
    topic: str = Field(min_length=3, max_length=4000)
    duration: int = Field(30, ge=15, le=600, description="Target seconds")
    voice: str = Field("en-US-AriaNeural", pattern=r"^[A-Za-z]{2,3}-[A-Za-z0-9-]+Neural$")
    visual_source: Literal["auto", "comfyui", "pexels"] = "auto"
    platforms: list[Platform] = []
    instagram_16x9: Literal["crop", "skip"] = "crop"
    auto_publish: bool = False


class PublishRequest(BaseModel):
    platforms: list[Platform] = Field(min_length=1)
    instagram_16x9: Literal["crop", "skip"] = "crop"


class Scene(BaseModel):
    narration: str = Field(min_length=1)
    visual_prompt: str = Field(min_length=1)
    pexels_query: str = Field(min_length=1)


class Script(BaseModel):
    title: str = Field(min_length=1)
    description: str = ""
    caption: str = ""
    hashtags: list[str] = []
    scenes: list[Scene] = Field(min_length=1, max_length=80)

    @field_validator("hashtags", mode="before")
    @classmethod
    def normalise_hashtags(cls, value):
        if isinstance(value, str):
            value = value.split()
        tags = []
        for tag in value or []:
            clean = "".join(str(tag).lstrip("#").split())
            if clean and f"#{clean}" not in tags:
                tags.append(f"#{clean}")
        return tags[:15]
