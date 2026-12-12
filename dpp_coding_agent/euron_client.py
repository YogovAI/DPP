
import os

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

EURON_API_KEY = os.getenv("EURON_API_KEY")
EURON_BASE_URL = os.getenv("EURON_BASE_URL")
EURON_MODEL = os.getenv("EURON_MODEL")

if not all([EURON_API_KEY, EURON_BASE_URL, EURON_MODEL]):
    raise ValueError("Missing Euron API configuration")

client = OpenAI(
    api_key=EURON_API_KEY,
    base_url=EURON_BASE_URL
)


def ask_euron(prompt: str) -> str:

    response = client.chat.completions.create(
        model=EURON_MODEL,
        messages=[
            {
                "role": "system",
                "content": "You are an expert Python software engineer."
            },
            {
                "role": "user",
                "content": prompt
            }
        ],
        temperature=0.2
    )

    return response.choices[0].message.content


if __name__ == "__main__":

    answer = ask_euron(
        "Explain how to build a modular CSV ingestion engine in Python."
    )

    print(answer)
