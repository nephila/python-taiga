import io
import os
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

import requests

import taiga.exceptions
from taiga.requestmaker import RequestMaker

from .tools import MockResponse


class TestRequestMaker(unittest.TestCase):
    @patch("taiga.requestmaker.requests.get")
    def test_call_requests_get(self, requests_get):
        rm = RequestMaker(api_path="/", host="host", token="f4k3")
        requests_get.return_value = MockResponse(200, "")
        rm.get("/nowhere")
        self.assertTrue(requests_get.called)

    @patch("taiga.requestmaker.requests.post")
    def test_call_requests_post(self, requests_post):
        rm = RequestMaker(api_path="/", host="host", token="f4k3")
        requests_post.return_value = MockResponse(200, "")
        rm.post("/nowhere")
        self.assertTrue(requests_post.called)

    @patch("taiga.requestmaker.requests.post")
    def test_call_requests_post_with_files(self, requests_post):
        rm = RequestMaker(api_path="/v1/", host="http://host", token="f4k3")
        requests_post.return_value = MockResponse(200, "")
        file_desc = open("tests/resources/fake_objects.json")
        rm.post("nowhere", files={"sample": file_desc})
        requests_post.assert_called_once_with(
            "http://host/v1/nowhere",
            files={"sample": file_desc},
            verify=True,
            data=None,
            params={},
            headers={"Authorization": "Bearer f4k3", "x-disable-pagination": "True"},
            proxies=None,
            timeout=None,
        )

    @patch("taiga.requestmaker.requests.put")
    def test_call_requests_put(self, requests_put):
        rm = RequestMaker(api_path="/", host="host", token="f4k3")
        requests_put.return_value = MockResponse(200, "")
        rm.put("/nowhere")
        self.assertTrue(requests_put.called)

    @patch("taiga.requestmaker.requests.patch")
    def test_call_requests_patch(self, requests_patch):
        rm = RequestMaker(api_path="/", host="host", token="f4k3")
        requests_patch.return_value = MockResponse(200, "")
        rm.patch("/nowhere")
        self.assertTrue(requests_patch.called)

    @patch("taiga.requestmaker.requests.delete")
    def test_call_requests_delete(self, requests_delete):
        rm = RequestMaker(api_path="/", host="host", token="f4k3")
        requests_delete.return_value = MockResponse(200, "")
        rm.delete("/nowhere")
        self.assertTrue(requests_delete.called)

    @patch("taiga.requestmaker.requests.get")
    def test_call_requests_get_raise_exception_on_bad_response(self, requests_get):
        rm = RequestMaker(api_path="/", host="host", token="f4k3")
        requests_get.return_value = MockResponse(400, "")
        self.assertRaises(taiga.exceptions.TaigaRestException, rm.get, "/nowhere")

    @patch("taiga.requestmaker.requests.post")
    def test_call_requests_post_raise_exception_on_bad_response(self, requests_post):
        rm = RequestMaker(api_path="/", host="host", token="f4k3")
        requests_post.return_value = MockResponse(400, "")
        self.assertRaises(taiga.exceptions.TaigaRestException, rm.post, "/nowhere")

    @patch("taiga.requestmaker.requests.put")
    def test_call_requests_put_raise_exception_on_bad_response(self, requests_put):
        rm = RequestMaker(api_path="/", host="host", token="f4k3")
        requests_put.return_value = MockResponse(400, "")
        self.assertRaises(taiga.exceptions.TaigaRestException, rm.put, "/nowhere")

    @patch("taiga.requestmaker.requests.patch")
    def test_call_requests_patch_raise_exception_on_bad_response(self, requests_patch):
        rm = RequestMaker(api_path="/", host="host", token="f4k3")
        requests_patch.return_value = MockResponse(400, "")
        self.assertRaises(taiga.exceptions.TaigaRestException, rm.patch, "/nowhere")

    @patch("taiga.requestmaker.requests.delete")
    def test_call_requests_delete_raise_exception_on_bad_response(self, requests_delete):
        rm = RequestMaker(api_path="/", host="host", token="f4k3")
        requests_delete.return_value = MockResponse(400, "")
        self.assertRaises(taiga.exceptions.TaigaRestException, rm.delete, "/nowhere")

    @patch("taiga.requestmaker.requests.get")
    def test_call_requests_get_raise_exception_on_requests_error(self, requests_get):
        rm = RequestMaker(api_path="/", host="host", token="f4k3")
        requests_get.side_effect = requests.RequestException()
        self.assertRaises(taiga.exceptions.TaigaRestException, rm.get, "/nowhere")

    @patch("taiga.requestmaker.requests.post")
    def test_call_requests_post_raise_exception_on_requests_error(self, requests_post):
        rm = RequestMaker(api_path="/", host="host", token="f4k3")
        requests_post.side_effect = requests.RequestException()
        self.assertRaises(taiga.exceptions.TaigaRestException, rm.post, "/nowhere")

    @patch("taiga.requestmaker.requests.put")
    def test_call_requests_put_raise_exception_on_requests_error(self, requests_put):
        rm = RequestMaker(api_path="/", host="host", token="f4k3")
        requests_put.side_effect = requests.RequestException()
        self.assertRaises(taiga.exceptions.TaigaRestException, rm.put, "/nowhere")

    @patch("taiga.requestmaker.requests.patch")
    def test_call_requests_patch_raise_exception_on_requests_error(self, requests_patch):
        rm = RequestMaker(api_path="/", host="host", token="f4k3")
        requests_patch.side_effect = requests.RequestException()
        self.assertRaises(taiga.exceptions.TaigaRestException, rm.patch, "/nowhere")

    @patch("taiga.requestmaker.requests.delete")
    def test_call_requests_delete_raise_exception_on_requests_error(self, requests_delete):
        rm = RequestMaker(api_path="/", host="host", token="f4k3")
        requests_delete.side_effect = requests.RequestException()
        self.assertRaises(taiga.exceptions.TaigaRestException, rm.delete, "/nowhere")

    def test_timeout_passed_on_every_verb(self):
        for verb in ("get", "post", "put", "patch", "delete"):
            with self.subTest(verb=verb), patch(f"taiga.requestmaker.requests.{verb}") as mocked:
                mocked.return_value = MockResponse(200, "")
                rm = RequestMaker(api_path="/", host="host", token="f4k3", timeout=7)
                getattr(rm, verb)("/nowhere")
                self.assertEqual(mocked.call_args.kwargs["timeout"], 7)

    @patch("taiga.requestmaker.requests.get")
    def test_network_error_raises_taiga_network_error(self, requests_get):
        requests_get.side_effect = requests.exceptions.ReadTimeout()
        rm = RequestMaker(api_path="/", host="host", token="f4k3")
        with self.assertRaises(taiga.exceptions.TaigaNetworkError) as ctx:
            rm.get("/nowhere")
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertIn("ReadTimeout", str(ctx.exception))
        self.assertIsInstance(ctx.exception, taiga.exceptions.TaigaRestException)


