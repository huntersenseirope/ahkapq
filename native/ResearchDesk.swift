import Cocoa
import WebKit

final class ResearchApp: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandler {
    var window: NSWindow!
    var web: WKWebView!
    var service: Process?
    var attempt = 0
    var lastConnectionError = ""
    var didStart = false
    var stopping = false
    let local = URL(string: "http://127.0.0.1:8765/")!
    var selfTest: Bool { CommandLine.arguments.contains("--self-test") }
    var dataPath: String {
        if let configured = Bundle.main.object(forInfoDictionaryKey: "ResearchDataDirectory") as? String { return configured }
        let support = NSHomeDirectory() + "/Library/Application Support/"
        let legacy = support + "30325"
        var isDirectory: ObjCBool = false
        if FileManager.default.fileExists(atPath: legacy, isDirectory: &isDirectory), isDirectory.boolValue { return legacy }
        return support + "SignalDesk"
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.appearance = NSAppearance(named: .aqua)
        if !selfTest { setupWindow() }
        connect()
    }
    func setupWindow() {
        let main = NSMenu()
        let appItem = NSMenuItem(); main.addItem(appItem)
        let appMenu = NSMenu(); appItem.submenu = appMenu
        appMenu.addItem(withTitle: "About SignalDesk", action: #selector(about), keyEquivalent: "").target = self
        appMenu.addItem(NSMenuItem.separator())
        appMenu.addItem(withTitle: "Hide SignalDesk", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        appMenu.addItem(withTitle: "Quit SignalDesk", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        let editItem = NSMenuItem(); main.addItem(editItem)
        let edit = NSMenu(title: "Edit"); editItem.submenu = edit
        for (title, action, key) in [("Undo", "undo:", "z"), ("Cut", "cut:", "x"), ("Copy", "copy:", "c"), ("Paste", "paste:", "v"), ("Select All", "selectAll:", "a")] {
            edit.addItem(withTitle: title, action: Selector(action), keyEquivalent: key)
        }
        let viewItem = NSMenuItem(); main.addItem(viewItem)
        let view = NSMenu(title: "Window"); viewItem.submenu = view
        view.addItem(withTitle: "Reload", action: #selector(reload), keyEquivalent: "r").target = self
        view.addItem(withTitle: "Close Window", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        NSApp.mainMenu = main
        let config = WKWebViewConfiguration()
        config.userContentController.add(self, name: "exportResearch")
        web = WKWebView(frame: .zero, configuration: config)
        web.navigationDelegate = self; web.uiDelegate = self
        web.underPageBackgroundColor = .white
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1120, height: 820), styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        window.title = "SignalDesk"
        window.minSize = NSSize(width: 680, height: 500)
        window.contentView = web
        window.setFrameAutosaveName("ResearchDeskWindow")
        window.center(); window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        web.loadHTMLString("<html><meta charset='utf-8'><body style='font:14px -apple-system;background:#fff;color:#666;padding:24px'>Starting…</body></html>", baseURL: nil)
    }
    func connect() {
        if stopping { return }
        attempt += 1
        var request = URLRequest(url: local.appendingPathComponent("api/state"), cachePolicy: .reloadIgnoringLocalCacheData)
        request.timeoutInterval = 1.5
        let configuration = URLSessionConfiguration.ephemeral
        configuration.urlCache = nil
        let session = URLSession(configuration: configuration)
        session.dataTask(with: request) { data, response, error in
            session.finishTasksAndInvalidate()
            DispatchQueue.main.async {
                if self.stopping { return }
                if let data = data, let state = try? JSONSerialization.jsonObject(with: data) as? [String: Any], state["connections"] != nil, state["ledger"] != nil, state["app_version"] as? String == "0.12", (response as? HTTPURLResponse)?.statusCode == 200 {
                    if self.selfTest { print("SELF_TEST_OK: local service and saved research available"); NSApp.terminate(nil) }
                    else { self.web.load(URLRequest(url: self.local)) }
                    return
                }
                self.lastConnectionError = error?.localizedDescription ?? "HTTP \((response as? HTTPURLResponse)?.statusCode ?? 0)"
                if !self.didStart {
                    if response != nil { self.fail("Quit the older SignalDesk instance or service using port 8765, then reopen."); return }
                    self.didStart = true
                    guard self.startService() else { return }
                }
                if let service = self.service, !service.isRunning { self.fail("The local service exited during startup. See app-server.log in the data directory."); return }
                // A newly replaced bundle can start slowly while macOS checks it.
                if self.attempt >= 180 { self.fail("Local service could not connect: \(self.lastConnectionError). See app-server.log in the data directory."); return }
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.35) { self.connect() }
            }
        }.resume()
    }
    func startService() -> Bool {
        let pythonCandidates = ["/Library/Frameworks/Python.framework/Versions/3.14/bin/python3", "/opt/homebrew/bin/python3", "/usr/local/bin/python3", "/usr/bin/python3"]
        guard let python = pythonCandidates.first(where: { FileManager.default.isExecutableFile(atPath: $0) }), let backend = Bundle.main.resourceURL?.appendingPathComponent("backend") else {
            fail("Python 3 not found. Install Python 3.11 or newer and reopen."); return false
        }
        let p = Process()
        p.executableURL = URL(fileURLWithPath: python)
        p.arguments = ["-B", backend.appendingPathComponent("server.py").path]
        p.currentDirectoryURL = backend
        var env = ProcessInfo.processInfo.environment
        env["PATH"] = "/opt/homebrew/bin:/usr/local/bin:" + NSHomeDirectory() + "/.local/bin:/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS:/Applications/ChatGPT.app/Contents/Resources:/usr/bin:/bin:/usr/sbin:/sbin"
        env["RESEARCH_DATA_DIR"] = dataPath
        env["RESEARCH_PORT"] = "8765"
        p.environment = env
        do {
            try FileManager.default.createDirectory(atPath: dataPath, withIntermediateDirectories: true)
            let logURL = URL(fileURLWithPath: dataPath).appendingPathComponent("app-server.log")
            if !FileManager.default.fileExists(atPath: logURL.path) { FileManager.default.createFile(atPath: logURL.path, contents: nil) }
            let log = try FileHandle(forWritingTo: logURL); log.seekToEndOfFile()
            p.standardOutput = log; p.standardError = log; p.standardInput = FileHandle.nullDevice
            try p.run(); service = p; return true
        } catch { fail("Startup failed: \(error.localizedDescription)"); return false }
    }
    func fail(_ message: String) {
        if selfTest { fputs("SELF_TEST_FAILED: \(message)\n", stderr); exit(1) }
        let alert = NSAlert(); alert.messageText = "SignalDesk could not start"; alert.informativeText = message
        alert.addButton(withTitle: "Close"); alert.runModal(); NSApp.terminate(nil)
    }
    @objc func reload() { web.load(URLRequest(url: local)) }
    @objc func about() {
        let alert = NSAlert(); alert.messageText = "SignalDesk"; alert.informativeText = "Local edition 0.12\nDaily quant strategies and historical backtests\nOptional single or dual agent research\nOfficial SEC financial reports and filings"
        alert.runModal()
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
    func applicationWillTerminate(_ notification: Notification) {
        stopping = true
        if let service = service, service.isRunning { service.interrupt() }
    }
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        window?.makeKeyAndOrderFront(nil); return true
    }
    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = navigationAction.request.url else { decisionHandler(.cancel); return }
        if url.scheme == "about" || (url.scheme == "http" && url.host == "127.0.0.1" && url.port == 8765) { decisionHandler(.allow); return }
        if url.scheme == "https" { NSWorkspace.shared.open(url) }
        decisionHandler(.cancel)
    }
    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration, for navigationAction: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let url = navigationAction.request.url, url.scheme == "https" { NSWorkspace.shared.open(url) }
        return nil
    }
    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.name == "exportResearch", message.frameInfo.isMainFrame,
              message.frameInfo.securityOrigin.host == "127.0.0.1", message.frameInfo.securityOrigin.port == 8765,
              let body = message.body as? [String: String], let content = body["content"],
              content.utf8.count < 10_000_000, let raw = content.data(using: .utf8),
              (try? JSONSerialization.jsonObject(with: raw)) != nil else { return }
        let panel = NSSavePanel(); panel.nameFieldStringValue = body["filename"] ?? "research.json"
        panel.beginSheetModal(for: window) { result in
            guard result == .OK, let url = panel.url else { return }
            do { try raw.write(to: url, options: .atomic) }
            catch { let alert = NSAlert(error: error); alert.runModal() }
        }
    }
}
let app = NSApplication.shared
let delegate = ResearchApp()
app.delegate = delegate
app.setActivationPolicy(CommandLine.arguments.contains("--self-test") ? .prohibited : .regular)
app.run()
