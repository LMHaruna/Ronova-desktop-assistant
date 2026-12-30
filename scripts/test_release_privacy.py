"""Release scanning must catch credentials without emitting their values."""
import unittest
from scripts.audit_github_release import inspect,private_path


class ReleasePrivacy(unittest.TestCase):
    def test_local_extensions_and_account_state(self):
        for name in ('Extensions/Skills/sample.md','runtime/codex/auth.json','config/realtime-voice.json',
                     'config/qwen-voice-enrollment.json','local/STATE.SQLITE-wal','local/chat.db-shm'):
            self.assertTrue(private_path(name),name)
        self.assertFalse(private_path('config/realtime-voice.example.json'))

    def test_credentials_are_detected_without_including_values(self):
        token=b'sk-'+b'A'*40
        rows=[]
        inspect(b'\napi_key="'+token+b'"','config/example.json','working_tree',rows)
        self.assertTrue(rows)
        self.assertEqual(rows[0]['line'],2)
        self.assertNotIn(token.decode(),str(rows))

    def test_test_placeholders_and_environment_names_are_safe(self):
        rows=[]
        inspect(b'api_key="fixture-secret"\nkey_environment="DASHSCOPE_API_KEY"','tests.py','history',rows)
        self.assertEqual(rows,[])

    def test_private_state_is_excluded_but_examples_remain_publishable(self):
        for name in ('data/chat-history.sqlite3','auth.json','config/client-preferences.json','.env','account/state_5.sqlite','private.jsonl','Ronova.lnk'):
            self.assertTrue(private_path(name),name)
        for name in ('.env.example','config/client-models.json','scripts/test_client_models.py'):
            self.assertFalse(private_path(name),name)


if __name__=='__main__': unittest.main()
