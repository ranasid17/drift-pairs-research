import AppKit

@main @MainActor
final class Launcher: NSObject, NSApplicationDelegate, WorkspaceActions {
    private lazy var controls = WorkspaceMenu(
        actions: self, version: Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String
    )
    private let worker = Worker(binary: Bundle.main.bundleURL.appendingPathComponent("Contents/MacOS/omk-worker"))
    private var quitting = false

    static func main() {
        let app = NSApplication.shared
        let delegate = Launcher()
        app.setActivationPolicy(.accessory)
        app.delegate = delegate
        withExtendedLifetime(delegate) { app.run() }
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        controls.install()
        worker.onChange = { [weak self] state in self?.transition(state) }
        worker.start()
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows: Bool) -> Bool {
        if !hasVisibleWindows {
            if worker.state == .failed { retry() } else { openWorkspace() }
        }
        return false
    }

    private func transition(_ state: Worker.State) {
        switch state {
        case .idle, .failed:
            if quitting {
                NSApp.reply(toApplicationShouldTerminate: true)
            } else {
                controls.update(.failed)
                let choice = ask("The workspace is unavailable",
                                 "Close any other copy of OpenMarketKit. Check that your data folder is private and writable, then retry.",
                                 ["Retry", "Later"])
                if choice == .alertFirstButtonReturn { retry() }
            }
        case .starting: controls.update(.starting)
        case .stopping: controls.update(.stopping)
        case .waiting: controls.update(.waiting)
        case .ready:
            controls.update(.ready)
            if !UserDefaults.standard.bool(forKey: "didWelcome") {
                let choice = ask("Your workspace runs on this Mac",
                                 """
                                 OpenMarketKit uses your browser. Choose Import → Try synthetic example to explore offline.

                                 Closing the tab leaves downloads running. Use the open ring in the menu bar to return or quit.
                                 """, ["Open Workspace", "Later"])
                UserDefaults.standard.set(true, forKey: "didWelcome")
                if choice != .alertFirstButtonReturn { return }
            }
            openWorkspace()
        }
    }

    func openWorkspace() {
        guard case .ready(let url) = worker.state else { return }
        if !NSWorkspace.shared.open(url) {
            let choice = ask("Open your local workspace",
                             "Paste this address into a browser on this Mac.\n\n\(url.absoluteString)",
                             ["Copy Address", "Cancel"])
            if choice == .alertFirstButtonReturn && worker.state == .ready(url) {
                NSPasteboard.general.clearContents()
                NSPasteboard.general.setString(url.absoluteString, forType: .string)
            }
        }
    }

    func showDataFolder() {
        guard case .ready = worker.state else { return }
        let folder = FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Application Support/OpenMarketKit", isDirectory: true)
        if !NSWorkspace.shared.open(folder) {
            ask("Finder could not open the data folder", "Check your folder permissions and try again.", ["OK"])
        }
    }

    func retry() {
        guard worker.state == .failed else { return }
        // A missing binary can fail synchronously. Let the current alert unwind.
        DispatchQueue.main.async { [weak self] in self?.worker.start() }
    }

    func quit() { NSApp.terminate(nil) }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if worker.state == .failed || worker.state == .idle { return .terminateNow }
        if quitting { return .terminateLater }
        if case .ready = worker.state {
            let choice = ask("Quit OpenMarketKit?",
                             "This disconnects your session and interrupts active downloads. You can reopen saved data offline.",
                             ["Keep Running", "Quit"])
            guard choice == .alertSecondButtonReturn else { return .terminateCancel }
            if worker.state == .failed || worker.state == .idle { return .terminateNow }
        }
        quitting = true
        worker.stop()
        return .terminateLater
    }

    @discardableResult
    private func ask(_ title: String, _ description: String, _ buttons: [String]) -> NSApplication.ModalResponse {
        let alert = NSAlert()
        alert.messageText = title
        alert.informativeText = description
        for label in buttons { alert.addButton(withTitle: label) }
        if #available(macOS 14, *) { NSApp.activate() } else { NSApp.activate(ignoringOtherApps: true) }
        return alert.runModal()
    }
}
