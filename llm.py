"""Local Ollama client; no API keys, cloud calls or training required."""
import json
import urllib.request
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BASE_URL = 'http://127.0.0.1:11434'


def config():
    return json.loads((ROOT / 'config.json').read_text(encoding='utf-8'))


class Ollama:
    def __init__(self, model=None):
        self.settings = config()
        self.model = model or self.settings['model']
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def _request(self, path, payload=None):
        req = urllib.request.Request(BASE_URL + path, data=None if payload is None else json.dumps(payload).encode(), headers={'Content-Type':'application/json'})
        try:
            with self.opener.open(req, timeout=self.settings['request_timeout_seconds']) as response:
                return json.load(response)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise RuntimeError(f'Ollama request failed ({exc}). Open Ollama, check the installed model and try again.') from exc

    def check(self):
        models = self._request('/api/tags').get('models', [])
        match = next((m for m in models if m.get('name') == self.model or m.get('model') == self.model), None)
        if match is None:
            raise RuntimeError(f'Model missing. Run: ollama pull {self.model}')
        return match

    def generate(self, system, user, tokens=256):
        data = self._request('/api/chat', {'model':self.model, 'messages':[{'role':'system','content':system},{'role':'user','content':user}], 'stream':False, 'keep_alive':'10m', 'options':{'temperature':0,'seed':42,'num_ctx':self.settings['context_tokens'],'num_predict':tokens}})
        if data.get('done_reason') == 'length':
            raise RuntimeError('Model response exceeded its generation limit.')
        return data['message']['content'].strip()
