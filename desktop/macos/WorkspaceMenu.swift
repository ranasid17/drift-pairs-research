import AppKit

/// Keep workspace actions separate from the browser and worker implementations.
@MainActor
protocol WorkspaceActions: AnyObject {
    func openWorkspace()
    func showDataFolder()
    func retry()
    func quit()
}

@MainActor
final class WorkspaceMenu: NSObject {
    enum State: String {
        case starting = "Starting workspace…"
        case ready = "Running on this Mac"
        case stopping = "Stopping workspace…"
        case waiting = "Waiting for the service to finish…"
        case failed = "Workspace unavailable"
    }

    let menu = NSMenu(title: Brand.name)
    private let status = NSMenuItem()
    private let openItem = NSMenuItem(title: "Open Workspace", action: #selector(open), keyEquivalent: "o")
    private let folderItem = NSMenuItem(title: "Show Data Folder", action: #selector(show), keyEquivalent: "")
    private let retryItem = NSMenuItem(title: "Retry Startup", action: #selector(retry), keyEquivalent: "")
    private let quitItem = NSMenuItem(title: "Quit \(Brand.name)…", action: #selector(quit), keyEquivalent: "q")
    private weak var actions: WorkspaceActions?
    private var item: NSStatusItem?

    init(actions: WorkspaceActions, version: String?) {
        self.actions = actions
        super.init()
        menu.autoenablesItems = false
        let title = NSMenuItem()
        title.title = Brand.name + (version.map { "  ·  \($0)" } ?? "")
        title.isEnabled = false
        status.isEnabled = false
        for command in [openItem, folderItem, retryItem, quitItem] {
            command.target = self
        }
        menu.items = [title, status, .separator(), openItem, folderItem, retryItem, .separator(), quitItem]
        update(.starting)
    }

    func install() {
        guard item == nil else { return }
        let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
        let mark = NSImage(size: NSSize(width: 18, height: 18), flipped: false) { _ in
            guard let context = NSGraphicsContext.current?.cgContext else { return false }
            context.scaleBy(x: 0.18, y: 0.18)
            Brand.drawMark(context, template: true)
            return true
        }
        mark.isTemplate = true
        item.button?.image = mark
        item.button?.setAccessibilityLabel(Brand.name)
        item.menu = menu
        self.item = item
        refreshDescription()
    }

    func update(_ state: State) {
        status.title = state.rawValue
        openItem.isEnabled = state == .ready
        folderItem.isEnabled = state == .ready
        retryItem.isHidden = state != .failed
        retryItem.isEnabled = state == .failed
        quitItem.isEnabled = state != .stopping && state != .waiting
        refreshDescription()
    }

    private func refreshDescription() {
        item?.button?.toolTip = "\(Brand.name) · \(status.title)"
        item?.button?.setAccessibilityValue(status.title)
    }

    @objc private func open() { if openItem.isEnabled { actions?.openWorkspace() } }
    @objc private func show() { if folderItem.isEnabled { actions?.showDataFolder() } }
    @objc private func retry() { if retryItem.isEnabled { actions?.retry() } }
    @objc private func quit() { if quitItem.isEnabled { actions?.quit() } }
}
