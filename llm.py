"""
LLM 客户端模块
支持 OpenAI 兼容 API（OpenAI / Anthropic / OpenRouter / DeepSeek / Groq / Ollama / SiliconFlow 等）
"""

import json
import time
from typing import Optional, Generator
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

from config import load_config, Config


class LLMClient:
    """统一的 LLM 客户端，支持所有 OpenAI 兼容 API"""

    def __init__(self, config: Optional[Config] = None):
        self.config = config or load_config()

    def _build_messages(self, system_prompt: str, history: list, user_message: str) -> list:
        """构建消息列表"""
        messages = [{"role": "system", "content": system_prompt}]
        messages.extend(history[-self.config.preferences.max_history * 2:])
        messages.append({"role": "user", "content": user_message})
        return messages

    def _build_body(self, messages: list, stream: bool = True, tools: Optional[list] = None) -> dict:
        """构建请求体"""
        m = self.config.model
        body = {
            "model": m.model,
            "messages": messages,
            "temperature": m.temperature,
            "max_tokens": m.max_tokens,
            "top_p": m.top_p,
            "stream": stream,
        }
        if stream:
            body["stream_options"] = {"include_usage": True}
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"
        return body

    def _make_request(self, body: dict) -> dict:
        """发送非流式请求"""
        m = self.config.model
        url = f"{m.api_base.rstrip('/')}/chat/completions"
        data = json.dumps(body).encode("utf-8")

        req = Request(url, data=data, method="POST")
        req.add_header("Content-Type", "application/json")
        req.add_header("Authorization", f"Bearer {m.api_key}")

        try:
            with urlopen(req, timeout=120) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except HTTPError as e:
            error_body = e.read().decode("utf-8") if e.fp else ""
            raise RuntimeError(f"API 请求失败 [{e.code}]: {error_body}")
        except URLError as e:
            raise RuntimeError(f"网络错误: {e.reason}")

    def chat(self, user_message: str, history: list, tools: Optional[list] = None) -> dict:
        """非流式对话"""
        messages = self._build_messages(self.config.model.system_prompt, history, user_message)
        body = self._build_body(messages, stream=False, tools=tools)
        return self._make_request(body)

    def chat_stream(self, user_message: str, history: list, tools: Optional[list] = None) -> Generator[dict, None, None]:
        """流式对话，逐块返回 delta"""
        m = self.config.model
        messages = self._build_messages(m.system_prompt, history, user_message)
        body = self._build_body(messages, stream=True, tools=tools)

        url = f"{m.api_base.rstrip('/')}/chat/completions"
        data = json.dumps(body).encode("utf-8")

        req = Request(url, data=data, method="POST")
        req.add_header("Content-Type", "application/json")
        req.add_header("Authorization", f"Bearer {m.api_key}")
        req.add_header("Accept", "text/event-stream")

        try:
            with urlopen(req, timeout=300) as resp:
                buffer = b""
                for chunk in iter(lambda: resp.read(4096), b""):
                    if not chunk:
                        break
                    buffer += chunk
                    # 按行解析 SSE
                    lines = buffer.split(b"\n")
                    buffer = lines.pop()  # 保留未完成的行
                    for line in lines:
                        line = line.decode("utf-8").strip()
                        if line.startswith("data: "):
                            data_str = line[6:]
                            if data_str == "[DONE]":
                                return
                            try:
                                obj = json.loads(data_str)
                                yield obj
                            except json.JSONDecodeError:
                                continue
        except HTTPError as e:
            error_body = e.read().decode("utf-8") if e.fp else ""
            raise RuntimeError(f"API 请求失败 [{e.code}]: {error_body}")
        except URLError as e:
            raise RuntimeError(f"网络错误: {e.reason}")

    def test_connection(self) -> tuple[bool, str]:
        """测试 API 连接"""
        m = self.config.model
        if not m.api_key:
            return False, "未设置 API 密钥，请使用 /api-key 设置"

        url = f"{m.api_base.rstrip('/')}/chat/completions"
        body = json.dumps({
            "model": m.model,
            "messages": [{"role": "user", "content": "ping"}],
            "max_tokens": 5,
        }).encode("utf-8")

        req = Request(url, data=body, method="POST")
        req.add_header("Content-Type", "application/json")
        req.add_header("Authorization", f"Bearer {m.api_key}")

        try:
            start = time.time()
            with urlopen(req, timeout=15) as resp:
                resp.read()
            elapsed = (time.time() - start) * 1000
            return True, f"连接成功 ({elapsed:.0f}ms)"
        except HTTPError as e:
            error_body = e.read().decode("utf-8") if e.fp else str(e)
            return False, f"API 错误 [{e.code}]: {error_body[:200]}"
        except URLError as e:
            return False, f"网络错误: {e.reason}"
        except Exception as e:
            return False, f"连接失败: {str(e)[:200]}"