class TestRequestMakerRetries(unittest.TestCase):
    def make(self, retries):
        return RequestMaker(api_path="/", host="http://host", token="f4k3", retries=retries)

    @patch.object(RequestMaker, "_sleep")
    @patch("taiga.requestmaker.requests.get")
    def test_get_retries_then_succeeds(self, requests_get, sleep):
        ok = MockResponse(200, "")
        requests_get.side_effect = [requests.exceptions.ConnectionError(), MockResponse(503, ""), ok]
        result = self.make(3).get("/nowhere")
        self.assertIs(result, ok)
        self.assertEqual(requests_get.call_count, 3)
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [0.5, 1])

    @patch.object(RequestMaker, "_sleep")
    @patch("taiga.requestmaker.requests.get")
    def test_get_gives_up_after_retries(self, requests_get, sleep):
        requests_get.side_effect = requests.exceptions.ConnectionError()
        with self.assertRaises(taiga.exceptions.TaigaNetworkError):
            self.make(2).get("/nowhere")
        self.assertEqual(requests_get.call_count, 3)
        self.assertEqual(sleep.call_count, 2)

    @patch.object(RequestMaker, "_sleep")
    @patch("taiga.requestmaker.requests.get")
    def test_get_backoff_is_capped(self, requests_get, sleep):
        requests_get.side_effect = requests.exceptions.ConnectionError()
        with self.assertRaises(taiga.exceptions.TaigaNetworkError):
            self.make(4).get("/nowhere")
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [0.5, 1, 2, 2])

    @patch.object(RequestMaker, "_sleep")
    @patch("taiga.requestmaker.requests.get")
    def test_get_does_not_retry_4xx(self, requests_get, sleep):
        requests_get.return_value = MockResponse(404, "nope")
        with self.assertRaises(taiga.exceptions.TaigaRestException):
            self.make(3).get("/nowhere")
        self.assertEqual(requests_get.call_count, 1)
        sleep.assert_not_called()

    @patch.object(RequestMaker, "_sleep")
    @patch("taiga.requestmaker.requests.get")
    def test_get_final_5xx_raises_rest_exception(self, requests_get, sleep):
        requests_get.return_value = MockResponse(503, "down")
        with self.assertRaises(taiga.exceptions.TaigaRestException) as ctx:
            self.make(2).get("/nowhere")
        self.assertEqual(ctx.exception.status_code, 503)
        self.assertEqual(requests_get.call_count, 3)

    @patch.object(RequestMaker, "_sleep")
    @patch("taiga.requestmaker.requests.get")
    def test_get_failed_response_not_cached(self, requests_get, sleep):
        ok = MockResponse(200, "")
        requests_get.side_effect = [MockResponse(503, ""), ok]
        rm = self.make(1)
        self.assertIs(rm.get("/nowhere", cache=True), ok)
        self.assertIs(rm.get("/nowhere", cache=True), ok)
        self.assertEqual(requests_get.call_count, 2)

    @patch("taiga.requestmaker.requests.get")
    def test_get_default_no_retries(self, requests_get):
        requests_get.side_effect = requests.exceptions.ConnectionError()
        rm = RequestMaker(api_path="/", host="http://host", token="f4k3")
        with self.assertRaises(taiga.exceptions.TaigaNetworkError):
            rm.get("/nowhere")
        self.assertEqual(requests_get.call_count, 1)

    def test_writes_do_not_retry(self):
        for verb, args in (("post", ()), ("put", ()), ("patch", ()), ("delete", ())):
            with (
                self.subTest(verb=verb),
                patch(f"taiga.requestmaker.requests.{verb}") as mocked,
                patch.object(RequestMaker, "_sleep") as sleep,
            ):
                mocked.side_effect = requests.exceptions.ConnectionError()
                with self.assertRaises(taiga.exceptions.TaigaNetworkError):
                    getattr(self.make(3), verb)("/nowhere", *args)
                self.assertEqual(mocked.call_count, 1)
                sleep.assert_not_called()

    @patch.object(RequestMaker, "_sleep")
    @patch("taiga.requestmaker.requests.get")
    def test_get_default_returns_5xx_response_unchanged(self, requests_get, sleep):
        resp = MockResponse(503, "down")
        requests_get.return_value = resp
        rm = RequestMaker(api_path="/", host="http://host", token="f4k3")
        self.assertIs(rm.get("/nowhere"), resp)
        self.assertEqual(requests_get.call_count, 1)
        sleep.assert_not_called()

    @patch("taiga.requestmaker.requests.get")
    def test_get_404_not_cached(self, requests_get):
        requests_get.return_value = MockResponse(404, "nope")
        rm = RequestMaker(api_path="/", host="http://host", token="f4k3")
        for _ in range(2):
            with self.assertRaises(taiga.exceptions.TaigaRestException):
                rm.get("/nowhere", cache=True)
        self.assertEqual(requests_get.call_count, 2)


