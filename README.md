# aipebbles x402 tools: web, browser, speech, PDF and image tools for AI agents, pay per call

Ten paid tools any AI agent can use **without an account or API key**. Each call is paid
in USDC on Base with [x402](https://x402.org) (HTTP 402 "Payment Required"), and **only
successful calls are charged**. Use them as plain HTTP endpoints or through the MCP server in
this repo (Claude Desktop, Claude Code, Cursor and other MCP clients).

| MCP Tool | Endpoint | Price | Output | Limits |
|---|---|---|---|---|
| `web_to_markdown` | `POST https://scrape.aipebbles.com/scrape` | $0.005 / page | JSON (`markdown`) | public pages, robots.txt respected |
| `screenshot_page` | `POST https://scrape.aipebbles.com/screenshot` | $0.005 / PNG | Binary `image/png` | 320–3840 × 240–2160, public pages |
| `render_pdf` | `POST https://scrape.aipebbles.com/render-pdf` | $0.01 / PDF | Binary `application/pdf` | A4 printable PDF, public pages |
| `page_metadata` | `POST https://scrape.aipebbles.com/metadata` | $0.002 / page | JSON (title, OG, Twitter, favicon) | public pages, robots.txt respected |
| `transcribe_audio` | `POST https://media.aipebbles.com/transcribe` | $0.02 / file | JSON (`text`, `segments`, `srt`) | 15 min, 25 MB (Whisper large-v3-turbo GPU) |
| `pdf_to_markdown` | `POST https://media.aipebbles.com/pdf` | $0.01 / PDF | JSON (`markdown`, `page_texts`) | 50 pages, 25 MB (scans OCR'd) |
| `pdf_tables` | `POST https://media.aipebbles.com/pdf-tables` | $0.01 / PDF | JSON (`tables[]` rows/headers/boxes) | 50 pages, 25 MB |
| `ocr_image` | `POST https://media.aipebbles.com/ocr` | $0.003 / image | JSON (`text`, `lines[]` + boxes) | 40 MP, 25 MB |
| `convert_image` | `POST https://media.aipebbles.com/image-convert` | $0.002 / image | Binary `image/png`, `jpeg`, or `webp` | 40 MP, 25 MB, quality 1–100 |
| `read_qr` | `POST https://media.aipebbles.com/qr-read` | $0.002 / image | JSON (`count`, `codes[]` + boxes) | 40 MP, 25 MB |

Machine-readable discovery on both hosts:
- Scrape/browser: [`/openapi.json`](https://scrape.aipebbles.com/openapi.json), [`/.well-known/x402`](https://scrape.aipebbles.com/.well-known/x402), [`/llms.txt`](https://scrape.aipebbles.com/llms.txt)
- Media/document: [`/openapi.json`](https://media.aipebbles.com/openapi.json), [`/.well-known/x402`](https://media.aipebbles.com/.well-known/x402), [`/llms.txt`](https://media.aipebbles.com/llms.txt)

An unpaid request returns `402` with the exact price in the `PAYMENT-REQUIRED` header and a JSON
body holding the input schema, an example request, and (for JSON routes) an example output.

## Use it over plain HTTP

```bash
# See the price offer (no payment):
curl -i -X POST https://media.aipebbles.com/transcribe \
  -H 'content-type: application/json' -d '{"url": "https://example.com/talk.mp3"}'
```

Send a public file URL as JSON (`{"url": "..."}` plus options), upload the file as multipart
field `file`, or use `GET /transcribe?url=...`. Any x402 client pays automatically, for example in Python:

```python
from eth_account import Account
from x402 import x402Client
from x402.http.clients import wrapHttpxWithPayment
from x402.mechanisms.evm.exact import register_exact_evm_client
from x402.mechanisms.evm.signers import EthAccountSigner

client = x402Client()
register_exact_evm_client(client, EthAccountSigner(Account.from_key(MY_KEY)), networks="eip155:8453")
async with wrapHttpxWithPayment(client, timeout=120) as http:
    r = await http.post("https://media.aipebbles.com/pdf", json={"url": "https://example.com/paper.pdf"})
    print(r.json()["markdown"])
```

## Use it from an MCP client

Install the package (or run it directly with `uvx`):

```bash
pip install git+https://github.com/Zenxco/aipebbles-x402-mcp
# or without installing:
uvx --from git+https://github.com/Zenxco/aipebbles-x402-mcp aipebbles-x402-mcp
```

### Claude Desktop

Add to your Claude Desktop config file:
- **macOS:** `~/Library/Application Support/Claude/claude_desktop_config.json`
- **Windows:** `%APPDATA%\Claude\claude_desktop_config.json`
- **Linux:** `~/.config/Claude/claude_desktop_config.json`

```json
{
  "mcpServers": {
    "aipebbles-x402": {
      "command": "aipebbles-x402-mcp",
      "env": {
        "X402_PRIVATE_KEY": "0x...",
        "X402_MAX_USD_PER_CALL": "0.05"
      }
    }
  }
}
```

### Claude Code

Register the server with `claude mcp add`:

```bash
claude mcp add aipebbles-x402 \
  -e X402_PRIVATE_KEY=0x... \
  -e X402_MAX_USD_PER_CALL=0.05 \
  -- aipebbles-x402-mcp
```

(If you prefer `uvx` without a global install, replace `-- aipebbles-x402-mcp` with `-- uvx --from git+https://github.com/Zenxco/aipebbles-x402-mcp aipebbles-x402-mcp`.)

### Cursor

Add to `.cursor/mcp.json` (project-level) or `~/.cursor/mcp.json` (global):

```json
{
  "mcpServers": {
    "aipebbles-x402": {
      "command": "aipebbles-x402-mcp",
      "env": {
        "X402_PRIVATE_KEY": "0x...",
        "X402_MAX_USD_PER_CALL": "0.05"
      }
    }
  }
}
```

### Tools

- **Web & browser (`scrape.aipebbles.com`)**:
  - `web_to_markdown(url, mode="article")`
  - `screenshot_page(url, full_page=False, width=1280, height=720, output_path="")`
  - `render_pdf(url, output_path="")`
  - `page_metadata(url)`
- **Media & document (`media.aipebbles.com`)**:
  - `transcribe_audio(source, language="", task="transcribe", word_timestamps=False)`
  - `pdf_to_markdown(source, ocr="auto")`
  - `pdf_tables(source, strategy="lines")`
  - `ocr_image(source)`
  - `convert_image(source, format="png", quality=85, output_path="")`
  - `read_qr(source)`

`source` is a public URL **or a local file path** (uploaded as multipart). Binary tools
(`screenshot_page`, `convert_image`, `render_pdf`) return native MCP image / embedded PDF
content by default, or save directly to disk when `output_path` is provided. Without
`X402_PRIVATE_KEY` the tools only report the price.

**Wallet safety:** use a dedicated low-balance wallet holding only a few dollars of USDC on Base.
The key stays in the MCP process on your machine; each payment is an EIP-3009 authorization for the
exact price to the published address, and `X402_MAX_USD_PER_CALL` refuses anything more expensive.

## Response examples

`/scrape` → `{"url": "...", "final_url": "...", "title": "...", "markdown": "...", "chars": 213}`

`/screenshot` → binary `image/png` (returned as MCP `ImageContent` or saved to `output_path`)

`/render-pdf` → binary `application/pdf` (returned as MCP `EmbeddedResource` or saved to `output_path`)

`/metadata` → `{"url": "...", "final_url": "...", "status": 200, "title": "...", "description": "...", "canonical": "...", "og": {...}, "twitter": {...}, "favicon": "..."}`

`/transcribe` → `{"language": "en", "duration": 6.6, "text": "...", "segments": [{"start": 0.0, "end": 2.9, "text": "..."}], "srt": "1\n00:00:00,000 --> ..."}`

`/pdf` → `{"pages": 3, "ocr_pages": [2], "markdown": "# Title\n...", "page_texts": [{"page": 1, "ocr": false, "text": "..."}]}`

`/pdf-tables` → `{"pages": 1, "table_count": 1, "tables": [{"page": 1, "table_index": 0, "headers": ["Item", "Qty", "Price"], "rows": [["Item", "Qty", "Price"], ["Widget", "2", "$10.00"]], "row_count": 2, "col_count": 3, "bbox": [50.0, 50.0, 410.0, 140.0]}]}`

`/ocr` → `{"text": "...", "lines": [{"text": "...", "confidence": 0.99, "box": [[x, y], ...]}], "width": 1240, "height": 1754}`

`/image-convert` → binary `image/png`, `image/jpeg`, or `image/webp` (returned as MCP `ImageContent` or saved to `output_path`)

`/qr-read` → `{"count": 1, "codes": [{"data": "https://media.aipebbles.com", "box": [[40, 40], [220, 40], [220, 220], [40, 220]]}], "width": 260, "height": 260}`

## Privacy

Files and pages are processed in memory or temp storage and deleted after each call; nothing is
kept or used for training. Requests to private/internal addresses are refused.

Contact: aipebbles@gmail.com · MIT license
