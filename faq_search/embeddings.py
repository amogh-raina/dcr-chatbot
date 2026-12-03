"""Pinned hosted embedding configuration shared by indexing and querying."""
import hashlib
import json
import os

import numpy as np
import httpx

from dcrai import reliability

CONFIG = {
    'model': 'qwen/qwen3-embedding-8b',
    'response_model': 'Qwen/Qwen3-Embedding-8B',
    'provider': 'deepinfra/us',
    'dimensions': 4096,
    'preprocessing': 'strip-v1',
    'normalization': 'l2-float32-v1',
}


def fingerprint(config=CONFIG):
    return hashlib.sha256(json.dumps(config, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def normalize(vectors, count, dimensions):
    try:
        array = np.asarray(vectors, dtype=np.float32)
        if array.shape != (count, dimensions) or not np.isfinite(array).all():
            raise ValueError('Invalid embedding shape or values')
        norms = np.linalg.norm(array, axis=1, keepdims=True)
        if not np.isfinite(norms).all() or np.any(norms == 0):
            raise ValueError('Invalid embedding norm')
        return array / norms
    except (TypeError, OverflowError) as exc:
        raise ValueError('Invalid embedding values') from exc


class HostedEncoder:
    def __init__(self, api_key=None, config=None):
        self.config = dict(CONFIG if config is None else config)
        self.api_key = api_key or os.getenv('OPENROUTER_API_KEY', '')
        if not self.api_key:
            raise ValueError('OPENROUTER_API_KEY is required')
        if self.config != CONFIG:
            raise ValueError('Unsupported hosted embedding configuration')

    def encode(self, texts):
        texts = [text.strip() for text in texts]
        if not texts or any(not text for text in texts):
            raise ValueError('Embedding text must be nonempty')
        try:
            with reliability.operation(8, 'embedding'):
                response = reliability.request(
                    'POST', 'https://openrouter.ai/api/v1/embeddings',
                    headers={'Authorization': f'Bearer {self.api_key}'},
                    json={'model': self.config['model'], 'input': texts,
                          'provider': {'only': [self.config['provider']], 'allow_fallbacks': False}},
                    timeout=8, body_limit=8 * 1024 * 1024, stage='embedding',
                )
                response.raise_for_status()
                payload = response.json()
                if payload.get('model') not in (self.config['model'], self.config['response_model']):
                    raise ValueError('Embedding model mismatch')
                data = payload['data']
                if (len(data) != len(texts) or any(type(item.get('index')) is not int for item in data)
                        or sorted(item['index'] for item in data) != list(range(len(texts)))):
                    raise ValueError('Invalid embedding response')
                data = sorted(data, key=lambda item: item['index'])
                return normalize([item['embedding'] for item in data], len(texts), self.config['dimensions'])
        except (httpx.HTTPError, reliability.TransportError, reliability.DeadlineExceeded,
                KeyError, TypeError, ValueError, AttributeError):
            # Do not propagate provider response bodies, request headers, or credentials.
            raise RuntimeError('Embedding provider unavailable or returned invalid data') from None