class TestRequestMakerReauth(unittest.TestCase):
    VERBS = ("get", "post", "put", "patch", "delete")

    def make(self, on_unauthorized=None, **kwargs):
        return RequestMaker(api_path="/", host="http://host", token="old", on_unauthorized=on_unauthorized, **kwargs)

    def test_401_triggers_single_reauth_and_replay(self):
        for verb in self.VERBS:
            with self.subTest(verb=verb), patch(f"taiga.requestmaker.requests.{verb}") as mocked:
                ok = MockResponse(200, "")
                mocked.side_effect = [MockResponse(401, ""), ok]
                callback = Mock(return_value="new")
                rm = self.make(callback)
                self.assertIs(getattr(rm, verb)("/nowhere"), ok)
                callback.assert_called_once_with()
                self.assertEqual(rm.token, "new")
                self.assertEqual(mocked.call_count, 2)
                first, replay = mocked.call_args_list
                self.assertEqual(first.kwargs["headers"]["Authorization"], "Bearer old")
                self.assertEqual(replay.kwargs["headers"]["Authorization"], "Bearer new")

    @patch("taiga.requestmaker.requests.post")
    def test_401_replay_rebuilds_files_upload_headers(self, requests_post):
        ok = MockResponse(200, "")
        requests_post.side_effect = [MockResponse(401, ""), ok]
        rm = self.make(Mock(return_value="new"))
        with open("tests/resources/fake_objects.json") as file_desc:
            self.assertIs(rm.post("nowhere", files={"sample": file_desc}), ok)
        replay = requests_post.call_args_list[1]
        self.assertEqual(replay.kwargs["headers"], {"Authorization": "Bearer new", "x-disable-pagination": "True"})
        self.assertEqual(replay.kwargs["files"], {"sample": file_desc})

    @staticmethod
    def reading_post(bodies, responses):
        """Fake ``requests.post`` that consumes every file like ``requests`` does when encoding."""
        responses = iter(responses)

        def fake_post(url, files=None, **kwargs):
            body = {}
            for name, value in files.items():
                content = value[1] if isinstance(value, tuple) else value
                body[name] = content if isinstance(content, (bytes, str)) else content.read()
            bodies.append(body)
            return next(responses)

        return fake_post

    def test_401_replay_resends_full_file_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "upload.bin")
            with open(path, "wb") as fh:
                fh.write(b"real file content")
            shapes = {
                "temp file": lambda: open(path, "rb"),  # noqa: SIM115 - closed below
                "BytesIO": lambda: io.BytesIO(b"real file content"),
            }
            for label, opener in shapes.items():
                for wrap in ("plain", "tuple"):
                    with self.subTest(shape=label, wrap=wrap), patch("taiga.requestmaker.requests.post") as mocked:
                        handle = opener()
                        try:
                            value = handle if wrap == "plain" else ("upload.bin", handle, "application/octet-stream")
                            bodies = []
                            ok = MockResponse(200, "")
                            mocked.side_effect = self.reading_post(bodies, [MockResponse(401, ""), ok])
                            rm = self.make(Mock(return_value="new"))
                            self.assertIs(rm.post("nowhere", files={"attached_file": value}), ok)
                            self.assertEqual(
                                bodies,
                                [{"attached_file": b"real file content"}, {"attached_file": b"real file content"}],
                            )
                        finally:
                            handle.close()

    @patch("taiga.requestmaker.requests.post")
    def test_401_replay_rewinds_to_initial_position(self, requests_post):
        handle = io.BytesIO(b"skip:payload")
        handle.seek(5)
        bodies = []
        requests_post.side_effect = self.reading_post(bodies, [MockResponse(401, ""), MockResponse(200, "")])
        self.make(Mock(return_value="new")).post("nowhere", files={"f": handle})
        self.assertEqual(bodies, [{"f": b"payload"}, {"f": b"payload"}])

    @patch("taiga.requestmaker.requests.post")
    def test_401_replay_with_bytes_content(self, requests_post):
        bodies = []
        requests_post.side_effect = self.reading_post(bodies, [MockResponse(401, ""), MockResponse(200, "")])
        self.make(Mock(return_value="new")).post("nowhere", files={"f": ("a.txt", b"inline")})
        self.assertEqual(bodies, [{"f": b"inline"}, {"f": b"inline"}])

    @patch("taiga.requestmaker.requests.post")
    def test_401_with_non_seekable_file_raises_original_without_replay(self, requests_post):
        read_fd, write_fd = os.pipe()
        os.write(write_fd, b"streamed")
        os.close(write_fd)
        with open(read_fd, "rb") as stream:
            self.assertFalse(stream.seekable())
            bodies = []
            requests_post.side_effect = self.reading_post(
                bodies, [MockResponse(401, "expired"), MockResponse(200, "")]
            )
            callback = Mock(return_value="new")
            rm = self.make(callback)
            with self.assertRaises(taiga.exceptions.TaigaRestException) as ctx:
                rm.post("nowhere", files={"f": stream})
        self.assertEqual(ctx.exception.status_code, 401)
        self.assertEqual(str(ctx.exception), "expired")
        self.assertEqual(requests_post.call_count, 1)
        callback.assert_not_called()
        self.assertEqual(rm.token, "old")

    def test_falsy_callback_token_raises_original_401(self):
        for returned in (None, ""):
            with self.subTest(returned=returned), patch("taiga.requestmaker.requests.get") as mocked:
                mocked.return_value = MockResponse(401, "expired")
                callback = Mock(return_value=returned)
                rm = self.make(callback)
                with self.assertRaises(taiga.exceptions.TaigaRestException) as ctx:
                    rm.get("/nowhere")
                self.assertEqual(ctx.exception.status_code, 401)
                self.assertEqual(str(ctx.exception), "expired")
                callback.assert_called_once_with()
                self.assertEqual(mocked.call_count, 1)
                self.assertEqual(rm.token, "old")

    def test_second_401_raises(self):
        for verb in self.VERBS:
            with self.subTest(verb=verb), patch(f"taiga.requestmaker.requests.{verb}") as mocked:
                mocked.return_value = MockResponse(401, "")
                callback = Mock(return_value="new")
                with self.assertRaises(taiga.exceptions.TaigaRestException) as ctx:
                    getattr(self.make(callback), verb)("/nowhere")
                self.assertEqual(ctx.exception.status_code, 401)
                callback.assert_called_once_with()
                self.assertEqual(mocked.call_count, 2)

    def test_callback_failure_raises_original_401(self):
        for verb in self.VERBS:
            with self.subTest(verb=verb), patch(f"taiga.requestmaker.requests.{verb}") as mocked:
                mocked.return_value = MockResponse(401, "expired")
                login_error = taiga.exceptions.TaigaNetworkError(
                    "http://host/auth", 400, "Network error (ReadTimeout)"
                )
                callback = Mock(side_effect=login_error)
                rm = self.make(callback)
                with self.assertRaises(taiga.exceptions.TaigaRestException) as ctx:
                    getattr(rm, verb)("/nowhere")
                self.assertNotIsInstance(ctx.exception, taiga.exceptions.TaigaNetworkError)
                self.assertEqual(ctx.exception.status_code, 401)
                self.assertEqual(ctx.exception.method, verb.upper())
                self.assertEqual(
                    str(ctx.exception), "expired (re-login failed: TaigaNetworkError: Network error (ReadTimeout))"
                )
                self.assertIs(ctx.exception.__cause__, login_error)
                callback.assert_called_once_with()
                self.assertEqual(mocked.call_count, 1)
                self.assertEqual(rm.token, "old")

    @patch("taiga.requestmaker.requests.get")
    def test_callback_rest_failure_names_login_error(self, requests_get):
        requests_get.return_value = MockResponse(401, '{"_error_message": "Token expired"}')
        login_error = taiga.exceptions.TaigaRestException(
            "http://host/auth", 401, '{"_error_message": "No active account found with the given credentials"}'
        )
        rm = self.make(Mock(side_effect=login_error))
        with self.assertRaises(taiga.exceptions.TaigaRestException) as ctx:
            rm.get("/nowhere")
        self.assertEqual(ctx.exception.status_code, 401)
        self.assertEqual(
            str(ctx.exception),
            "Token expired (re-login failed: TaigaRestException: No active account found with the given credentials)",
        )

    @patch("taiga.requestmaker.requests.get")
    def test_callback_other_failure_names_only_its_class(self, requests_get):
        # Anything but a Taiga REST/network error may carry arbitrary text (even credentials):
        # only its class name is reported.
        requests_get.return_value = MockResponse(401, "expired")
        login_error = RuntimeError("login with secret_pw failed")
        rm = self.make(Mock(side_effect=login_error))
        with self.assertRaises(taiga.exceptions.TaigaRestException) as ctx:
            rm.get("/nowhere")
        self.assertEqual(ctx.exception.status_code, 401)
        self.assertEqual(str(ctx.exception), "expired (re-login failed: RuntimeError)")
        self.assertNotIn("secret_pw", str(ctx.exception))
        self.assertIs(ctx.exception.__cause__, login_error)

    @patch("taiga.requestmaker.requests.get")
    def test_callback_failure_releases_lock(self, requests_get):
        requests_get.side_effect = [MockResponse(401, ""), MockResponse(401, ""), MockResponse(200, "")]
        rm = self.make(Mock(side_effect=[RuntimeError("boom"), "new"]))
        with self.assertRaises(taiga.exceptions.TaigaRestException):
            rm.get("/nowhere")
        self.assertEqual(rm.get("/nowhere").status_code, 200)
        self.assertEqual(rm.token, "new")

    def test_no_callback_leaves_401_unchanged(self):
        for verb in self.VERBS:
            with self.subTest(verb=verb), patch(f"taiga.requestmaker.requests.{verb}") as mocked:
                mocked.return_value = MockResponse(401, "")
                rm = self.make()
                with self.assertRaises(taiga.exceptions.TaigaRestException) as ctx:
                    getattr(rm, verb)("/nowhere")
                self.assertEqual(ctx.exception.status_code, 401)
                self.assertEqual(mocked.call_count, 1)
                self.assertEqual(rm.token, "old")

    @patch.object(RequestMaker, "_sleep")
    @patch("taiga.requestmaker.requests.get")
    def test_401_replay_does_not_consume_get_retries(self, requests_get, sleep):
        ok = MockResponse(200, "")
        requests_get.side_effect = [MockResponse(503, ""), MockResponse(401, ""), ok]
        rm = self.make(Mock(return_value="new"), retries=1)
        self.assertIs(rm.get("/nowhere"), ok)
        self.assertEqual(requests_get.call_count, 3)
        self.assertEqual(sleep.call_count, 1)

    @patch("taiga.requestmaker.requests.get")
    def test_401_not_cached_and_replay_success_cached(self, requests_get):
        ok = MockResponse(200, "")
        requests_get.side_effect = [MockResponse(401, ""), ok]
        rm = self.make(Mock(return_value="new"))
        self.assertIs(rm.get("/nowhere", cache=True), ok)
        self.assertIs(rm.get("/nowhere", cache=True), ok)
        self.assertEqual(requests_get.call_count, 2)

    @patch("taiga.requestmaker.requests.get")
    def test_concurrent_401s_login_once(self, requests_get):
        # Both threads must send their first request with the old token before either
        # re-authenticates: the barrier holds the first responses until both have arrived.
        first_requests = threading.Barrier(2, timeout=5)

        def fake_get(url, headers, **kwargs):
            if headers["Authorization"] == "Bearer old":
                first_requests.wait()
                return MockResponse(401, "")
            return MockResponse(200, "")

        requests_get.side_effect = fake_get
        calls = []

        def callback():
            calls.append(threading.current_thread().name)
            time.sleep(0.05)  # widen the window a missing lock would expose
            return "new"

        rm = self.make(callback)
        results, errors = [], []

        def worker():
            try:
                results.append(rm.get("/nowhere").status_code)
            except taiga.exceptions.TaigaException as exc:  # pragma: no cover - surfaced by the assertions below
                errors.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)
        self.assertFalse(any(thread.is_alive() for thread in threads))
        self.assertEqual(errors, [])
        self.assertEqual(results, [200, 200])
        self.assertEqual(len(calls), 1)
        self.assertEqual(rm.token, "new")
        self.assertEqual(requests_get.call_count, 4)


