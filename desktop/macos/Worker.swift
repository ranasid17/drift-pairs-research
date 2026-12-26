import Foundation

/// The private stdout pipe is the only source of the workspace address.
/// Never open a URL provided by a stranger listening on a guessed port.
func workspaceAddress(_ line: Data) -> URL? {
    let prefix = "READY http://127.0.0.1:"
    guard line.count <= prefix.utf8.count + 6,
          let text = String(data: line, encoding: .ascii), text.hasPrefix(prefix),
          text.hasSuffix("\n"),
          let port = UInt16(text.dropFirst(prefix.count).dropLast()), port > 0,
          text == "\(prefix)\(port)\n" else { return nil }
    return URL(string: "http://127.0.0.1:\(port)")
}

@MainActor
final class Worker {
    enum State: Equatable {
        case idle, starting, ready(URL), stopping, waiting, failed
    }

    private(set) var state = State.idle {
        didSet { onChange(state) }
    }
    var onChange: (State) -> Void = { _ in }
    private let binary: URL
    private let startTimeout: TimeInterval
    private let stopNotice: TimeInterval
    private var child: Process?
    private var control: FileHandle?
    private var failure = false

    init(binary: URL, startTimeout: TimeInterval = 60, stopNotice: TimeInterval = 30) {
        self.binary = binary
        self.startTimeout = startTimeout
        self.stopNotice = stopNotice
    }

    func start() {
        guard child == nil, state == .idle || state == .failed else { return }
        let process = Process()
        let input = Pipe()
        let output = Pipe()
        failure = false
        process.executableURL = binary
        process.standardInput = input
        process.standardOutput = output
        process.standardError = FileHandle.nullDevice
        process.terminationHandler = { [weak self] finished in
            DispatchQueue.main.async { self?.exited(finished) }
        }
        do {
            try process.run()
        } catch {
            state = .failed
            return
        }
        child = process
        control = input.fileHandleForWriting
        state = .starting
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            var bytes = Data()
            while bytes.count < 64 && !bytes.contains(10) {
                let chunk = output.fileHandleForReading.availableData
                if chunk.isEmpty { break }
                bytes.append(chunk)
            }
            let url = workspaceAddress(bytes)
            DispatchQueue.main.async {
                guard let self, self.child === process, self.state == .starting else { return }
                if let url, process.isRunning {
                    self.state = .ready(url)
                } else {
                    self.stop(failed: true)
                }
            }
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + startTimeout) { [weak self, weak process] in
            guard let self, let process, self.child === process, self.state == .starting else { return }
            self.stop(failed: true)
        }
    }

    func stop(failed: Bool = false) {
        guard let process = child, let control else { return }
        failure = failed
        self.control = nil
        state = .stopping
        // A private pipe makes both a clean quit and an unexpected parent exit
        // visible as EOF. Never force-kill a worker that may still be saving.
        try? control.close()
        DispatchQueue.main.asyncAfter(deadline: .now() + stopNotice) { [weak self, weak process] in
            guard let self, let process, self.child === process else { return }
            self.state = .waiting
        }
    }

    private func exited(_ finished: Process) {
        guard child === finished else { return }
        let clean = control == nil && !failure && finished.terminationStatus == 0
        child = nil
        control = nil
        state = clean ? .idle : .failed
    }
}
