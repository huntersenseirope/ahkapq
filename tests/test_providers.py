# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import copy
import io
import json
import pathlib
import tempfile
import threading
import unittest
import urllib.error
from unittest.mock import patch, MagicMock

import providers as p
import server as s


class ConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = p.Store(pathlib.Path(self.tmp.name) / 'providers.json')

    def config(self, provider='openai'):
        raw = copy.deepcopy(p.DEFAULTS)
        raw['codex'].update(provider=provider, model='custom-model', api_key='test-secret',
                            base_url='https://example.test/v1')
        return raw

    def test_key_is_never_saved_or_exposed(self):
        self.store.update(self.config())
        self.assertNotIn('test-secret', self.store.path.read_text())
        self.assertNotIn('test-secret', json.dumps(self.store.public()))
        self.assertTrue(self.store.public()['codex']['has_key'])
        restarted = p.Store(self.store.path)
        self.assertEqual(restarted.config, self.store.config)
        with self.assertRaisesRegex(ValueError, 'API key'):
            restarted.resolve('codex')

    def test_blank_preserves_key_and_other_role_readiness(self):
        self.store.update(self.config())
        raw = self.config(); raw['codex']['api_key'] = ''
        self.assertEqual(self.store.update(raw), [])
        self.assertEqual(self.store.resolve('codex')[1], 'test-secret')

    def test_destination_change_does_not_forward_old_key(self):
        raw = self.config('compatible'); self.store.update(raw)
        raw['codex'].update(base_url='https://other.example/v1', api_key='')
        self.store.update(raw)
        with self.assertRaisesRegex(ValueError, 'API key'):
            self.store.resolve('codex')

    def test_explicit_clear(self):
        raw = self.config(); self.store.update(raw)
        raw['codex'].update(clear_key=True, api_key='')
        self.store.update(raw)
        self.assertFalse(self.store.public()['codex']['has_key'])

    def test_invalid_second_role_makes_update_atomic(self):
        raw = self.config(); raw['claude']['model'] = 'bad model'
        with self.assertRaises(ValueError): self.store.update(raw)
        self.assertEqual(self.store.config, p.DEFAULTS)
        self.assertEqual(self.store.keys, {})
        self.assertFalse(self.store.path.exists())

    def test_remote_insecure_or_embedded_credentials_rejected(self):
        for url in ['http://example.test/v1', 'https://user:pass@example.test/v1',
                    'https://example.test/v1?api_key=x', 'file:///tmp/foo',
                    'https://example.test:bad/v1', 'https://example.test/v1#token']:
            with self.subTest(url=url), self.assertRaises(ValueError):
                p.normalize({'provider':'compatible','model':'m','base_url':url})

    def test_local_model_can_run_without_key(self):
        raw = self.config('compatible')
        raw['codex'].update(base_url='http://127.0.0.1:11434/v1', api_key='')
        self.store.update(raw)
        self.assertEqual(self.store.resolve('codex')[1], '')

    def test_fixed_providers_ignore_custom_url(self):
        raw = self.config(); self.store.update(raw)
        self.assertEqual(self.store.config['codex']['base_url'], 'https://api.openai.com/v1')

    def test_api_key_header_injection_rejected(self):
        raw = self.config(); raw['codex']['api_key'] = 'key\nInjected: yes'
        with self.assertRaises(ValueError): self.store.update(raw)


