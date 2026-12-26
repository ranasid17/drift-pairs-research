import AppKit

/// Exercise the real menu with a simulated service and no filesystem or browser access.
@main @MainActor
final class MenuPreview: NSObject, NSApplicationDelegate, WorkspaceActions {
    lazy var controls = WorkspaceMenu(actions: self, version: "Preview")
    var events: [String] = []
    var testing = false

    static func main() {
        let app = NSApplication.shared
        let delegate = MenuPreview()
        if CommandLine.arguments.contains("--test") {
            delegate.testMenu()
        } else {
            app.setActivationPolicy(.accessory)
            app.delegate = delegate
            withExtendedLifetime(delegate) { app.run() }
        }
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        controls.install()
        DispatchQueue.main.asyncAfter(deadline: .now() + 1) { self.controls.update(.ready) }
    }

    func openWorkspace() { record("Open Workspace") }
    func showDataFolder() { record("Show Data Folder") }
    func retry() { controls.update(.starting) }
    func quit() {
        events.append("Quit")
        controls.update(.stopping)
        if !testing {
            DispatchQueue.main.asyncAfter(deadline: .now() + 1) { NSApp.terminate(nil) }
        }
    }

    func record(_ action: String) {
        events.append(action)
        guard !testing else { return }
        let alert = NSAlert()
        alert.messageText = action
        alert.informativeText = "Menu preview only. No service is running."
        alert.runModal()
    }

    func testMenu() {
        testing = true
        let menu = controls.menu
        let open = menu.indexOfItem(withTitle: "Open Workspace")
        let show = menu.indexOfItem(withTitle: "Show Data Folder")
        let stop = menu.indexOfItem(withTitle: "Quit OpenMarketKit…")
        precondition(menu.item(at: open)?.keyEquivalent == "o")
        precondition(menu.item(at: stop)?.keyEquivalent == "q")
        precondition(menu.item(at: open)?.isEnabled == false)
        precondition(menu.item(at: show)?.isEnabled == false)
        precondition(menu.item(at: stop)?.isEnabled == true)
        controls.update(.ready)
        for index in [open, show, stop] {
            precondition(menu.item(at: index)?.isEnabled == true)
            menu.performActionForItem(at: index)
        }
        precondition(events == ["Open Workspace", "Show Data Folder", "Quit"])
        precondition(menu.items.allSatisfy { !$0.isEnabled || $0.isSeparatorItem })
        let retry = menu.indexOfItem(withTitle: "Retry Startup")
        precondition(menu.item(at: retry)?.isHidden == true)
        controls.update(.failed)
        precondition(menu.item(at: open)?.isEnabled == false)
        precondition(menu.item(at: retry)?.isHidden == false)
        precondition(menu.item(at: retry)?.isEnabled == true)
        menu.performActionForItem(at: retry)
        precondition(menu.item(at: retry)?.isHidden == true)
        print("Verified native Mac menu states, keyboard shortcuts and command dispatch.")
    }
}
