"""Editable desktop service profiles, separate from speaker synthesis settings."""
from dataclasses import asdict, dataclass, field, replace
import json
from pathlib import Path
import threading
from urllib.parse import parse_qsl, urlsplit, urlunsplit

from chat_client import ChatConfig, CHAT_COMPLETION_URL, MAX_MODEL, MODEL as CHAT_MODEL, QWEN4_MAX
from client_credentials import crypt, user_credentials_path, write_encrypted
from qwen_realtime import FLASH_MODEL, FLASH_URL, REALTIME_URL, RealtimeConfig, MODEL as QWEN_MODEL, environment
from qwen_tts_next import RONOVA_REFERENCE, TTS_NEXT, TTS_NEXT_URL, TTSNextConfig
from qwen_voice_clone import valid_voice_id

ROOT = Path(__file__).resolve().parent
LEGACY_ENGINES = ('qwen', 'openai', 'deepseek', 'gpt')
ENGINES = (*LEGACY_ENGINES, 'qwen_flash', 'qwen_max', 'qwen4_max')
VOICE_SETTINGS_ENGINES = ('deepseek', 'gpt', 'qwen_max', 'qwen4_max')
ENGINE_LABELS = {'qwen':'千问 3.1', 'openai':'ChatGPT', 'deepseek':'DeepSeek', 'gpt':'自定义模型'}
QWEN_ENDPOINTS = {
    'qwen': (QWEN_MODEL, REALTIME_URL),
    'qwen_flash': (FLASH_MODEL, FLASH_URL),
    'qwen_max': (MAX_MODEL, CHAT_COMPLETION_URL),
    'qwen4_max': (QWEN4_MAX, CHAT_COMPLETION_URL),
    'gpt': (CHAT_MODEL, CHAT_COMPLETION_URL),
    TTS_NEXT: (TTS_NEXT, TTS_NEXT_URL),
}


def uses_shared_qwen_key(engine, profile):
    return QWEN_ENDPOINTS.get(engine) == (profile.model, profile.url)


@dataclass(frozen=True)
class ModelProfile:
    model: str
    url: str
    api_key: str = field(default='', repr=False)
    voice: str = ''

    def validate(self):
        if not isinstance(self.model, str) or not self.model.strip() or len(self.model)>200 or any(c.isspace() for c in self.model):
            raise ValueError('请填写有效的模型名字')
        if not isinstance(self.url, str) or not self.url.strip() or len(self.url)>2048 or any(c.isspace() for c in self.url):
            raise ValueError('请填写有效的 URL 地址')
        if not isinstance(self.api_key, str) or len(self.api_key)>4096 or any(c.isspace() for c in self.api_key):
            raise ValueError('API Key 格式无效，请检查空格或换行')
        if not isinstance(self.voice, str):
            raise ValueError('音色 ID 格式无效')
        return self


