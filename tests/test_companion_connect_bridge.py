import json
import unittest
from queue import Queue
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from desktop_companion.connect_bridge import start_connect_bridge


class CompanionConnectTests(unittest.TestCase):
    def setUp(self):
        self.offers = Queue(maxsize=1)
        self.server = start_connect_bridge(self.offers, port=0)
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown();
        self.server.server_close()

    def request(self, path, body=None, origin="http://localhost:3000", headers=None):
        request = Request(self.base + path, data=json.dumps(body).encode() if body is not None else None,
                          headers={"Origin": origin, "Content-Type": "application/json", **(headers or {})})
        try:
            with urlopen(request, timeout=3) as response:
                return response.status, json.load(response), response.headers
        except HTTPError as response:
            return response.code, json.load(response), response.headers

    def test_handoff_only_queues_consent_never_pairs_or_exposes_credentials(self):
        status, discovery, headers = self.request('/status')
        self.assertEqual(status, 200);
        self.assertEqual(headers['Cache-Control'], 'no-store')
        body = {"challenge": discovery['challenge'], "code": "synthetic-one-time-code-12345"}
        status, result, _ = self.request('/connect', body)
        self.assertEqual(status, 202);
        self.assertEqual(result, {"status": "awaiting_window_approval"})
        self.assertEqual(self.offers.get_nowait()['code'], body['code'])
        self.assertEqual(self.request('/connect', body)[0], 400)
        self.assertNotIn('token', str(result));
        self.assertNotIn('windows', str(result))

    def test_origin_host_path_content_type_and_payload_are_fenced(self):
        self.assertEqual(self.request('/status', origin='https://evil.example')[0], 403)
        self.assertEqual(self.request('/status', headers={'Host': 'evil.example'})[0], 403)
        self.assertEqual(self.request('/commands')[0], 404)
        challenge = self.request('/status')[1]['challenge']
        body = {'code': 'synthetic-one-time-code-12345', 'challenge': challenge}
        self.assertEqual(self.request('/connect', body, headers={'Content-Type': 'text/plain'})[0], 400)
        self.assertEqual(self.request('/connect', {**body, 'window_id': 3})[0], 400)
        self.assertEqual(self.request('/connect', {**body, 'challenge': 'stale'})[0], 400)
        self.assertEqual(self.request('/connect', body)[0], 202)
        self.assertEqual(self.offers.qsize(), 1)
        challenge = self.request('/status')[1]['challenge']
        self.assertEqual(self.request('/connect', {**body, 'challenge': challenge})[0], 409)
        self.assertEqual(self.offers.qsize(), 1)

    def test_challenge_expiry_cannot_prepare_a_request(self):
        challenge = self.request('/status')[1]['challenge'];
        self.server.challenge_expires = 0
        self.assertEqual(self.request('/connect', {'challenge': challenge, 'code': 'synthetic-one-time-code-12345'})[0],
                         400)
        self.assertTrue(self.offers.empty())


class CompanionConsentTests(unittest.TestCase):
    def companion(self):
        from unittest.mock import Mock, patch
        try:
            from desktop_companion.app import Companion
        except ImportError:
            # The backend image has no Tk runtime. These tests exercise consent
            # methods with fake widgets, not GUI rendering or Windows automation.
            from types import SimpleNamespace
            import sys
            ttk = SimpleNamespace()
            with patch.dict(sys.modules, {"tkinter": SimpleNamespace(END="end", ttk=ttk), "tkinter.ttk": ttk}):
                from desktop_companion.app import Companion

        class Entry:
            value = ''

            def get(self): return self.value

            def delete(self, *_args): self.value = ''

            def insert(self, _index, value): self.value = value

        c = Companion.__new__(Companion)
        c.connect_offers = Queue(maxsize=1);
        c.connect_offer = None;
        c.pending = None
        c.root = Mock();
        c.apps = Mock();
        c.client = Mock();
        c.client.token = None
        c.code = Entry();
        c.status = Mock();
        c.list = Mock();
        c.list.curselection.return_value = []
        c.candidates = [object()];
        c.refresh = Mock();
        c.show_preview = Mock();
        c.connect_button = Mock()
        return c

    def test_offer_requires_fresh_local_selection_and_explicit_pair_click(self):
        import time
        c = self.companion()
        c.connect_offers.put({'code': 'synthetic-one-time-code-12345', 'origin': 'http://localhost:3000',
                              'expires': time.monotonic() + 300})
        c.tick()
        c.client.pair.assert_not_called();
        c.list.selection_clear.assert_called_once()
        c.pair();
        c.client.pair.assert_not_called()
        c.connect_offers.put({'code': 'synthetic-one-time-code-12345', 'origin': 'http://localhost:3000',
                              'expires': time.monotonic() + 300})
        c.tick();
        c.list.curselection.return_value = [0];
        c.pair()
        c.client.pair.assert_called_once_with('synthetic-one-time-code-12345')
        self.assertEqual(c.code.get(), '')
        self.assertIsNone(c.connect_offer)

    def test_stop_and_expiry_revoke_a_queued_local_offer(self):
        c = self.companion()
        c.connect_offers.put({'code': 'synthetic-one-time-code-12345', 'origin': 'http://localhost:3000', 'expires': 0})
        c.stop();
        self.assertTrue(c.connect_offers.empty())
        c.connect_offer = {'expires': 0};
        c.code.insert(0, 'synthetic-one-time-code-12345')
        c.list.curselection.return_value = [0];
        c.pair()
        c.client.pair.assert_not_called();
        self.assertEqual(c.code.get(), '')

    def test_missing_selection_preserves_request_for_the_next_click(self):
        import time
        c = self.companion()
        c.connect_offers.put({'code': 'synthetic-one-time-code-12345', 'origin': 'http://localhost:3000',
                              'expires': time.monotonic() + 300})
        c.tick();
        offer = c.connect_offer
        c.pair()
        self.assertIs(c.connect_offer, offer)
        self.assertEqual(c.code.get(), 'synthetic-one-time-code-12345')
        c.client.stop.assert_not_called();
        c.client.pair.assert_not_called()
        c.list.curselection.return_value = [0]
        c.client.pair.side_effect = lambda _code: setattr(c.client, 'token', 'synthetic-session')
        c.pair()
        c.client.pair.assert_called_once_with('synthetic-one-time-code-12345')
        c.connect_button.configure.assert_called_with(state='disabled')

    def test_repeat_connect_does_not_stop_or_replace_an_active_session(self):
        c = self.companion();
        c.client.token = 'synthetic-session'
        c.list.curselection.return_value = [0]
        c.pair()
        c.client.stop.assert_not_called();
        c.client.pair.assert_not_called()
        c.apps.select.assert_not_called()
        self.assertEqual(c.client.token, 'synthetic-session')
        self.assertIn('Already connected', c.status.set.call_args.args[0])

    def test_empty_code_never_sends_a_pairing_request(self):
        c = self.companion();
        c.list.curselection.return_value = [0]
        c.pair()
        c.client.pair.assert_not_called();
        c.client.stop.assert_not_called()
        self.assertIn('fresh connection', c.status.set.call_args.args[0])
