import json
import unittest
from unittest.mock import MagicMock, patch

from agno.tools.everyinfra import EveryInfraTools, TRANSCRIPT_PLATFORM_ACTIONS


def _mock_response(status_code: int, payload: dict) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.text = json.dumps(payload)
    resp.json.return_value = payload
    return resp


class TestEveryInfraTools(unittest.TestCase):
    def test_init_requires_api_key(self):
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaises(ValueError):
                EveryInfraTools()

    def test_trigger_first_docstrings_and_registration(self):
        tk = EveryInfraTools(api_key="ei_test_key")
        self.assertEqual(len(tk.tools), 5)
        for fn in tk.tools:
            doc = (fn.__doc__ or "").strip()
            self.assertTrue(doc.startswith("Use when "), f"Expected trigger-first docstring on {fn.__name__}: {doc}")

    @patch("requests.request")
    def test_web_search_strict_param_routing(self, mock_req):
        mock_req.return_value = _mock_response(200, {"results": [{"title": "Agno", "url": "https://agno.com"}]})
        tk = EveryInfraTools(api_key="ei_test_key")

        out_web = tk.web_search(q="agno framework", tool="web", num=5)
        self.assertIn("Agno", out_web)
        self.assertEqual(
            mock_req.call_args.kwargs["json"],
            {"tool": "web", "params": {"q": "agno framework", "num": 5}},
        )

        tk.web_search(q="https://everyinfra.com/en/docs", tool="read", num=None)
        self.assertEqual(
            mock_req.call_args.kwargs["json"],
            {"tool": "read", "params": {"url": "https://everyinfra.com/en/docs"}},
        )

        tk.web_search(q="https://example.com", tool="harvest", num=3)
        self.assertEqual(
            mock_req.call_args.kwargs["json"],
            {"tool": "harvest", "params": {"target": "https://example.com", "num": 3}},
        )

    @patch("requests.request")
    def test_read_webpage_modes(self, mock_req):
        mock_req.return_value = _mock_response(200, {"results": [{"content": "# Docs"}]})
        tk = EveryInfraTools(api_key="ei_test_key")

        out = tk.read_webpage(url="https://everyinfra.com/en/docs", mode="scrape")
        self.assertIn("# Docs", out)
        self.assertEqual(
            mock_req.call_args.kwargs["json"],
            {"tool": "read", "params": {"url": "https://everyinfra.com/en/docs"}},
        )

        tk.read_webpage(url="https://everyinfra.com/en/docs", mode="crawl", num=5, instructions="pricing")
        self.assertEqual(
            mock_req.call_args.kwargs["json"],
            {"tool": "crawl", "params": {"url": "https://everyinfra.com/en/docs", "num": 5, "instructions": "pricing"}},
        )

        with self.assertRaises(ValueError):
            tk.read_webpage(url="https://example.com", mode="invalid")

    @patch("time.sleep", return_value=None)
    @patch("requests.request")
    def test_fetch_platform_data_flat_params_retry_and_poll(self, mock_req, _mock_sleep):
        mock_req.side_effect = [
            _mock_response(503, {"detail": "transient"}),
            _mock_response(202, {"job_id": "job_abc", "status": "queued"}),
            _mock_response(200, {"job_id": "job_abc", "status": "succeeded", "data": [{"title": "Note 1"}]}),
        ]
        tk = EveryInfraTools(api_key="ei_test_key", poll_interval=0.01)
        out = tk.fetch_platform_data(platform="xiaohongshu", action="search", keyword="camping", limit=10)
        parsed = json.loads(out)
        self.assertEqual(parsed["status"], "succeeded")
        self.assertEqual(mock_req.call_count, 3)
        first_call = mock_req.call_args_list[0].kwargs
        self.assertEqual(
            first_call["json"],
            {"platform": "xiaohongshu", "action": "search", "params": {"keyword": "camping", "limit": 10}},
        )
        self.assertIn("Idempotency-Key", first_call["headers"])

    @patch("requests.request")
    def test_extract_video_transcript_vertical_mapping(self, mock_req):
        self.assertEqual(len(TRANSCRIPT_PLATFORM_ACTIONS), 9)
        mock_req.return_value = _mock_response(200, {"data": {"transcript": "hello world"}})
        tk = EveryInfraTools(api_key="ei_test_key")

        out = tk.extract_video_transcript(platform="bilibili", url="https://www.bilibili.com/video/BV1xx")
        self.assertIn("hello world", out)
        self.assertEqual(
            mock_req.call_args.kwargs["json"],
            {"platform": "bilibili", "action": "subtitles", "params": {"url": "https://www.bilibili.com/video/BV1xx"}},
        )

        with self.assertRaises(ValueError):
            tk.extract_video_transcript(platform="unsupported", url="https://example.com")


if __name__ == "__main__":
    unittest.main()
