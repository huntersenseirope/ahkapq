"""Exercise the real HTTP server in a disposable account, including process restart."""
import http.client
import http.server
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]


class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix='signaldesk-http-')
        self.addCleanup(self.directory.cleanup)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            self.port = sock.getsockname()[1]
        self.process = None
        self.addCleanup(self.stop)
        self.start()

    def start(self):
        self.process = subprocess.Popen(
            [sys.executable, '-B', 'server.py'], cwd=ROOT,
            env=dict(os.environ, RESEARCH_PORT=str(self.port),
                     RESEARCH_DATA_DIR=self.directory.name, PYTHONDONTWRITEBYTECODE='1'),
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                self.fail('Test server exited: ' + self.process.stderr.read())
            try:
                code, self.state = self.request('/api/state')
                if code == 200:
                    return
            except (OSError, http.client.HTTPException):
                time.sleep(.03)
        self.fail('Test server did not become ready')

    def stop(self):
        if self.process is not None:
            if self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait(timeout=5)
            self.process.stderr.close()
            self.process = None

    def request(self, path, method='GET', body=None, headers=None):
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=3)
        try:
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            raw = response.read()
            value = json.loads(raw) if 'application/json' in response.getheader('Content-Type', '') else raw.decode()
            return response.status, value
        finally:
            connection.close()

    def post(self, path, body, **headers):
        return self.request(path, 'POST', json.dumps(body),
                            {'X-Desk-Token': self.state['token'], 'Content-Type': 'application/json', **headers})

    def test_first_launch_and_demo_do_not_start_trading(self):
        before = self.state
        self.assertEqual(before['app_version'], '0.12')
        self.assertEqual(before['data_sources'], {'enabled': True, 'contact_email': '', 'configured': False})
        self.assertFalse(before['data_preview'])
        self.assertFalse(before['engine']['enabled'])
        for page in ['/', '/demo', '/app.js', '/demo.js', '/style.css', '/i18n.js', '/i18n-workspace.js', '/i18n-reports.js', '/i18n-controls.js', '/i18n-demo.js']:
            self.assertEqual(self.request(page)[0], 200)
        code, demo = self.request('/api/demo')
        self.assertEqual(code, 200)
        self.assertAlmostEqual(demo['ending_cash'], 9906.29)
        self.assertEqual(self.request('/api/state')[1], before)
        self.assertEqual(self.request('/../server.py')[0], 404)

    def test_host_origin_and_token_guards(self):
        self.assertEqual(self.request('/api/state', headers={'Host': 'untrusted.example'})[0], 403)
        self.assertEqual(self.request('/api/engine/start', 'POST', '{}')[0], 403)
        self.assertEqual(self.post('/api/engine/start', {}, Origin='https://untrusted.example')[0], 403)
        self.assertEqual(self.post('/api/engine/start', {})[0], 400)
        self.assertFalse(self.request('/api/state')[1]['engine']['enabled'])

    def test_malformed_requests_do_not_mutate_account(self):
        before = self.state['ledger']
        for value in [[], None, 'string']:
            self.assertEqual(self.post('/api/settings', value)[0], 400)
        self.assertEqual(self.request('/api/settings', 'POST', '{bad',
                         {'X-Desk-Token': self.state['token']})[0], 400)
        self.assertEqual(self.request('/api/state')[1]['ledger'], before)

    def test_provider_key_is_private_and_lost_on_restart(self):
        fake_key = 'test-only-not-a-real-credential'
        configs = {role: {'provider': 'compatible', 'model': 'test-model',
                         'base_url': 'https://example.com/v1', 'api_key': fake_key,
                         'json_mode': 'schema'} for role in ['codex', 'claude']}
        self.assertEqual(self.post('/api/providers', configs)[0], 200)
        state = self.request('/api/state')[1]
        self.assertTrue(state['providers']['codex']['has_key'])
        self.assertNotIn(fake_key, json.dumps(state))
        for path in Path(self.directory.name).glob('*.json'):
            self.assertNotIn(fake_key, path.read_text())
        self.stop()
        self.start()
        self.assertFalse(self.state['providers']['codex']['has_key'])
        self.assertEqual(self.state['providers']['codex']['model'], 'test-model')
        self.assertEqual(self.state['connections']['codex']['status'], 'untested')

    def test_single_mode_probes_only_selected_provider_and_persists(self):
        calls = []

        class LocalModel(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                calls.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
                answer = {'summary': 'Synthetic connection test', 'proposals': [{
                    'symbol': 'TEST', 'action': 'HOLD', 'target_pct': 0,
                    'entry_low': 0, 'entry_high': 0, 'stop_loss': 0,
                    'take_profit': 0, 'reason': 'Connection test', 'risks': []}]}
                result = {'model': 'local-fixture', 'choices': [{
                    'finish_reason': 'stop', 'message': {'content': json.dumps(answer)}}]}
                raw = json.dumps(result).encode()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        model = http.server.ThreadingHTTPServer(('127.0.0.1', 0), LocalModel)
        worker = threading.Thread(target=model.serve_forever, daemon=True)
        worker.start()
        try:
            selected = {'mode': 'single', 'single_role': 'claude'}
            self.assertEqual(self.post('/api/analysis', selected)[0], 200)
            self.assertEqual(self.post('/api/providers', {'claude': {
                'provider': 'compatible', 'model': 'local-fixture', 'json_mode': 'schema',
                'base_url': f'http://127.0.0.1:{model.server_port}/v1'}})[0], 200)
            self.assertEqual(self.post('/api/check', {'role': 'codex'})[0], 400)
            self.assertEqual(self.post('/api/check', {})[0], 202)
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                current = self.request('/api/state')[1]
                if current['connections']['claude']['status'] != 'checking':
                    break
                time.sleep(.02)
            self.assertEqual(current['connections']['claude']['status'], 'ready')
            self.assertEqual(current['connections']['codex']['status'], 'untested')
            self.assertEqual(current['required_roles'], ['claude'])
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0]['model'], 'local-fixture')
            self.assertFalse(current['engine']['enabled'])
            self.stop()
            self.start()
            self.assertEqual(self.state['analysis'], selected)
            self.assertEqual(self.state['required_roles'], ['claude'])
            self.assertEqual(self.state['connections']['claude']['status'], 'untested')
            self.assertEqual(len(calls), 1)
        finally:
            model.shutdown()
            model.server_close()
            worker.join(timeout=5)

    def test_settings_persist_and_restart_cancels_pending_orders(self):
        settings = dict(self.state['settings'], symbols=['DEMO'], initial_cash=12345)
        self.assertEqual(self.post('/api/settings', settings)[0], 200)
        self.stop()
        path = Path(self.directory.name) / 'state.json'
        saved = json.loads(path.read_text())
        saved['engine']['enabled'] = True
        saved['engine']['orders'] = [{'status': 'pending', 'id': 'restart-fixture'}]
        saved['runs'] = [{'id': 'interrupted-fixture', 'status': 'running'}]
        path.write_text(json.dumps(saved))
        self.start()
        self.assertEqual(self.state['ledger']['cash'], 12345)
        self.assertEqual(self.state['settings']['symbols'], ['DEMO'])
        self.assertFalse(self.state['engine']['enabled'])
        self.assertEqual(self.state['engine']['orders'][0]['status'], 'cancelled')
        self.assertEqual(self.state['runs'][0]['status'], 'interrupted')

    def test_sec_configuration_preview_and_restart_never_expose_contact_in_runs(self):
        before = self.request('/api/state')[1]
        code, preview = self.post('/api/filings', {'symbol': 'TEST'})
        self.assertEqual(code, 200)
        self.assertEqual(preview['status'], 'not_configured')
        self.assertEqual(self.request('/api/state')[1], before)
        contact = 'http-fixture@example.org'
        for invalid in [{'contact_email': 'invalid'}, {'enabled': 'yes'},
                        {'contact_email': 'name@example.org\r\nX-Injected: header'}]:
            self.assertEqual(self.post('/api/data-sources', invalid)[0], 400)
        config = {'enabled': False, 'contact_email': contact}
        self.assertEqual(self.post('/api/data-sources', config)[0], 200)
        code, preview = self.post('/api/filings', {'symbol': 'TEST'})
        self.assertEqual(code, 200)
        self.assertEqual(preview['status'], 'disabled')
        self.assertNotIn(contact, json.dumps(preview))
        state = self.request('/api/state')[1]
        self.assertEqual(state['data_sources'], {**config, 'configured': True})
        self.assertEqual(state['ledger'], before['ledger'])
        self.assertEqual(state['runs'], before['runs'])
        self.assertFalse(state['engine']['enabled'])
        self.assertNotIn(contact, (Path(self.directory.name) / 'state.json').read_text())
        self.assertEqual(self.post('/api/filings', {'symbol': '../state.json'})[0], 400)
        self.stop()
        self.start()
        self.assertEqual(self.state['data_sources'], {**config, 'configured': True})
        self.assertFalse(self.state['data_preview'])


if __name__ == '__main__':
    unittest.main()
