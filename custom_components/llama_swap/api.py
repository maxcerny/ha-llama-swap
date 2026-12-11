"""Small async client for the llama-swap HTTP API."""

from __future__ import annotations

from collections.abc import AsyncIterator
import json
from typing import Any
from urllib.parse import quote

import aiohttp

# Loading a large model or switching profile can take minutes.
LOAD_TIMEOUT = 600


class LlamaSwapError(Exception):
    """llama-swap could not be reached or answered with an error."""


class LlamaSwapAuthError(LlamaSwapError):
    """llama-swap rejected the API key."""


class LlamaSwapClient:
    """Talks to one llama-swap server."""

    def __init__(
        self, session: aiohttp.ClientSession, url: str, api_key: str | None = None
    ) -> None:
        self._session = session
        self.url = url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}

    async def _request(self, method: str, path: str) -> aiohttp.ClientResponse:
        try:
            resp = await self._session.request(
                method,
                f"{self.url}{path}",
                headers=self._headers,
                timeout=aiohttp.ClientTimeout(total=60),
            )
        except (aiohttp.ClientError, TimeoutError) as err:
            raise LlamaSwapError(f"{method} {path} failed: {err}") from err
        if resp.status in (401, 403):
            resp.release()
            raise LlamaSwapAuthError(f"{method} {path}: HTTP {resp.status}")
        if resp.status >= 400:
            text = await resp.text()
            raise LlamaSwapError(f"{method} {path}: HTTP {resp.status} {text[:200]}")
        return resp

    async def _json(self, method: str, path: str) -> Any:
        resp = await self._request(method, path)
        async with resp:
            return await resp.json(content_type=None)

    async def _text(self, method: str, path: str) -> str:
        resp = await self._request(method, path)
        async with resp:
            return await resp.text()

    async def version(self) -> dict[str, Any]:
        """Return {"version", "commit", "build_date"}."""
        return await self._json("GET", "/api/version")

    async def running(self) -> list[dict[str, Any]]:
        """Return the local processes that are not stopped."""
        return (await self._json("GET", "/running")).get("running", [])

    async def stats(self) -> dict[str, Any]:
        """Return request, token and speed statistics."""
        return await self._json("GET", "/api/metrics/stats")

    async def metrics(self) -> dict[str, float]:
        """Return the unlabelled and load-average Prometheus metrics."""
        return parse_prometheus(await self._text("GET", "/metrics"))

    async def pause(self) -> bool:
        """Pause inference (unloads every model). Returns the paused state."""
        return bool((await self._json("POST", "/api/models/pause"))["paused"])

    async def resume(self) -> bool:
        """Resume inference. Returns the paused state."""
        return bool((await self._json("POST", "/api/models/resume"))["paused"])

    async def unload_all(self) -> None:
        """Stop every running model."""
        await self._text("POST", "/api/models/unload")

    async def unload_model(self, model_id: str) -> None:
        """Stop one model."""
        await self._text("POST", f"/api/models/unload/{quote(model_id, safe='/:')}")

    async def load_model(self, model_id: str) -> None:
        """Load one model, as the web UI's Load button does.

        Returns once llama-swap has started it, which can take minutes.
        """
        path = f"/upstream/{quote(model_id, safe='/:')}/"
        try:
            resp = await self._session.get(
                f"{self.url}{path}",
                headers=self._headers,
                timeout=aiohttp.ClientTimeout(total=LOAD_TIMEOUT),
            )
        except (aiohttp.ClientError, TimeoutError) as err:
            raise LlamaSwapError(f"loading {model_id} failed: {err}") from err
        async with resp:
            if resp.status in (401, 403):
                raise LlamaSwapAuthError(f"loading {model_id}: HTTP {resp.status}")
            if resp.status >= 400:
                text = await resp.text()
                raise LlamaSwapError(f"loading {model_id}: HTTP {resp.status} {text[:200]}")

    async def profiles(self) -> dict[str, Any]:
        """Return {"active": name | None, "profiles": [...]}."""
        return await self._json("GET", "/api/profiles")

    async def set_profile(self, name: str | None) -> str | None:
        """Switch the active profile. Returns the new active profile."""
        try:
            resp = await self._session.put(
                f"{self.url}/api/profiles/active",
                headers=self._headers,
                json={"name": name},
                timeout=aiohttp.ClientTimeout(total=LOAD_TIMEOUT),
            )
        except (aiohttp.ClientError, TimeoutError) as err:
            raise LlamaSwapError(f"switching profile failed: {err}") from err
        async with resp:
            if resp.status >= 400:
                text = await resp.text()
                raise LlamaSwapError(f"switching profile: HTTP {resp.status} {text[:200]}")
            return (await resp.json(content_type=None)).get("active")

    async def events(self) -> AsyncIterator[tuple[str, Any]]:
        """Yield (type, data) from the server-sent event stream until it ends."""
        try:
            resp = await self._session.get(
                f"{self.url}/api/events",
                headers=self._headers,
                timeout=aiohttp.ClientTimeout(total=None, sock_connect=10),
            )
        except (aiohttp.ClientError, TimeoutError) as err:
            raise LlamaSwapError(f"event stream failed: {err}") from err
        if resp.status in (401, 403):
            resp.release()
            raise LlamaSwapAuthError(f"event stream: HTTP {resp.status}")
        if resp.status >= 400:
            resp.release()
            raise LlamaSwapError(f"event stream: HTTP {resp.status}")
        async with resp:
            try:
                async for raw in resp.content:
                    line = raw.decode("utf-8", "replace").strip()
                    if not line.startswith("data:"):
                        continue
                    try:
                        msg = json.loads(line[5:])
                        data = msg.get("data")
                        if isinstance(data, str):
                            data = json.loads(data)
                    except ValueError:
                        continue
                    yield msg.get("type", ""), data
            except (aiohttp.ClientError, TimeoutError) as err:
                raise LlamaSwapError(f"event stream dropped: {err}") from err


def parse_prometheus(text: str) -> dict[str, float]:
    """Keep the metrics with no labels, plus load averages keyed by period.

    Per-core CPU and per-interface network series are left out.
    """
    out: dict[str, float] = {}
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        try:
            name, value = line.rsplit(" ", 1)
            number = float(value)
        except ValueError:
            continue
        if "{" not in name:
            out[name] = number
        elif name.startswith("llamaswap_load_average{"):
            # e.g. llamaswap_load_average{period="1m"}
            label = name[name.index("{") + 1 : name.rindex("}")]
            _, _, period = label.partition("=")
            out[f"llamaswap_load_average_{period.strip('\"')}"] = number
    return out
