# aipebbles x402 tools: web, speech, PDF and OCR for AI agents, pay per call

Four paid tools any AI agent can use **without an account or API key**. Each call is paid
in USDC on Base with [x402](https://x402.org) (HTTP 402 "Payment Required"), and **only
successful calls are charged**. Use them as plain HTTP endpoints or through the MCP server in
this repo (Claude Desktop, Claude Code, Cursor and other MCP clients).

| Tool | Endpoint | Price | Limits |
|---|---|---|---|
| Web page → clean Markdown (real browser, JS rendered) | `POST https://scrape.aipebbles.com/scrape` | $0.005 / page | public pages, robots.txt respected |
| Speech → text + timestamps + SRT (Whisper large-v3-turbo, GPU, 99 languages) | `POST https://media.aipebbles.com/transcribe` | $0.02 / file | 15 min, 25 MB |
| PDF → Markdown + per-page text (scanned pages OCR'd) | `POST https://media.aipebbles.com/pdf` | $0.01 / PDF | 50 pages, 25 MB |
| Image → text lines with boxes (OCR) | `POST https://media.aipebbles.com/ocr` | $0.003 / image | 40 MP, 25 MB |

Machine-readable: [`/openapi.json`](https://media.aipebbles.com/openapi.json),
[`/.well-known/x402`](https://media.aipebbles.com/.well-known/x402),
[`/llms.txt`](https://media.aipebbles.com/llms.txt) on both hosts.
An unpaid request returns `402` with the exact price in the `PAYMENT-REQUIRED` header and a JSON
body holding the input schema, an example request and an example output.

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

Tools: `web_to_markdown(url, mode)`, `transcribe_audio(source, language, task, word_timestamps)`,
`pdf_to_markdown(source, ocr)`, `ocr_image(source)`. `source` is a public URL **or a local file path**
(uploaded). Without `X402_PRIVATE_KEY` the tools only report the price.

**Wallet safety:** use a dedicated low-balance wallet holding only a few dollars of USDC on Base.
The key stays in the MCP process on your machine; each payment is an EIP-3009 authorization for the
exact price to the published address, and `X402_MAX_USD_PER_CALL` refuses anything more expensive.

## Response examples

`/transcribe` → `{"language": "en", "duration": 6.6, "text": "...", "segments": [{"start": 0.0, "end": 2.9, "text": "..."}], "srt": "1\n00:00:00,000 --> ..."}`

`/pdf` → `{"pages": 3, "ocr_pages": [2], "markdown": "# Title\n...", "page_texts": [{"page": 1, "ocr": false, "text": "..."}]}`

`/ocr` → `{"text": "...", "lines": [{"text": "...", "confidence": 0.99, "box": [[x, y], ...]}], "width": 1240, "height": 1754}`

`/scrape` → `{"url": "...", "final_url": "...", "title": "...", "markdown": "...", "chars": 213}`

## Privacy

Files and pages are processed in memory or temp storage and deleted after each call; nothing is
kept or used for training. Requests to private/internal addresses are refused.

Contact: aipebbles@gmail.com · MIT license
