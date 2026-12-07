"""OpenAI HTTPS boundary. Tests inject opener/key_reader; construction reads no key."""
import hashlib
import hmac
import json
import re
import ssl
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

from .improve import BudgetError, ProviderError, ResponseError, encoded, read

ENDPOINT = 'https://api.openai.com/v1/chat/completions'
MODEL = 'gpt-4.1-mini-2025-04-14'
PRICE_DATE = '2026-11-20'
REGISTRY = Path(__file__).resolve().parents[1] / 'config/openai-live-prices.json'
SCOPE = 'synthetic-development-only'
MAX_RESPONSE_BYTES = 1024 * 1024

class RetryableProviderError(ProviderError):
    """Only timeout, 429 and transient server errors may consume one retry."""

class PreflightRejected(BudgetError):
    """No opener call occurred; a tentative reservation may be removed."""

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if fp is not None:
            fp.close()
        raise ProviderError('redirect forbidden')

def strict_json(data):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ResponseError('duplicate response field')
            result[key] = value
        return result
    try:
        return json.loads(data, object_pairs_hook=pairs,
                          parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
    except (ValueError, UnicodeError, TypeError):
        raise ResponseError('invalid response JSON') from None

def validate_config(c):
    registry = read(REGISTRY)
    if set(c) != {'provider','model','price_date','input_per_million','output_per_million','budget_usd','limits','credential_sha256','input_scope','repository'}:
        raise ValueError('unknown live configuration field')
    if set(c['repository']) != {'root','base_sha'} or set(c['limits']) != {'select','generate'} or any(set(v) != {'input','output'} for v in c['limits'].values()):
        raise ValueError('invalid live scope/limits')
    for key in ('provider', 'model', 'price_date', 'input_per_million', 'output_per_million'):
        if c.get(key) != registry[key] or isinstance(c.get(key), bool):
            raise ValueError('unregistered live model/price')
    if c.get('input_scope') != SCOPE:
        raise ValueError('unapproved input scope')
    if not re.fullmatch(r'[0-9a-f]{64}', str(c.get('credential_sha256', ''))):
        raise ValueError('credential fingerprint required')
    if any(k in c for k in ('endpoint', 'base_url', 'api_key', 'key', 'fixture', 'test_only')):
        raise ValueError('unsupported live configuration')
    for maximum in c['limits'].values():
        if maximum['input'] + maximum['output'] > 1047576 or maximum['output'] > 32768:
            raise ValueError('model token maximum exceeded')
    return registry

def git(repo, *args):
    # Read-only Git plumbing: no shell, remote operations, hooks or checkout.
    try:
        return subprocess.check_output(
            ['git', '--no-optional-locks', '-c', 'core.fsmonitor=false',
             '-C', str(repo), *args], stderr=subprocess.DEVNULL, timeout=10)
    except (OSError, subprocess.SubprocessError):
        raise ValueError('repository validation failed') from None

def repository_identity(c, skills):
    spec = c.get('repository', {})
    repo = Path(spec.get('root', ''))
    sha = spec.get('base_sha', '')
    if not repo.is_absolute() or not re.fullmatch(r'[0-9a-f]{40}', sha):
        raise ValueError('absolute repository and full base SHA required')
    repo = repo.resolve()
    if Path(git(repo, 'rev-parse', '--show-toplevel').decode().strip()).resolve() != repo:
        raise ValueError('repository root mismatch')
    if git(repo, 'rev-parse', 'HEAD').decode().strip() != sha:
        raise ValueError('base SHA changed')
    skills = Path(skills)
    if skills.is_symlink():
        raise ValueError('symlink catalog forbidden')
    skills = skills.resolve()
    relative = skills.relative_to(repo)
    if skills.is_symlink():
        raise ValueError('symlink catalog forbidden')
    for path in skills.rglob('SKILL.md'):
        rel = path.absolute().relative_to(repo)
        if any(p.is_symlink() for p in [path, *path.parents] if p == repo or repo in p.parents):
            raise ValueError('symlink skill forbidden')
        entry = git(repo, 'ls-tree', sha, '--', rel.as_posix()).decode().strip()
        if not entry or entry.split()[0] not in ('100644', '100755'):
            raise ValueError('skill must be tracked regular file')
        if git(repo, 'show', sha + ':' + rel.as_posix()) != path.read_bytes():
            raise ValueError('skill differs from approved base')
        if (path.stat().st_mode & 0o7777) != (0o755 if entry.startswith('100755') else 0o644):
            raise ValueError('skill mode differs from approved base')
    return dict(root=str(repo), base_sha=sha, skills=relative.as_posix())

def validate_grant(grant, fingerprint, c):
    required = dict(kind='LIVE', fingerprint=fingerprint,
                    credential_sha256=c['credential_sha256'], provider='openai',
                    model=c['model'], repo_sha=c['repository']['base_sha'], input_scope=SCOPE)
    if not isinstance(grant, dict) or any(grant.get(k) != v for k, v in required.items()):
        raise BudgetError('separate key/plan LIVE grant required')
    approver = grant.get('approver')
    if not isinstance(approver, str) or not approver.strip() or re.search(r'test|mock|fixture|example|demo', approver, re.I):
        raise BudgetError('fixture approval cannot authorize live')
    if any(k in grant for k in ('test_only', 'fixture', 'api_key', 'key')):
        raise BudgetError('fixture approval cannot authorize live')

from .live_consent import confirmation_nonce


def confirm_live(plan, *, tty_factory=None):
    from .live_consent import confirm_live as local_confirm
    return local_confirm(plan, tty_factory=tty_factory, nonce=confirmation_nonce())


def default_key_reader():
    # This is the sole credential access and runs only after all preflight gates.
    import os
    return os.environ.get('WHET_OPENAI_API_KEY', '')

class OpenAIProvider:
    provider = 'openai'

    def __init__(self, model, credential_sha256, *, opener=None, key_reader=None):
        self.model = model
        self.credential_sha256 = credential_sha256
        self.opener = opener
        self.key_reader = key_reader or default_key_reader
        self.execution_source = 'simulated-http' if opener is not None else 'live'
        self.authorize = None
        self.user_confirm = None  # Explicit test seam, forbidden for the real opener.
        self._key = None
        self._session_fingerprint = None

    def body(self, role, payload, limit):
        if role not in ('select', 'generate') or self.model != MODEL:
            raise BudgetError('unsupported live role/model')
        from .improve_payload import provider_payload
        payload = provider_payload(role, payload)
        body = dict(model=self.model, messages=[dict(role='user', content=encoded(payload))],
                    max_completion_tokens=limit, temperature=0, n=1,
                    store=False, stream=False, service_tier='default')
        if role == 'generate':
            body['response_format'] = dict(type='json_schema', json_schema=dict(name='skill_description_proposal', strict=True, schema=payload['contract']))
        return body

    def input_bound(self, role, payload, limit):
        # Byte count bounds BPE text tokens; include wire/schema and protocol overhead.
        return len(encoded(self.body(role, payload, limit)).encode()) + 256

    def prepare(self, plan):
        if self.opener is None and self.user_confirm is not None:
            raise BudgetError('test confirmation cannot authorize real HTTP')
        if self.authorize is None:
            raise BudgetError('live authorization callback required')
        self.authorize()
        if self.execution_source == 'live' and self.credential_sha256 == hashlib.sha256(('sk-proj-' + 'A'*64).encode()).hexdigest():
            raise BudgetError('reserved fixture credential cannot authorize live')
        if self.user_confirm is not None:
            confirmed = self.user_confirm(plan)
        else:
            confirmed = confirm_live(plan)
        if confirmed is not True:
            raise BudgetError('independent local confirmation declined')
        self.authorize()
        key = self.key_reader()
        if (not isinstance(key, str) or not re.fullmatch(r'sk-[A-Za-z0-9_-]{32,}', key)
                or re.search(r'test|fixture|mock|dummy|example', key, re.I)
                or not hmac.compare_digest(hashlib.sha256(key.encode()).hexdigest(), self.credential_sha256)):
            raise BudgetError('credential fingerprint mismatch or fixture credential')
        self._key = key
        self._session_fingerprint = plan['fingerprint']

    def close_session(self):
        self._key = None
        self._session_fingerprint = None

    def send(self, role, payload, limit, call_id):
        try:
            data = encoded(self.body(role, payload, limit)).encode()
            if self.authorize is None or self._key is None or self._session_fingerprint is None:
                raise BudgetError('independently confirmed session required')
            self.authorize()
            key = self._key
            request = urllib.request.Request(
                ENDPOINT, data=data, method='POST', headers={
                    'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json',
                    'Accept': 'application/json', 'X-Client-Request-Id': call_id})
            # No environment proxy, redirect or alternate host. Default TLS verifies certificates.
            opener = self.opener
            if opener is None:
                opener = urllib.request.build_opener(
                    urllib.request.ProxyHandler({}), NoRedirect(),
                    urllib.request.HTTPSHandler(context=ssl.create_default_context()))
            self.authorize()  # Revalidate repository, scope and grant at the final boundary.
        except (BudgetError, ValueError, TypeError, KeyError, OSError, AttributeError):
            raise PreflightRejected('live preflight rejected before transmission') from None
        try:
            with opener.open(request, timeout=30) as response:
                if response.geturl() != ENDPOINT or response.status != 200:
                    raise ProviderError('unexpected HTTP destination/status')
                http_request_id = getattr(response, 'headers', {}).get('x-request-id')
                if http_request_id is not None and (not isinstance(http_request_id,str) or not re.fullmatch(r'req_[A-Za-z0-9_-]{1,120}',http_request_id)):
                    raise ResponseError('invalid HTTP request identifier')
                raw = response.read(MAX_RESPONSE_BYTES + 1)
        except urllib.error.HTTPError as exc:
            exc.close()
            if exc.code == 429 or exc.code in (500, 502, 503, 504):
                raise RetryableProviderError('transient HTTP failure') from None
            raise ProviderError('HTTP request rejected') from None
        except (TimeoutError, ConnectionError):
            raise RetryableProviderError('HTTP timeout/connection failure') from None
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise RetryableProviderError('HTTP timeout') from None
            raise ProviderError('HTTPS connection failed') from None
        except OSError:
            raise ProviderError('HTTPS failure') from None
        if key.encode() in raw or (http_request_id is not None and key in http_request_id):
            raise ResponseError('sensitive response rejected')
        if len(raw) > MAX_RESPONSE_BYTES:
            raise ResponseError('response too large')
        obj = strict_json(raw)
        if not isinstance(obj, dict):
            raise ResponseError('invalid response object')
        if obj.get('model') != self.model:
            raise ResponseError('response model differs from approved snapshot after transmission; reservation retained')
        try:
            choices = obj['choices']
            if len(choices) != 1 or choices[0]['finish_reason'] != 'stop' or choices[0]['index'] != 0:
                raise ValueError()
            msg = choices[0]['message']
            content = msg['content']
            if msg['role'] != 'assistant' or msg.get('refusal') or msg.get('tool_calls') or not isinstance(content, str):
                raise ValueError()
            usage = obj['usage']
            values = [usage[k] for k in ('prompt_tokens', 'completion_tokens', 'total_tokens')]
            if any(type(v) is not int or v < 0 for v in values) or values[0]+values[1] != values[2] or values[1] > limit:
                raise ValueError()
            response_id = obj['id']
            if not isinstance(response_id, str) or not re.fullmatch(r'chatcmpl-[A-Za-z0-9_-]{1,100}', response_id):
                raise ValueError()
            if key in content:
                raise ValueError()
            answer = strict_json(content) if role == 'generate' else content
        except (ValueError, TypeError, KeyError, IndexError):
            raise ResponseError('invalid completion/usage') from None
        return dict(answer=answer, input_tokens=values[0], output_tokens=values[1],
                    request_id=http_request_id, response_id=response_id, response_model=obj['model'])

def make_provider(c):
    return OpenAIProvider(c['model'], c['credential_sha256'])
