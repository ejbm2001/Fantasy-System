from pydantic import BaseModel, Field


class SourceFeedConfiguration(BaseModel):
    feed_urls: list[str] = Field(default_factory=list, max_length=10)
