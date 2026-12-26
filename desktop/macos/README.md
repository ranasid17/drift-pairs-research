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
