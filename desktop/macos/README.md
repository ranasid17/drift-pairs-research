# Mac launcher design

The open ring and three market bars form one mark. Keep its gap on the right.
The Finder tile uses the workspace blues (#134972 to #2480c6) with a pale
#81aecf bar. The menu bar uses the single-color template so macOS controls
contrast against the current wallpaper, appearance and selection.

Use standard Mac fonts, labels, separators, buttons and keyboard shortcuts.
Keep the service state and action names in words even when an icon or tint is
present. Reserve light blue and #517a9a for non-text accents. Keep the native
controls focused on opening, finding and stopping the local workspace.

## Build the icon

On a Mac with Command Line Tools, from the repository root, run

```sh
sh desktop/macos/build-icon.sh /tmp/OpenMarketKit.icns
sh desktop/macos/tests/icon.sh
```

The test decodes the generated file and checks the dimensions and alpha
channel of all ten Finder sizes. Review the 16 and 512 point versions in
light and dark appearance. Keep the generated file outside the source tree.
For integration, place it in Contents/Resources and name it in CFBundleIconFile.

## Menu bar preview

Run `sh desktop/macos/tests/menu.sh` from the repository root in a logged-in
Mac session. This checks AppKit menu items, enabled states, shortcuts and
action dispatch without touching a library. For an interactive preview run
`sh desktop/macos/tests/menu.sh --preview` and look for the open ring at the
top of the screen. Verify the mark in light and dark appearance and navigate
the menu with the keyboard. The status and actions also have text labels for
VoiceOver. Standard system menu styling preserves contrast and focus.

The menu starts with only Quit enabled. A simulated service makes the workspace
and folder actions available after one second. Both show a preview notice.
Quit stops the preview and removes its icon. The preview does not open a
browser, create data or start a server. Keep it out of the distributed bundle.

## Build and test the launcher

```sh
sh desktop/macos/build-launcher.sh /tmp/OpenMarketKit
sh desktop/macos/tests/worker.sh
sh desktop/macos/tests/menu.sh
```

This builds the menu bar executable for the current Mac. Use a clean test
profile for integration. The launcher expects an application bundle with a
stable identifier, short version and these two executables.

- Contents/MacOS/OpenMarketKit is the launcher and CFBundleExecutable.
- Contents/MacOS/omk-worker is the bundled service built during integration.

The launcher starts the worker without arguments or a shell. The child writes
one ASCII line, `READY http://127.0.0.1:<port>` followed by a line feed,
on its private stdout pipe after listening. The launcher accepts only that
loopback address and a canonical decimal port from 1 through 65535. Reserve
stdout for this handshake. Keep credentials out of arguments and output.
The worker owns ~/Library/Application Support/OpenMarketKit.

Startup has a 60 second deadline. On malformed readiness, timeout or Quit,
the launcher closes the child's stdin. The child must stop safely on EOF,
including when the launcher crashes. The launcher waits for exit and shows a
longer wait message after 30 seconds. It never starts a replacement while
the old worker is still stopping. A wedged worker can delay exit indefinitely.

Worker checks launch temporary child processes that exercise split messages,
invalid endpoints, timeout, unexpected exit, retries, repeated start and EOF.
They do not start the real server or open a browser.

### Installed checks for integration

1. Launch from Finder. Verify that the first-run message explains local
   browsing and the menu bar. Try Later, then Open Workspace.
2. Close the browser tab. Reopen the app through Finder and verify a single
   menu item and the same workspace address. Check Show Data Folder.
3. Test a browser handoff failure. Copy Address should copy only the current
   loopback URL. Verify the next startup skips the welcome message.
4. In a disposable build omit the worker, then test a worker that exits
   unexpectedly. Check the recovery message and Retry Startup.
5. Cancel Quit once, confirm it once and check that the process, local
   listener and menu bar item exit. Verify saved test data on restart.
