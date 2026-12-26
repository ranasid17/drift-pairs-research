# Mac workspace service

This is the local service for the Apple Silicon launcher. A standalone
installer and launcher integration are separate work. The existing Docker
and command-line server entry points are unchanged.

For a source check, install the project's locked Python 3.15 and UI
dependencies as in offline CI. From the repository root use a disposable
home so this check never opens an existing library.

```sh
home=$(mktemp -d) && HOME="$home" python -m ui.native
```

A successful child prints one line, `READY http://127.0.0.1:<port>`, after
the server binds. Open that exact address, verify the offline example,
then type `QUIT` and press Return in the terminal. Restart with the same
temporary home to check saved data. No provider key is needed. This test
creates a private library in `Library/Application Support/OpenMarketKit`
under the chosen home. Keep that directory local and outside cloud sync.

## Launcher contract

Launch as a child with dedicated standard input and output pipes. The
service has no public shutdown URL and takes no credentials or network
configuration on the command line. Parse the exact ready line and check
`GET /health` on that loopback port before opening the workspace. Never
reuse an address from a previous launch. No ready line means the workspace
did not start. Check for another running copy or an unsafe application
folder. Never share personal paths, keys or library contents in a report.

Closing the browser tab leaves the service running. Close the child's
input pipe to quit. A write to that pipe (normally `QUIT` plus a newline)
also requests shutdown. The child clears the session, signals the worker,
drains active requests and waits for the worker to stop. This can take
time during a provider call. Wait for process exit before starting again.