class ClientModels:
    def __init__(self, root=ROOT, credentials_path=None):
        root = Path(root)
        self.reference = root/RONOVA_REFERENCE
        # Tests and isolated previews use their own temporary credentials file.
        self.path = Path(credentials_path) if credentials_path else (
            user_credentials_path() if root.resolve()==ROOT.resolve() else root/'config/client-models.bin')
        self.lock = threading.RLock()
        self.warning = ''
        self.qwen_key = ''
        self.realtime = RealtimeConfig.load()
        parsed = urlsplit(self.realtime.url)
        url = urlunsplit((parsed.scheme, parsed.netloc, parsed.path, '', ''))
        self.profiles = {
            'qwen': ModelProfile(QWEN_MODEL, url, environment('DASHSCOPE_API_KEY')),
            'qwen_flash': ModelProfile(FLASH_MODEL, FLASH_URL, environment('DASHSCOPE_API_KEY')),
            TTS_NEXT: ModelProfile(TTS_NEXT, TTS_NEXT_URL, environment('DASHSCOPE_API_KEY')),
            'gpt': ModelProfile(CHAT_MODEL, CHAT_COMPLETION_URL, environment('ALI_API_Key')),
            'qwen_max': ModelProfile(MAX_MODEL, CHAT_COMPLETION_URL, environment('ALI_API_Key')),
            'qwen4_max': ModelProfile(QWEN4_MAX, CHAT_COMPLETION_URL, environment('ALI_API_Key')),
            'openai': ModelProfile('gpt-6-sol', 'https://api.openai.com/v1/chat/completions', environment('OPENAI_API_KEY')),
            'deepseek': ModelProfile('deepseek-flash', 'https://api.deepseek.com/chat/completions', environment('DEEPSEEK_API_KEY'))}
        defaults = root/'config/client-models.json'
        if defaults.exists():
            saved = json.loads(defaults.read_text(encoding='utf-8-sig'))
            for name in ('qwen', 'gpt'):
                value = saved.get(name, {})
                self.profiles[name] = replace(self.profiles[name],model=value.get('model',self.profiles[name].model),
                                               url=value.get('url',self.profiles[name].url)).validate()
        self.presets = {name:replace(profile,api_key='') for name,profile in self.profiles.items() if name!='gpt'}
        if self.path.exists():
            # An unreadable local vault must never silently reuse an owner's env key.
            self.profiles = {name:replace(profile,api_key='') for name,profile in self.profiles.items()}
            try:
                value = json.loads(crypt(self.path.read_bytes(), decrypt=True).decode('utf-8'))
                if not isinstance(value,dict) or value.get('version') not in (1,2,3): raise ValueError()
                saved_profiles = value['profiles']
                if not isinstance(saved_profiles,dict) or not {'qwen','gpt'} <= saved_profiles.keys(): raise ValueError()
                if value['version']>=2 and not set(LEGACY_ENGINES) <= saved_profiles.keys(): raise ValueError()
                # Missing providers start with their presets and an empty key.
                loaded = {name:(ModelProfile(**saved_profiles[name]) if name in saved_profiles else profile)
                          for name,profile in self.profiles.items()}
                qwen_key = value['qwen_api_key'] if value['version']==3 else ''
                ModelProfile(QWEN_MODEL, REALTIME_URL, qwen_key).validate()
                for name, profile in loaded.items():
                    config = self.config(name, profile)
                    if name != TTS_NEXT: config.endpoint()
                self.profiles = loaded
                self.qwen_key = qwen_key
            except (OSError,ValueError,RuntimeError,TypeError,KeyError):
                self.warning = '本机模型配置无法读取，请在设置中重新填写 API Key。'

    def snapshot(self):
        with self.lock:
            key, _ = self.qwen_credentials()
            return {name:replace(profile,api_key=key) if key and uses_shared_qwen_key(name, profile) else profile
                    for name,profile in self.profiles.items()}

    def qwen_credentials(self):
        """Return a common key, or the profile names holding distinct legacy keys."""
        with self.lock:
            if self.qwen_key:
                return self.qwen_key, ()
            legacy = {}
            for name,profile in self.profiles.items():
                if profile.api_key and uses_shared_qwen_key(name,profile):
                    legacy.setdefault(profile.api_key,name)
            if len(legacy)>1:
                return '', tuple(legacy.values())
            return next(iter(legacy), ''), ()

    def config(self, engine, profile=None):
        if engine not in (*ENGINES, TTS_NEXT): raise ValueError('大模型选项无效')
        profile = profile or self.snapshot()[engine]
        profile.validate()
        if engine==TTS_NEXT:
            if (profile.model,profile.url)!=(TTS_NEXT,TTS_NEXT_URL):
                raise ValueError('TTS Next 使用内置接口，请重新保存 API Key')
            return TTSNextConfig(profile.api_key, self.reference)
        if engine=='qwen_flash':
            if (profile.model,profile.url)!=(FLASH_MODEL,FLASH_URL):
                raise ValueError('实时 Flash 使用内置接口，请重新保存 API Key')
            if profile.voice: valid_voice_id(profile.voice, FLASH_MODEL)
            return replace(self.realtime, url=FLASH_URL, model=FLASH_MODEL, api_key=profile.api_key,
                           voice=profile.voice, voice_target_model=FLASH_MODEL)
        if engine=='gpt': return ChatConfig(profile.model,profile.url,profile.api_key)
        if engine in ('openai','deepseek','qwen_max','qwen4_max'):
            preset = self.presets[engine]
            if (profile.model,profile.url)!=(preset.model,preset.url):
                raise ValueError('此模型使用内置接口，请重新保存 API Key')
            return ChatConfig(profile.model,profile.url,profile.api_key,provider=engine if engine in ('openai','deepseek') else 'custom')
        parsed = urlsplit(profile.url.strip())
        query = parse_qsl(parsed.query,keep_blank_values=True)
        if parsed.fragment or any(name!='model' for name,_ in query) or len(query)>1:
            raise ValueError('千问 URL 仅允许 model 查询参数，API Key 请填写在密钥栏')
        # The dedicated model field takes precedence over an existing URL model.
        url = urlunsplit((parsed.scheme,parsed.netloc,parsed.path,'',''))
        config = replace(self.realtime,url=url,model=profile.model,api_key=profile.api_key)
        if profile.voice:
            config = replace(config,voice=valid_voice_id(profile.voice,profile.model),voice_target_model=profile.model)
        return config

    def prepare(self, engine, profile):
        with self.lock:
            if self.qwen_key and uses_shared_qwen_key(engine, profile) and profile.api_key != self.qwen_key:
                raise ValueError('请在大模型设置的 Qwen 分组更新共用的 API Key')
            return self.prepare_profiles({engine:profile}, self.qwen_key)

    def prepare_profiles(self, changes, qwen_key):
        profiles = {**self.profiles, **changes}
        for engine, profile in changes.items():
            self.config(engine,profile).validate()
        if qwen_key:
            ModelProfile(QWEN_MODEL, REALTIME_URL, qwen_key).validate()
            profiles = {name:replace(profile,api_key='') if uses_shared_qwen_key(name,profile) else profile
                        for name,profile in profiles.items()}
        saved = {name:asdict(value) for name,value in profiles.items()}
        for value in saved.values():
            if not value['voice']: del value['voice']
        payload = {'version':3 if qwen_key else 2, 'profiles':saved}
        if qwen_key:
            payload['qwen_api_key'] = qwen_key
        return profiles, qwen_key, crypt(json.dumps(payload,ensure_ascii=False).encode('utf-8'))

    def commit(self, prepared):
        profiles, qwen_key, encrypted = prepared
        with self.lock:
            write_encrypted(self.path,encrypted)
            self.profiles = profiles
            self.qwen_key = qwen_key
            self.warning = ''
