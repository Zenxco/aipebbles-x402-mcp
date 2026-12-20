"""MCP server: pay-per-call web scraping, browser rendering, audio, PDF and image tools over x402.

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
from mcp.server.mcpserver import Image, MCPServer
from mcp.types import BlobResourceContents, EmbeddedResource, TextContent

SCRAPE = os.environ.get("X402_SCRAPE_URL", "https://scrape.aipebbles.com").rstrip("/")
MEDIA = os.environ.get("X402_MEDIA_URL", "https://media.aipebbles.com").rstrip("/")
MAX_USD = float(os.environ.get("X402_MAX_USD_PER_CALL", "0.05"))
MAX_UPLOAD = 25 * 1024 * 1024
TIMEOUT = httpx.Timeout(120, connect=15)

mcp = MCPServer(
    name="aipebbles-x402",
    instructions=(
        "Paid tools (USDC on Base via x402, charged only on success): "
        "web_to_markdown $0.005/page, screenshot_page $0.005/PNG, render_pdf $0.01/PDF, "
        "page_metadata $0.002/page, transcribe_audio $0.02/file (<=15 min), "
        "pdf_to_markdown $0.01/PDF (<=50 pages, scans OCR'd), pdf_tables $0.01/PDF (<=50 pages), "
        "ocr_image $0.003/image, convert_image $0.002/image (png/jpeg/webp), read_qr $0.002/image. "
        "Media inputs accept public URLs or local file paths (max 25 MB). Binary tools return native "
        "MCP image/PDF content or save to optional output_path."
    ),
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


async def _request(method: str, url: str, **kw) -> httpx.Response | dict:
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
    if r.status_code != 200:
        ctype = r.headers.get("content-type", "")
        try:
            body = r.json() if "json" in ctype else r.text
        except Exception:
            body = r.text
        return {"error": body.get("error") if isinstance(body, dict) else str(body)[:500],
                "status": r.status_code, "charged": False}
    return r


async def call(method: str, url: str, **kw) -> dict | str:
    r = await _request(method, url, **kw)
    if isinstance(r, dict):
        return r
    ctype = r.headers.get("content-type", "")
    return r.json() if "json" in ctype else r.text


async def call_binary(method: str, url: str, **kw) -> tuple[bytes, str] | dict:
    r = await _request(method, url, **kw)
    if isinstance(r, dict):
        return r
    ctype = r.headers.get("content-type", "application/octet-stream").split(";")[0].strip().lower()
    return r.content, ctype


def _save_binary(output_path: str, raw: bytes, ctype: str) -> dict:
    p = Path(output_path).expanduser()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(raw)
    except OSError as e:
        return {"error": f"could not save file to {p}: {e}"}
    return {"saved_to": str(p), "content_type": ctype, "bytes": len(raw)}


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
    if mode not in ("article", "full"):
        return {"error": "mode must be 'article' or 'full'"}
    return await call("POST", f"{SCRAPE}/scrape", json={"url": url, "mode": mode})


@mcp.tool(description="Capture a PNG screenshot of a public web page in a real browser (JS rendered). "
                      "width 320-3840 (default 1280), height 240-2160 (default 720), full_page=True for full scroll. "
                      "Optionally save to output_path instead of returning inline image. Costs $0.005 per screenshot.")
async def screenshot_page(url: str, full_page: bool = False, width: int = 1280, height: int = 720,
                          output_path: str = "") -> Image | dict:
    if not (320 <= width <= 3840):
        return {"error": "width must be between 320 and 3840"}
    if not (240 <= height <= 2160):
        return {"error": "height must be between 240 and 2160"}
    res = await call_binary(
        "POST", f"{SCRAPE}/screenshot",
        json={"url": url, "full_page": full_page, "width": width, "height": height},
    )
    if isinstance(res, dict):
        return res
    raw, ctype = res
    if output_path:
        return _save_binary(output_path, raw, ctype)
    return Image(data=raw, format="png")


@mcp.tool(description="Render a public web page to a printable A4 PDF in a real browser (JS rendered). "
                      "Returns an embedded application/pdf resource, or saves to output_path if given. "
                      "Costs $0.01 per PDF.")
async def render_pdf(url: str, output_path: str = "") -> list[TextContent | EmbeddedResource] | dict:
    res = await call_binary("POST", f"{SCRAPE}/render-pdf", json={"url": url})
    if isinstance(res, dict):
        return res
    raw, ctype = res
    if output_path:
        return _save_binary(output_path, raw, ctype)
    return [
        TextContent(type="text", text=f"Rendered PDF ({len(raw)} bytes) for {url}"),
        EmbeddedResource(
            type="resource",
            resource=BlobResourceContents(
                uri="file:///rendered.pdf",
                mime_type=ctype or "application/pdf",
                blob=base64.b64encode(raw).decode("ascii"),
            ),
        ),
    ]


@mcp.tool(description="Extract structured metadata (title, description, canonical, Open Graph, Twitter Card, "
                      "favicon, HTTP status) from a public web page. Costs $0.002 per page.")
async def page_metadata(url: str) -> dict | str:
    return await call("POST", f"{SCRAPE}/metadata", json={"url": url})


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


@mcp.tool(description="Extract structured tables (headers, rows, page numbers, bounding boxes) from a PDF "
                      "(public URL or local path, <=50 pages, <=25 MB) as JSON. "
                      "strategy='lines'|'lines_strict'|'text'. Costs $0.01 per PDF.")
async def pdf_tables(source: str, strategy: str = "lines") -> dict | str:
    if strategy not in ("lines", "lines_strict", "text"):
        return {"error": "strategy must be 'lines', 'lines_strict', or 'text'"}
    try:
        kw = file_args(source, {"strategy": strategy})
    except ValueError as e:
        return {"error": str(e)}
    return await call("POST", f"{MEDIA}/pdf-tables", **kw)


@mcp.tool(description="Read the text in an image (public URL or local path): screenshots, receipts, photos of "
                      "documents. Returns text plus lines with boxes and confidence. Costs $0.003 per image.")
async def ocr_image(source: str) -> dict | str:
    try:
        kw = file_args(source, {})
    except ValueError as e:
        return {"error": str(e)}
    return await call("POST", f"{MEDIA}/ocr", **kw)


@mcp.tool(description="Convert an image (public URL or local path, <=40 MP, <=25 MB) to png, jpeg, or webp "
                      "with optional quality (1-100 for jpeg/webp). Returns inline image or saves to output_path. "
                      "Costs $0.002 per image.")
async def convert_image(source: str, format: str = "png", quality: int = 85,
                        output_path: str = "") -> Image | dict:
    fmt = format.strip().lower()
    if fmt == "jpg":
        fmt = "jpeg"
    if fmt not in ("png", "jpeg", "webp"):
        return {"error": "format must be 'png', 'jpeg', or 'webp'"}
    if not (1 <= quality <= 100):
        return {"error": "quality must be between 1 and 100"}
    try:
        kw = file_args(source, {"format": fmt, "quality": quality})
    except ValueError as e:
        return {"error": str(e)}
    res = await call_binary("POST", f"{MEDIA}/image-convert", **kw)
    if isinstance(res, dict):
        return res
    raw, ctype = res
    if output_path:
        return _save_binary(output_path, raw, ctype)
    subtype = ctype.split("/", 1)[1] if "/" in ctype else fmt
    return Image(data=raw, format=subtype)


@mcp.tool(description="Decode one or more QR codes from an image (public URL or local path, <=40 MP, <=25 MB). "
                      "Returns JSON with count, decoded strings and corner bounding boxes. Costs $0.002 per image.")
async def read_qr(source: str) -> dict | str:
    try:
        kw = file_args(source, {})
    except ValueError as e:
        return {"error": str(e)}
    return await call("POST", f"{MEDIA}/qr-read", **kw)


def main() -> None:
    mcp.run("stdio")


if __name__ == "__main__":
    main()
