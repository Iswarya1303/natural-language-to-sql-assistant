
"""Local Ollama and Groq Cloud LLM client."""

import os
import json
import urllib.request
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BASE_URL = "http://127.0.0.1:11434"
CLOUD_MODEL = "qwen/qwen3.8-27b"


def config():
    settings = json.loads(
        (ROOT / "config.json").read_text(encoding="utf-8")
    )
    if os.getenv("GROQ_API_KEY"):
        settings["model"] = CLOUD_MODEL
    return settings


class Ollama:
    def __init__(self, model=None):
        self.settings = config()
        self.api_key = os.getenv("GROQ_API_KEY")
        self.cloud = bool(self.api_key)
        self.model = model or self.settings["model"]

        if self.cloud:
            from groq import Groq

            self.model = CLOUD_MODEL
            self.client = Groq(
                api_key=self.api_key,
                timeout=60.0
            )
        else:
            self.opener = urllib.request.build_opener(
                urllib.request.ProxyHandler({})
            )

    def _request(self, path, payload=None):
        req = urllib.request.Request(
            BASE_URL + path,
            data=None if payload is None else
            json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"}
        )

        try:
            with self.opener.open(
                req,
                timeout=self.settings["request_timeout_seconds"]
            ) as response:
                return json.load(response)

        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise RuntimeError(
                f"Ollama request failed ({exc}). Check Ollama."
            ) from exc

    def check(self):
        if self.cloud:
            models = self.client.models.list().data

            if not any(m.id == self.model for m in models):
                raise RuntimeError("Cloud model unavailable.")

            return {
                "name": self.model,
                "model": self.model,
                "provider": "Groq Cloud"
            }

        models = self._request("/api/tags").get("models", [])

        match = next(
            (m for m in models
             if m.get("name") == self.model
             or m.get("model") == self.model),
            None
        )

        if match is None:
            raise RuntimeError(
                f"Model missing. Run: ollama pull {self.model}"
            )

        return match

    def generate(self, system, user, tokens=256):
        if self.cloud:
            try:
                response = self.client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": system},
                        {"role": "user", "content": user}
                    ],
                    temperature=0,
                    reasoning_effort="none",
                    max_completion_tokens=tokens
                )

                choice = response.choices[0]

                if choice.finish_reason == "length":
                    raise RuntimeError(
                        "Model response exceeded its generation limit."
                    )

                return (choice.message.content or "").strip()

            except Exception as exc:
                raise RuntimeError(
                    "Cloud model request failed. "
                    "Check service availability and API limits."
                ) from exc

        data = self._request(
            "/api/chat",
            {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user}
                ],
                "stream": False,
                "keep_alive": "10m",
                "options": {
                    "temperature": 0,
                    "seed": 42,
                    "num_ctx": self.settings["context_tokens"],
                    "num_predict": tokens
                }
            }
        )

        if data.get("done_reason") == "length":
            raise RuntimeError(
                "Model response exceeded its generation limit."
            )

        return data["message"]["content"].strip()
