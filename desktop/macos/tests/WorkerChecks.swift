import Foundation

@main @MainActor
enum WorkerChecks {
    static func wait(_ worker: Worker, _ expected: Worker.State) {
        let deadline = Date().addingTimeInterval(5)
        while worker.state != expected && Date() < deadline {
            RunLoop.current.run(until: Date().addingTimeInterval(0.01))
        }
        precondition(worker.state == expected, "Expected \(expected), got \(worker.state)")
    }

    static func main() throws {
        let binary = URL(fileURLWithPath: CommandLine.arguments[1])
        let worker = Worker(binary: binary, startTimeout: 1, stopNotice: 0.05)
        let ready = "READY http://127.0.0.1:51234"
        let running = Worker.State.ready(URL(string: "http://127.0.0.1:51234")!)
        for invalid in ["http://localhost:8765", "http://127.0.0.1:3456@evil.invalid",
                        "https://127.0.0.1:1", "http://127.0.0.1:0", "http://127.0.0.1:65536",
                        "http://127.0.0.1:12/path", "http://127.0.0.1:123\nextra"] {
            precondition(workspaceAddress(Data("READY \(invalid)\n".utf8)) == nil)
        }
        func fake(_ behavior: String) throws {
            try ("#!/bin/sh\n" + behavior + "\n").write(to: binary, atomically: true, encoding: .utf8)
            try FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: binary.path)
            worker.start()
        }

        worker.start()  // Missing binary
        wait(worker, .failed)
        try fake("echo 'READY https://example.org'\ncat >/dev/null")
        wait(worker, .failed)
        try fake("echo '\(ready)'\nsleep 0.3\nexit 1")
        wait(worker, running)
        wait(worker, .failed)
        try fake("cat >/dev/null")  // No READY, times out and receives EOF
        wait(worker, .failed)
        try fake("printf 'READY '\nsleep 0.1\necho 'http://127.0.0.1:51234'\ncat >/dev/null\nsleep 0.25")
        wait(worker, running)
        worker.start() // Reopening must leave the same worker intact.
        precondition(worker.state == running)
        worker.stop()
        worker.stop()
        wait(worker, .waiting)
        wait(worker, .idle)
        try fake("echo '\(ready)'\ncat >/dev/null")
        worker.stop()  // Late readiness cannot reopen a closing workspace.
        wait(worker, .idle)
        print("Verified loopback handshake, timeout, retry, restart and graceful EOF.")
    }
}
