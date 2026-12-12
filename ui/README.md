# U01 download workflow prototype

From the repository root, use a Python environment containing the repository's pinned PyArrow dependency:

```sh
python ui/server.py
```

Open http://127.0.0.1:8765. The server binds only to loopback and reads the fixed accepted XOM/XLE daily pilot artifact. It does not resolve credentials, call Massive, or save data. If PyArrow is missing, install the repository's locked dependencies into an isolated environment as documented in the main README. The simulation is deliberately separate from the real local dataset.

Review: view existing XOM and XLE, show the empty library, simulate connection and review a request, then select download, rate limit, denial, empty result and missing-data result. No input accepts an API key. Ctrl-C stops the server.
