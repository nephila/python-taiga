import unittest
from unittest.mock import patch

import requests

import taiga.exceptions
from taiga import TaigaAPI

from .tools import MockResponse, create_mock_json


class TestAuth(unittest.TestCase):
    @patch("taiga.client.TaigaAPI._init_resources")
    def test_call_init_if_token_provided(self, init):
        TaigaAPI(token="f4k3")
        init.assert_called_once_with()

    @patch("taiga.client.TaigaAPI._init_resources")
    def test_not_call_init_if_no_token_provided(self, init):
        TaigaAPI(host="host")
        self.assertFalse(init.called)

    @patch("taiga.client.requests")
    def test_auth_success(self, requests):
        requests.post.return_value = MockResponse(200, create_mock_json("tests/resources/auth_user_success.json"))
        api = TaigaAPI(host="host")
        api.auth("valid_user", "valid_password")
        self.assertEqual(api.token, "f4k3")

    @patch("taiga.client.requests")
    def test_auth_not_success(self, requests):
        requests.post.return_value = MockResponse(401, "Not allowed")
        api = TaigaAPI(host="host")
        self.assertRaises(taiga.exceptions.TaigaRestException, api.auth, "valid_user", "valid_password")

    @patch("taiga.client.requests")
    def test_auth_passes_timeout(self, requests):
        requests.post.return_value = MockResponse(200, create_mock_json("tests/resources/auth_user_success.json"))
        api = TaigaAPI(host="host", timeout=7)
        api.auth("valid_user", "valid_password")
        self.assertEqual(requests.post.call_args.kwargs["timeout"], 7)
        self.assertEqual(api.raw_request.timeout, 7)

    @patch("taiga.client.requests.post")
    def test_auth_network_error_hides_password(self, requests_post):
        requests_post.side_effect = requests.exceptions.ConnectTimeout("boom secret_pw")
        api = TaigaAPI(host="host")
        with self.assertRaises(taiga.exceptions.TaigaNetworkError) as ctx:
            api.auth("valid_user", "secret_pw")
        self.assertNotIn("secret_pw", str(ctx.exception))

    @patch("taiga.client.requests.post")
    def test_auth_connection_error(self, requests_post):
        requests_post.side_effect = requests.RequestException()
        api = TaigaAPI(host="host")
        self.assertRaises(taiga.exceptions.TaigaRestException, api.auth, "valid_user", "valid_password")

    @patch("taiga.client.requests")
    def test_refresh_token_not_success(self, requests):
        requests.post.return_value = MockResponse(401, "Not allowed")
        api = TaigaAPI(host="host")
        self.assertRaises(taiga.exceptions.TaigaRestException, api.refresh_token, "testToken")

    @patch("taiga.client.requests.post")
    def test_refresh_token_connection_error(self, requests_post):
        requests_post.side_effect = requests.RequestException()
        api = TaigaAPI(host="host")
        self.assertRaises(taiga.exceptions.TaigaRestException, api.refresh_token, "testToken")

    @patch("taiga.client.requests.post")
    def test_refresh_token_network_error_and_timeout(self, requests_post):
        requests_post.side_effect = requests.exceptions.ReadTimeout("secret_refresh")
        api = TaigaAPI(host="host", timeout=7)
        with self.assertRaises(taiga.exceptions.TaigaNetworkError) as ctx:
            api.refresh_token("secret_refresh")
        self.assertNotIn("secret_refresh", str(ctx.exception))
        self.assertEqual(requests_post.call_args.kwargs["timeout"], 7)

    @patch("taiga.client.TaigaAPI._init_resources")
    def test_token_constructor_forwards_request_kwargs(self, init):
        cb = object()
        api = TaigaAPI(host="host", token="x", timeout=7, retries=2, on_unauthorized=cb)
        self.assertEqual(api.raw_request.timeout, 7)
        self.assertEqual(api.raw_request.retries, 2)
        self.assertIs(api.raw_request.on_unauthorized, cb)

    @patch("taiga.client.TaigaAPI._init_resources")
    def test_raise_server_errors_defaults_to_false(self, init):
        api = TaigaAPI(host="host", token="x")
        self.assertFalse(api.raise_server_errors)
        self.assertFalse(api.raw_request.raise_server_errors)

    @patch("taiga.client.TaigaAPI._init_resources")
    def test_token_constructor_forwards_raise_server_errors(self, init):
        api = TaigaAPI(host="host", token="x", raise_server_errors=True)
        self.assertTrue(api.raw_request.raise_server_errors)

    @patch("taiga.client.requests")
    def test_auth_and_refresh_forward_raise_server_errors(self, requests):
        requests.post.return_value = MockResponse(200, create_mock_json("tests/resources/auth_user_success.json"))
        api = TaigaAPI(host="host", raise_server_errors=True)
        api.auth("valid_user", "valid_password")
        self.assertTrue(api.raw_request.raise_server_errors)
        api.refresh_token()
        self.assertTrue(api.raw_request.raise_server_errors)

    def test_refresh_token_without_auth(self):
        api = TaigaAPI(host="host")
        self.assertRaises(ValueError, api.refresh_token)

    @patch("taiga.client.requests.post")
    def test_refresh_token_passed_token(self, requests_post):
        requests_post.return_value = MockResponse(
            200, create_mock_json("tests/resources/auth_refresh_token_success.json")
        )
        api = TaigaAPI(host="host")
        api.refresh_token("testToken")
        requests_post.assert_called_with(
            "host/api/v1/auth/refresh",
            data='{"refresh": "testToken"}',
            headers={"Content-type": "application/json"},
            verify=True,
            proxies=None,
            timeout=None,
        )

    @patch("taiga.client.requests.post")
    def test_refresh_token_with_auth(self, requests_post):
        requests_post.return_value = MockResponse(200, create_mock_json("tests/resources/auth_user_success.json"))
        api = TaigaAPI(host="host")
        api.auth("valid_user", "valid_password")
        self.assertEqual(api.token, "f4k3")
        self.assertEqual(api.token_refresh, "j5l4")
        requests_post.reset_mock()
        requests_post.return_value = MockResponse(
            200, create_mock_json("tests/resources/auth_refresh_token_success.json")
        )
        api.refresh_token()
        self.assertEqual(api.token, "newToken")
        self.assertEqual(api.token_refresh, "newRefreshToken")