class AdapterTests(unittest.TestCase):
    schema = {'type':'object','properties':{'ok':{'type':'boolean'}},'required':['ok'],'additionalProperties':False}

    def call(self, provider, response, mode='schema', cancel=None):
        config = p.normalize({'provider':provider,'model':'user-model',
                              'base_url':'https://example.test/v1','json_mode':mode})
        with patch.object(p, 'request_json', return_value=response) as request:
            result = p.call_api(config,'test-secret','a prompt',self.schema,cancel or threading.Event())
        return result, request.call_args.args

    def test_openai_responses_request_and_result(self):
        result, args = self.call('openai', {'status':'completed','model':'resolved-model',
                    'output':[{'type':'message','content':[{'type':'output_text','text':'{"ok":true}'}]}]})
        self.assertTrue(result['answer']['ok'])
        self.assertEqual(args[0], 'https://api.openai.com/v1/responses')
        self.assertFalse(args[2]['store'])
        self.assertEqual(args[2]['text']['format']['schema'], self.schema)
        self.assertEqual(result['reported_models'], ['resolved-model'])

    def test_anthropic_messages_request_and_result(self):
        result, args = self.call('anthropic', {'stop_reason':'end_turn','content':[{'type':'text','text':'{"ok":true}'}]})
        self.assertTrue(result['answer']['ok'])
        self.assertEqual(args[0], 'https://api.anthropic.com/v1/messages')
        self.assertEqual(args[1]['x-api-key'], 'test-secret')
        self.assertEqual(args[2]['max_tokens'], 8192)

    def test_compatible_output_modes(self):
        for mode in ['schema','json','prompt']:
            result,args = self.call('compatible', {'choices':[{'finish_reason':'stop','message':{'content':'{"ok":true}'}}]},mode)
            self.assertTrue(result['answer']['ok'])
            self.assertEqual(args[0], 'https://example.test/v1/chat/completions')
            self.assertEqual('response_format' in args[2], mode!='prompt')

    def test_truncated_refused_and_invalid_outputs_are_rejected(self):
        for provider,response in [
            ('openai',{'status':'incomplete'}),
            ('openai',{'status':'completed','output':[{'type':'message','content':[{'type':'refusal'}]}]}),
            ('anthropic',{'stop_reason':'max_tokens'}),
            ('compatible',{'choices':[{'finish_reason':'length','message':{'content':'{}'}}]}),
            ('compatible',{'choices':[{'finish_reason':'stop','message':{'content':'not json'}}]}),
            ('compatible',{'choices':[]}), ('compatible',[]),
        ]:
            with self.subTest(provider=provider,response=response), self.assertRaises(ValueError):
                self.call(provider,response)

    def test_cancel_before_dispatch(self):
        cancel=threading.Event();cancel.set()
        with patch.object(p,'request_json') as request, self.assertRaises(RuntimeError):
            p.call_api({'provider':'openai'},'key','prompt',self.schema,cancel)
        request.assert_not_called()

    def test_cancelled_reply_is_discarded(self):
        cancel=threading.Event()
        def dispatch(*args): cancel.set(); return {}
        with patch.object(p,'request_json',side_effect=dispatch), self.assertRaises(RuntimeError):
            p.call_api({'provider':'openai','model':'m','base_url':'https://example.test'},'key','prompt',self.schema,cancel)

    def test_http_error_never_echoes_secrets(self):
        error=urllib.error.HTTPError('https://example.test',401,'bad',{},io.BytesIO(b'test-secret'))
        opener=MagicMock();opener.open.side_effect=error
        with patch.object(p.urllib.request,'build_opener',return_value=opener), self.assertRaises(ValueError) as caught:
            p.request_json('https://example.test',{'Authorization':'Bearer test-secret'},{})
        self.assertNotIn('test-secret',str(caught.exception))
        self.assertIn('401',str(caught.exception))

    def test_redirect_cannot_forward_credentials(self):
        with self.assertRaises(ValueError):
            p.NoRedirect().redirect_request(None,None,307,'redirect',{},'https://other.test')


class ServerIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.store=p.Store(pathlib.Path(self.tmp.name)/'providers.json')
        self.saved=copy.deepcopy(s.STATE)
        self.addCleanup(setattr,s,'STATE',self.saved)
        for name,value in [('PROVIDERS',self.store),('ACTIVE',None),('STATE_FILE',pathlib.Path(self.tmp.name)/'state.json')]:
            patcher=patch.object(s,name,value);patcher.start();self.addCleanup(patcher.stop)
        s.STATE['engine']['enabled']=False
        s.STATE['connections']={r:{'status':'ready','model':self.store.config[r]['model']} for r in p.ROLES}

    def test_config_change_invalidates_only_changed_role(self):
        raw=copy.deepcopy(p.DEFAULTS);raw['codex']['model']='another-model'
        s.configure_providers(raw)
        self.assertEqual(s.STATE['connections']['codex']['status'],'untested')
        self.assertEqual(s.STATE['connections']['claude']['status'],'ready')
        self.assertFalse(s.connections_ready())

    def test_running_or_checking_blocks_config_changes(self):
        s.STATE['engine']['enabled']=True
        with self.assertRaises(ValueError):s.configure_providers(p.DEFAULTS)
        s.STATE['engine']['enabled']=False;s.STATE['connections']['codex']['status']='checking'
        with self.assertRaises(ValueError):s.configure_providers(p.DEFAULTS)

    def test_either_role_can_use_either_cli(self):
        raw=copy.deepcopy(p.DEFAULTS);raw['codex'].update(provider='claude_cli',model='user-claude')
        s.configure_providers(raw)
        with patch.object(s,'cli_agent',return_value={'answer':{},'reported_models':[]}) as call:
            result=s.agent('codex','prompt',threading.Event())
        self.assertEqual(call.call_args.args[0],'claude')
        self.assertEqual(call.call_args.args[-1],'user-claude')
        self.assertEqual(result['role_label'],'Analyst A')

    def test_api_routes_through_selected_provider_and_does_not_persist_key(self):
        raw=copy.deepcopy(p.DEFAULTS);raw['claude'].update(provider='openai',model='user-gpt',api_key='test-secret')
        s.configure_providers(raw)
        with patch.object(p,'call_api',return_value={'answer':{},'reported_models':[]}) as call:
            result=s.agent('claude','prompt',threading.Event())
        self.assertEqual(call.call_args.args[0]['provider'],'openai')
        self.assertEqual(result['provider'],'openai')
        self.assertNotIn('test-secret',s.STATE_FILE.read_text())

    def test_connection_probe_validates_plan_shape(self):
        with patch.object(s,'agent',return_value={'answer':{'summary':'bad','proposals':[]}}):
            s.connection_check(['codex'])
        self.assertEqual(s.STATE['connections']['codex']['status'],'error')

    def test_missing_role_cannot_start(self):
        del s.STATE['connections']['claude']
        self.assertFalse(s.connections_ready())
        with self.assertRaises(ValueError):s.engine_action('/api/engine/start',{})


if __name__=='__main__':unittest.main()
