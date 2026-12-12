
import os

from dotenv import load_dotenv
from openai import AsyncOpenAI

from agents import (
    OpenAIChatCompletionsModel,
    set_tracing_disabled
)

load_dotenv()

EURON_API_KEY = os.getenv("EURON_API_KEY")
EURON_BASE_URL = os.getenv("EURON_BASE_URL")
EURON_MODEL = os.getenv("EURON_MODEL")

if not all([EURON_API_KEY, EURON_BASE_URL, EURON_MODEL]):
    raise ValueError("Missing Euron configuration")

# Euron API client
euron_client = AsyncOpenAI(
    api_key=EURON_API_KEY,
    base_url=EURON_BASE_URL
)

# Euron model for Agents SDK
euron_model = OpenAIChatCompletionsModel(
    model=EURON_MODEL,
    openai_client=euron_client
)

# Euron credentials are not OpenAI tracing credentials.
set_tracing_disabled(disabled=True)
