"""Offline unit tests for scripts/ab_mcp_eval.py (no network, no real MCP server)."""

from __future__ import annotations

import json
import unittest
import urllib.error
from unittest import mock

from scripts import ab_mcp_eval as m


class _FakeClient:
    def __init__(self) -> None:
        self.closed = False
        self.calls: list[tuple[str, dict]] = []

    def list_tools(self) -> list[dict]:
        return [
            {
                "name": "rbb_candidates",
                "description": "Search repos",
                "inputSchema": {"type": "object", "properties": {"need": {"type": "string"}}},
            },
            {
                "name": "rbb_pack",
                "description": "Pack host",
                "inputSchema": {"type": "object", "properties": {"host": {"type": "string"}}},
            },
        ]

    def call_tool(self, name: str, arguments: dict):
        self.calls.append((name, arguments))
        return '{"candidates": [{"repo": "owner/tool"}], "search_complete": True}', {
            "candidates": [{"repo": "owner/tool"}],
            "search_complete": True,
        }

    def close(self) -> None:
        self.closed = True


class TestAbMcpEval(unittest.TestCase):
    def test_normalize_base_url(self):
        self.assertEqual(m.normalize_base_url("https://example.com/coding/"), "https://example.com/coding/v1")
        self.assertEqual(m.normalize_base_url("https://example.com/coding/v1/"), "https://example.com/coding/v1")
        self.assertEqual(m.normalize_base_url("https://example.com/v1"), "https://example.com/v1")

    def test_openai_tools_filter_and_schema(self):
        tools = _FakeClient().list_tools()
        spec = m.openai_tools_from_mcp(tools, ["rbb_candidates"])
        self.assertEqual(len(spec), 1)
        self.assertEqual(spec[0]["type"], "function")
        self.assertEqual(spec[0]["function"]["name"], "rbb_candidates")
        self.assertIn("need", spec[0]["function"]["parameters"]["properties"])
        self.assertEqual(len(m.openai_tools_from_mcp(tools, [])), 2)

    def test_system_prompts_give_identical_mcp_tools_note_to_all_arms(self):
        prompts = m.build_system_prompts(["rbb_candidates"], True)
        self.assertEqual(set(prompts), {"baseline", "hint", "quick", "skill"})
        for text in prompts.values():
            self.assertIn("Live MCP server 'reuse-before-build'", text)
            self.assertIn("rbb_candidates", text)
        self.assertNotIn("Below are the installed skill rules", prompts["baseline"])
        self.assertIn("Below are the installed skill rules", prompts["skill"])

    def test_post_chat_completions_retries_429_and_fails_fast_on_400(self):
        err_429 = urllib.error.HTTPError("u", 429, "Too Many", hdrs=None, fp=None)
        ok_resp = mock.MagicMock()
        ok_resp.__enter__.return_value.read.return_value = json.dumps({"ok": True}).encode()
        with (
            mock.patch("urllib.request.urlopen", side_effect=[err_429, ok_resp]),
            mock.patch("time.sleep"),
        ):
            data, retries = m.post_chat_completions("https://api.test/v1", "k", {"model": "m"})
            self.assertEqual(data, {"ok": True})
            self.assertEqual(retries, 1)

        err_400 = urllib.error.HTTPError("u", 400, "Bad Request", hdrs=None, fp=mock.MagicMock())
        err_400.read = mock.MagicMock(return_value=b'{"error":"bad param"}')
        with mock.patch("urllib.request.urlopen", side_effect=err_400) as u:
            with self.assertRaisesRegex(RuntimeError, "HTTP 400"):
                m.post_chat_completions("https://api.test/v1", "k", {"model": "m"})
            self.assertEqual(u.call_count, 1)

    def test_tool_loop_sends_mcp_results_and_stops_at_max_turns(self):
        fake_client = _FakeClient()
        first = {
            "choices": [
                {
                    "finish_reason": "tool_calls",
                    "message": {
                        "content": "",
                        "reasoning_content": "think",
                        "tool_calls": [
                            {"id": "tc1", "type": "function", "function": {"name": "rbb_candidates", "arguments": '{"need": "csv sqlite"}'}}
                        ],
                    },
                }
            ],
            "usage": {"prompt_tokens": 100, "completion_tokens": 20},
        }
        second = {
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {"content": "推荐 owner/tool\n```python\nprint(1)\n```"},
                }
            ],
            "usage": {"prompt_tokens": 250, "completion_tokens": 60},
        }
        sent_payloads: list[dict] = []

        def fake_post(_url, _key, payload):
            sent_payloads.append(payload)
            return (first, 0) if len(sent_payloads) == 1 else (second, 0)

        with (
            mock.patch.object(m, "_get_thread_client", return_value=fake_client),
            mock.patch.object(m, "post_chat_completions", side_effect=fake_post),
        ):
            raw = m.call_openai_mcp(
                model="big-model",
                base_url="https://api.test/v1",
                api_key="k",
                gh_token="",
                system_prompt="sys",
                user_prompt="user",
                mcp_tools_spec=[{"type": "function", "function": {"name": "rbb_candidates"}}],
                allow_tools=["rbb_candidates"],
                temperature=1.0,
                max_tokens=1024,
                max_tool_turns=2,
            )

        self.assertEqual(raw["content"], "推荐 owner/tool\n```python\nprint(1)\n```")
        self.assertEqual(raw["done_reason"], "stop")
        self.assertEqual(raw["prompt_tokens"], 350)
        self.assertEqual(raw["completion_tokens"], 80)
        self.assertEqual(raw["tool_calls"][0]["returned_repos"], ["owner/tool"])
        self.assertEqual(fake_client.calls, [("rbb_candidates", {"need": "csv sqlite"})])
        second_msgs = sent_payloads[1]["messages"]
        tool_msgs = [msg for msg in second_msgs if msg.get("role") == "tool"]
        self.assertEqual(len(tool_msgs), 1)
        self.assertEqual(tool_msgs[0]["tool_call_id"], "tc1")
        self.assertIn("owner/tool", tool_msgs[0]["content"])
        self.assertIn("tools", sent_payloads[1])

        # With max_tool_turns=1, the second call must NOT carry tools and must stop even if model wants tools.
        sent_payloads.clear()

        def always_tool(_url, _key, payload):
            sent_payloads.append(payload)
            return first, 0

        with (
            mock.patch.object(m, "_get_thread_client", return_value=fake_client),
            mock.patch.object(m, "post_chat_completions", side_effect=always_tool),
        ):
            raw2 = m.call_openai_mcp(
                model="big-model",
                base_url="https://api.test/v1",
                api_key="k",
                gh_token="",
                system_prompt="sys",
                user_prompt="user",
                mcp_tools_spec=[{"type": "function", "function": {"name": "rbb_candidates"}}],
                allow_tools=["rbb_candidates"],
                temperature=1.0,
                max_tokens=1024,
                max_tool_turns=1,
            )
        self.assertNotIn("tools", sent_payloads[1])
        self.assertEqual(raw2["done_reason"], "tool_calls")
        self.assertEqual(raw2["tool_calls"][0]["name"], "rbb_candidates")


if __name__ == "__main__":
    unittest.main()
