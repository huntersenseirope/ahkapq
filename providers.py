"""User-configured model adapters. Credentials never enter persisted app state."""
import copy
import json
import os
from pathlib import Path
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request

ROLES = ('codex', 'claude')  # Stable ledger IDs from v0.5; UI calls them A and B.
CATALOG = {
    'codex_cli': {'label': 'ChatGPT / Codex · local login', 'kind': 'cli'},
    'claude_cli': {'label': 'Claude Code · local login', 'kind': 'cli'},
    'openai': {'label': 'OpenAI API', 'kind': 'api', 'base_url': 'https://api.openai.com/v1'},
    'anthropic': {'label': 'Claude API', 'kind': 'api', 'base_url': 'https://api.anthropic.com/v1'},
    'compatible': {'label': 'Other AI · OpenAI-compatible API', 'kind': 'api', 'base_url': ''},
}
DEFAULTS = {
    'codex': {'provider': 'codex_cli', 'model': 'gpt-6-astra', 'base_url': '', 'json_mode': 'schema'},
    'claude': {'provider': 'claude_cli', 'model': 'claude-fable-5-1', 'base_url': '', 'json_mode': 'schema'},
}


def normalize(raw):
    if not isinstance(raw, dict):
        raise ValueError('Invalid model settings')
    provider = raw.get('provider')
    if provider not in CATALOG:
        raise ValueError('Choose a supported provider')
    model = raw.get('model', '')
    if not isinstance(model, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,199}', model.strip()):
        raise ValueError('Enter a valid model ID without spaces')
    base = CATALOG[provider].get('base_url', '')
    if provider == 'compatible':
        base = raw.get('base_url', '')
        if not isinstance(base, str):
            raise ValueError('Invalid API URL')
        base = base.strip().rstrip('/')
        url = urllib.parse.urlsplit(base)
        try:
            port = url.port
        except ValueError:
            raise ValueError('Invalid API port') from None
        if (not url.hostname or url.username or url.password or url.query or url.fragment
                or any(c.isspace() or ord(c) < 32 for c in base)
                or len(base) > 1000 or '%' in url.netloc or port == 0):
            raise ValueError('Enter an API base URL without credentials or query parameters, e.g. https://example.com/v1')
        if url.scheme != 'https' and not (url.scheme == 'http' and url.hostname in ('localhost', '127.0.0.1', '::1')):
            raise ValueError('Remote APIs require HTTPS; only loopback addresses may use HTTP')
    mode = raw.get('json_mode', 'schema')
    if mode not in ('schema', 'json', 'prompt'):
        raise ValueError('Choose a valid structured output mode')
    return {'provider': provider, 'model': model.strip(), 'base_url': base,
            'json_mode': mode if provider == 'compatible' else 'schema'}


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.config = copy.deepcopy(DEFAULTS)
        self.keys = {}
        if self.path.exists():
            saved = json.loads(self.path.read_text())
            self.config = {role: normalize(saved[role]) for role in ROLES}

    def public(self):
        return {role: {**config, 'has_key': bool(self.keys.get(role))}
                for role, config in self.config.items()}

    def update(self, raw):
        if not isinstance(raw, dict) or not raw or not set(raw).issubset(ROLES):
            raise ValueError('Submit settings for at least one known analyst')
        # Normalize every supplied role before changing either configs or keys.
        # Omitted analysts retain their configuration and in-memory credentials.
        configs = copy.deepcopy(self.config)
        configs.update({role: normalize(value) for role, value in raw.items()})
        keys = dict(self.keys)
        for role in raw:
            key = raw[role].get('api_key', '')
            if not isinstance(key, str) or len(key) > 4096 or any(ord(c) < 32 or ord(c) > 126 for c in key):
                raise ValueError('Invalid API key format')
            previous = self.config[role]
            current = configs[role]
            if (current['provider'], current['base_url']) != (previous['provider'], previous['base_url']):
                keys.pop(role, None)  # Never carry credentials to another destination.
            if raw[role].get('clear_key') or CATALOG[current['provider']]['kind'] == 'cli':
                keys.pop(role, None)
            elif key.strip():
                keys[role] = key.strip()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix('.tmp')
        # Only allowlisted configuration fields are persisted, never request bodies.
        with open(tmp, 'w', encoding='utf-8') as output:
            os.chmod(tmp, 0o600)
            json.dump(configs, output, ensure_ascii=False, indent=2)
        tmp.replace(self.path)
        changed = [role for role in ROLES if configs[role] != self.config[role] or keys.get(role) != self.keys.get(role)]
        self.config, self.keys = configs, keys
        return changed

    def resolve(self, role):
        config = copy.deepcopy(self.config[role])
        key = self.keys.get(role, '')
        if CATALOG[config['provider']]['kind'] == 'api' and not key:
            url = urllib.parse.urlsplit(config['base_url'])
            if not (config['provider'] == 'compatible' and url.hostname in ('localhost', '127.0.0.1', '::1')):
                raise ValueError('Enter your API key in AI connections; re-enter it after restarting the app')
        return config, key


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError('API redirected; request stopped. Enter the final provider URL')


