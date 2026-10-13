import io
import unittest
from unittest.mock import Mock
from urllib.error import HTTPError

from desktop_companion.client import Client, CompanionHTTPError


class ClientErrorTests(unittest.TestCase):
    def test_empty_or_malformed_code_is_rejected_without_network(self):
        client = Client();
        client.opener = Mock()
        for code in ('', 'short', 'x' * 101, 'invalid code with spaces', None):
            with self.assertRaisesRegex(ValueError, 'fresh connection'):
                client.pair(code)
        client.opener.open.assert_not_called()

    def test_pairing_error_is_actionable_and_never_echoes_validation_body(self):
        for status in (401, 422):
            client = Client();
            client.opener = Mock()
            body = io.BytesIO(b'{"detail":[{"input":"private-pairing-code"}]}')
            client.opener.open.side_effect = HTTPError(client.endpoint + '/pair', status, 'error', {}, body)
            with self.assertRaises(CompanionHTTPError) as result:
                client.pair('synthetic-pairing-code-12345')
            self.assertEqual(result.exception.status_code, status)
            self.assertIn('Click Connect apps', str(result.exception))
            self.assertNotIn('private-pairing-code', str(result.exception))
            self.assertTrue(body.closed)

    def test_actual_402_retains_status_and_operation_without_inventing_billing_requirements(self):
        client = Client();
        client.opener = Mock()
        client.opener.open.side_effect = HTTPError(client.endpoint + '/pair', 402, 'error', {}, io.BytesIO(b'private'))
        with self.assertRaises(CompanionHTTPError) as result:
            client.pair('synthetic-pairing-code-12345')
        self.assertEqual(result.exception.status_code, 402)
        self.assertIn('HTTP 402 on /pair', str(result.exception))
        self.assertNotIn('private', str(result.exception))