class TestRequestMakerRaiseServerErrors(unittest.TestCase):
    VERBS = ("get", "post", "put", "patch", "delete")

    def make(self, **kwargs):
        return RequestMaker(api_path="/", host="http://host", token="f4k3", **kwargs)

    def test_default_flag_is_false(self):
        self.assertFalse(self.make().raise_server_errors)

    def test_flag_raises_proxy_errors_on_every_verb_without_retrying_writes(self):
        for verb in self.VERBS:
            for status in (502, 503, 504):
                with (
                    self.subTest(verb=verb, status=status),
                    patch(f"taiga.requestmaker.requests.{verb}") as mocked,
                    patch.object(RequestMaker, "_sleep") as sleep,
                ):
                    mocked.return_value = MockResponse(status, "<html>Bad Gateway</html>")
                    with self.assertRaises(taiga.exceptions.TaigaRestException) as ctx:
                        getattr(self.make(raise_server_errors=True), verb)("/nowhere")
                    self.assertEqual(ctx.exception.status_code, status)
                    self.assertEqual(ctx.exception.method, verb.upper())
                    self.assertEqual(mocked.call_count, 1)
                    sleep.assert_not_called()

    def test_flag_raises_other_5xx_above_500(self):
        for status in (501, 505):
            with self.subTest(status=status), patch("taiga.requestmaker.requests.delete") as mocked:
                mocked.return_value = MockResponse(status, "")
                with self.assertRaises(taiga.exceptions.TaigaRestException) as ctx:
                    self.make(raise_server_errors=True).delete("/nowhere")
                self.assertEqual(ctx.exception.status_code, status)

    def test_without_flag_writes_return_5xx_unchanged(self):
        for verb in ("post", "put", "patch", "delete"):
            with self.subTest(verb=verb), patch(f"taiga.requestmaker.requests.{verb}") as mocked:
                resp = MockResponse(502, "<html>Bad Gateway</html>")
                mocked.return_value = resp
                self.assertIs(getattr(self.make(), verb)("/nowhere"), resp)
                self.assertEqual(mocked.call_count, 1)

    @patch.object(RequestMaker, "_sleep")
    @patch("taiga.requestmaker.requests.get")
    def test_flag_get_without_retries_raises_immediately(self, requests_get, sleep):
        requests_get.return_value = MockResponse(503, "down")
        with self.assertRaises(taiga.exceptions.TaigaRestException) as ctx:
            self.make(raise_server_errors=True).get("/nowhere")
        self.assertEqual(ctx.exception.status_code, 503)
        self.assertEqual(requests_get.call_count, 1)
        sleep.assert_not_called()

    @patch.object(RequestMaker, "_sleep")
    @patch("taiga.requestmaker.requests.get")
    def test_flag_get_still_retries_first(self, requests_get, sleep):
        ok = MockResponse(200, "")
        requests_get.side_effect = [MockResponse(502, ""), ok]
        self.assertIs(self.make(raise_server_errors=True, retries=2).get("/nowhere"), ok)
        self.assertEqual(requests_get.call_count, 2)

    @patch.object(RequestMaker, "_sleep")
    @patch("taiga.requestmaker.requests.get")
    def test_flag_get_raises_after_retries_exhausted(self, requests_get, sleep):
        requests_get.return_value = MockResponse(504, "")
        with self.assertRaises(taiga.exceptions.TaigaRestException) as ctx:
            self.make(raise_server_errors=True, retries=2).get("/nowhere")
        self.assertEqual(ctx.exception.status_code, 504)
        self.assertEqual(requests_get.call_count, 3)

    @patch("taiga.requestmaker.requests.get")
    def test_flag_does_not_cache_server_errors(self, requests_get):
        ok = MockResponse(200, "")
        requests_get.side_effect = [MockResponse(502, ""), ok]
        rm = self.make(raise_server_errors=True)
        with self.assertRaises(taiga.exceptions.TaigaRestException):
            rm.get("/nowhere", cache=True)
        self.assertIs(rm.get("/nowhere", cache=True), ok)