def request_json(url, headers, body, timeout=60):
    request = urllib.request.Request(url, data=json.dumps(body, allow_nan=False).encode(),
                                     headers={'Content-Type': 'application/json', **headers}, method='POST')
    context = ssl.create_default_context()
    opener = urllib.request.build_opener(NoRedirect(), urllib.request.HTTPSHandler(context=context))
    try:
        with opener.open(request, timeout=timeout) as response:
            raw = response.read(2_000_001)
            if len(raw) > 2_000_000:
                raise ValueError('Model response too large; processing stopped')
        return json.loads(raw)
    except urllib.error.HTTPError as exc:
        # Provider error bodies can echo request headers. Do not persist them.
        exc.close()
        messages = {401: 'Key invalid or expired', 403: 'Account cannot access this service or model',
                    404: 'API endpoint or model not found', 429: 'Quota exhausted or rate limit reached',
                    400: 'Model or structured output options unsupported; check settings'}
        raise ValueError(f'API HTTP {exc.code}: '+messages.get(exc.code, 'Service temporarily unavailable')) from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise ValueError('API connection failed or timed out; check URL, network and provider status') from None
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise ValueError('API did not return valid JSON; check the endpoint') from None


def parse_object(text):
    if not isinstance(text, str):
        raise ValueError('Model returned no text')
    text = re.sub(r'^```(?:json)?\s*|\s*```$', '', text.strip())
    try:
        value = json.loads(text)
    except ValueError:
        raise ValueError('Model returned invalid JSON; no plan can be created') from None
    if not isinstance(value, dict):
        raise ValueError('Model output must be a JSON object')
    return value


def call_api(config, key, prompt, schema, cancel):
    if cancel.is_set():
        raise RuntimeError('Run cancelled')
    provider = config['provider']
    body = {'model': config['model']}
    headers = {'Authorization': 'Bearer '+key} if key else {}
    schema_prompt = prompt + '\nReturn only a JSON object matching this schema:\n' + json.dumps(schema)
    if provider == 'openai':
        suffix = '/responses'
        body.update(input=prompt, store=False, text={'format': {
            'type': 'json_schema', 'name': 'research_result', 'schema': schema, 'strict': True}})
    elif provider == 'anthropic':
        suffix = '/messages'
        headers = {'x-api-key': key, 'anthropic-version': '2023-06-01'}
        body.update(max_tokens=8192, messages=[{'role': 'user', 'content': schema_prompt}])
    else:
        suffix = '/chat/completions'
        body.update(messages=[{'role': 'user', 'content': schema_prompt}])
        if config['json_mode'] == 'schema':
            body['response_format'] = {'type': 'json_schema', 'json_schema': {
                'name': 'research_result', 'schema': schema, 'strict': True}}
        elif config['json_mode'] == 'json':
            body['response_format'] = {'type': 'json_object'}
    response = request_json(config['base_url']+suffix, headers, body)
    if cancel.is_set():
        raise RuntimeError('Run cancelled')
    try:
        if provider == 'openai':
            if response.get('status') != 'completed':
                raise ValueError('Model response incomplete or refused')
            content = [part for item in response.get('output', []) if item.get('type') == 'message'
                       for part in item.get('content', [])]
            if any(p.get('type') == 'refusal' for p in content):
                raise ValueError('Model refused this request')
            text = ''.join(p['text'] for p in content if p.get('type') == 'output_text')
        elif provider == 'anthropic':
            if response.get('stop_reason') != 'end_turn':
                raise ValueError('Claude response incomplete; cannot create a plan')
            text = ''.join(p['text'] for p in response['content'] if p.get('type') == 'text')
        else:
            choice = response['choices'][0]
            if choice.get('finish_reason') != 'stop' or choice['message'].get('refusal'):
                raise ValueError('Model response truncated or refused; cannot create a plan')
            text = choice['message']['content']
        answer = parse_object(text)
    except (KeyError, TypeError, IndexError, AttributeError):
        raise ValueError('API response incompatible with the selected provider') from None
    return {'answer': answer, 'usage': response.get('usage', {}),
            'reported_models': [response['model']] if isinstance(response.get('model'), str) else []}
