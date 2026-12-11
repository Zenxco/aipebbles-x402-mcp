"""MCP server: pay-per-call web scraping, transcription, PDF extraction and OCR over x402.

Runs on YOUR machine (stdio). Calls the paid HTTP APIs at scrape.aipebbles.com and
media.aipebbles.com and pays each call in USDC on Base with x402, signed by the wallet
key in YOUR environment (X402_PRIVATE_KEY). The key never leaves this process: only a
signed authorization for the exact price, to the exact payee, is sent.

Environment:
  X402_PRIVATE_KEY      0x... key of a wallet holding a little USDC on Base (use a dedicated
                        low-balance wallet). Without it the tools only report prices.
  X402_MAX_USD_PER_CALL refuse any single payment above this (default 0.05)
  X402_SCRAPE_URL       default https://scrape.aipebbles.com
  X402_MEDIA_URL        default https://media.aipebbles.com
"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path

import httpx
from mcp.server.mcpserver import MCPServer

SCRAPE = os.environ.get("X402_SCRAPE_URL", "https://scrape.aipebbles.com").rstrip("/")
MEDIA = os.environ.get("X402_MEDIA_URL", "https://media.aipebbles.com").rstrip("/")
MAX_USD = float(os.environ.get("X402_MAX_USD_PER_CALL", "0.05"))
MAX_UPLOAD = 25 * 1024 * 1024
TIMEOUT = httpx.Timeout(120, connect=15)

mcp = MCPServer(
    name="aipebbles-x402",
    instructions=("Paid tools (USDC on Base via x402, charged only on success): web_to_markdown $0.005/page, "
                  "transcribe_audio $0.02/file (<=15 min), pdf_to_markdown $0.01/PDF (<=50 pages, scans OCR'd), "
                  "ocr_image $0.003/image. Inputs are public URLs or local file paths (max 25 MB)."),
    website_url="https://media.aipebbles.com",
)

_client: httpx.AsyncClient | None = None


def paying_client() -> httpx.AsyncClient | None:
    """httpx client that answers 402s with a payment, capped at X402_MAX_USD_PER_CALL."""
    global _client
    key = os.environ.get("X402_PRIVATE_KEY", "").strip()
    if not key:
        return None
    if _client is None:
        from eth_account import Account
        from x402 import x402Client
        from x402.client_base import max_amount, prefer_network
        from x402.http.clients import wrapHttpxWithPayment
        from x402.mechanisms.evm.exact import register_exact_evm_client
        from x402.mechanisms.evm.signers import EthAccountSigner

        x = x402Client()
        register_exact_evm_client(x, EthAccountSigner(Account.from_key(key)), networks="eip155:8453")
        x.register_policy(prefer_network("eip155:8453"))
        x.register_policy(max_amount(int(MAX_USD * 1_000_000)))  # USDC has 6 decimals
        _client = wrapHttpxWithPayment(x, timeout=TIMEOUT)
    return _client


def price_of(resp: httpx.Response) -> str:
    try:
        pr = json.loads(base64.b64decode(resp.headers["payment-required"]))
        a = pr["accepts"][0]
        return f"${int(a['amount']) / 1_000_000:g} USDC on {a['network']}"
    except Exception:
        return "unknown price"


async def call(method: str, url: str, **kw) -> dict | str:
    client = paying_client()
    if client is None:
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            r = await c.request(method, url, **kw)
        if r.status_code == 402:
            return {"error": "payment needed but X402_PRIVATE_KEY is not set in the MCP server's environment",
                    "price": price_of(r), "endpoint": url}
    else:
        try:
            r = await client.request(method, url, **kw)
        except Exception as e:  # e.g. price above the cap, no USDC, signing error
            return {"error": f"payment failed: {type(e).__name__}: {e}"}
    if r.status_code == 402:
        return {"error": f"payment not accepted (cap ${MAX_USD} per call?)", "price": price_of(r)}
    ctype = r.headers.get("content-type", "")
    body = r.json() if "json" in ctype else r.text
    if r.status_code != 200:
        return {"error": body.get("error") if isinstance(body, dict) else str(body)[:500],
                "status": r.status_code, "charged": False}
    return body


def file_args(source: str, opts: dict) -> dict:
    """A local path becomes a multipart upload; anything else is sent as a URL."""
    p = Path(source).expanduser()
    if not source.startswith(("http://", "https://")) and p.is_file():
        if p.stat().st_size > MAX_UPLOAD:
            raise ValueError("file is larger than 25 MB")
        data = {k: str(v).lower() if isinstance(v, bool) else str(v) for k, v in opts.items() if v not in (None, "")}
        return {"files": {"file": (p.name, p.read_bytes())}, "data": data}
    return {"json": {"url": source, **{k: v for k, v in opts.items() if v not in (None, "")}}}


@mcp.tool(description="Fetch a public web page in a real browser (JS rendered) and return clean Markdown. "
                      "mode='article' = main text, 'full' = whole page. Costs $0.005 per page.")
async def web_to_markdown(url: str, mode: str = "article") -> dict | str:
    return await call("POST", f"{SCRAPE}/scrape", json={"url": url, "mode": mode})


@mcp.tool(description="Transcribe speech in an audio/video file (public URL or local path, <=15 min, <=25 MB) "
                      "with Whisper large-v3-turbo. Returns text, timestamped segments and SRT. "
                      "task='translate' gives English. Costs $0.02 per file.")
async def transcribe_audio(source: str, language: str = "", task: str = "transcribe",
                           word_timestamps: bool = False) -> dict | str:
    try:
        kw = file_args(source, {"language": language, "task": task, "word_timestamps": word_timestamps})
    except ValueError as e:
        return {"error": str(e)}
    return await call("POST", f"{MEDIA}/transcribe", **kw)


@mcp.tool(description="Convert a PDF (public URL or local path, <=50 pages, <=25 MB) to Markdown plus per-page text. "
                      "Scanned pages are OCR'd. ocr='auto'|'always'|'never'. Costs $0.01 per PDF.")
async def pdf_to_markdown(source: str, ocr: str = "auto") -> dict | str:
    try:
        kw = file_args(source, {"ocr": ocr})
    except ValueError as e:
        return {"error": str(e)}
    return await call("POST", f"{MEDIA}/pdf", **kw)


@mcp.tool(description="Read the text in an image (public URL or local path): screenshots, receipts, photos of "
                      "documents. Returns text plus lines with boxes and confidence. Costs $0.003 per image.")
async def ocr_image(source: str) -> dict | str:
    try:
        kw = file_args(source, {})
    except ValueError as e:
        return {"error": str(e)}
    return await call("POST", f"{MEDIA}/ocr", **kw)


def main() -> None:
    mcp.run("stdio")


if __name__ == "__main__":
    main()
