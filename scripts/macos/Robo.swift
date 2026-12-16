import AppKit
import WebKit

final class App: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKScriptMessageHandler, NSWindowDelegate {
    var window: NSWindow!
    var web: WKWebView!
    let process = Process()
    var endpoint: URL?
    let dictation = Dictation()
    var closing = false
    var buffer = ""
    let root = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        .appendingPathComponent("Robo", isDirectory: true)
    let smoke = CommandLine.arguments.contains("--smoke-test")

    func applicationDidFinishLaunching(_ notification: Notification) {
        let config = WKWebViewConfiguration()
        config.userContentController.add(self, name: "prefs")
        config.userContentController.add(self, name: "dictation")
        dictation.publish = { [weak self] id, state, text in
            guard let self, !self.closing else { return }
            self.web.callAsyncJavaScript("window.roboDictation?.(id, state, text)",
                arguments: ["id":id,"state":state,"text":text], in:nil, in:.page, completionHandler:nil)
        }
        let initial = UserDefaults.standard.dictionary(forKey: "prefs") ?? ["zh": true,"plan": false,"light": false]
        if let data = try? JSONSerialization.data(withJSONObject: initial), let json = String(data:data, encoding:.utf8) {
            config.userContentController.addUserScript(WKUserScript(source:"window.roboPrefs = "+json, injectionTime:.atDocumentStart, forMainFrameOnly:true))
        }
        web = WKWebView(frame:.zero,configuration:config)
        web.navigationDelegate = self
        web.underPageBackgroundColor = .windowBackgroundColor
        let visible = NSScreen.main?.visibleFrame.size ?? NSSize(width:1280,height:820)
        let size = NSSize(width:min(1360,visible.width-50),height:min(840,visible.height-66))
        window = NSWindow(contentRect:NSRect(origin:.zero,size:size),styleMask:[.titled,.resizable,.miniaturizable,.closable],backing:.buffered,defer:false)
        window.title = "Robo"
        window.minSize = NSSize(width:870,height:610)
        window.backgroundColor = NSColor(calibratedRed:0.09,green:0.10,blue:0.12,alpha:1)
        window.contentView = web
        window.center()
        window.setFrameAutosaveName("Robo Studio")
        window.delegate = self
        window.isReleasedWhenClosed = false
        menu()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps:true)
        web.loadHTMLString("<body style='background:#191a1e;color:#aff1d5;font:18px system-ui;display:grid;place-items:center'>Robo · 正在启动仿真…</body>", baseURL:nil)
        start()
    }

    func menu() {
        let bar = NSMenu()
        NSApp.mainMenu = bar
        func group(_ title: String) -> NSMenu {
            let item = bar.addItem(withTitle:title,action:nil,keyEquivalent:"")
            let menu = NSMenu(title:title)
            item.submenu = menu
            return menu
        }
        let app = group("Robo")
        app.addItem(withTitle:"关于 Robo",action:#selector(NSApplication.orderFrontStandardAboutPanel(_:)),keyEquivalent:"")
        app.addItem(withTitle:"偏好设置…",action:#selector(settings),keyEquivalent:",").target=self
        app.addItem(.separator())
        app.addItem(withTitle:"隐藏 Robo",action:#selector(NSApplication.hide(_:)),keyEquivalent:"h")
        app.addItem(withTitle:"退出 Robo",action:#selector(NSApplication.terminate(_:)),keyEquivalent:"q")
        let task = group("任务")
        task.addItem(withTitle:"新建任务",action:#selector(newTask),keyEquivalent:"n").target=self
        task.addItem(withTitle:"搜索与命令",action:#selector(commands),keyEquivalent:"k").target=self
        task.addItem(withTitle:"停止",action:#selector(stop),keyEquivalent:".").target=self
        task.addItem(withTitle:"打开任务文件夹",action:#selector(reveal),keyEquivalent:"o").target=self
        task.addItem(withTitle:"关闭窗口",action:#selector(NSWindow.performClose(_:)),keyEquivalent:"w")
        let edit = group("编辑")
        for (title,name,key) in [("撤销","undo:","z"),("剪切","cut:","x"),("复制","copy:","c"),("粘贴","paste:","v"),("全选","selectAll:","a")] {
            edit.addItem(withTitle:title,action:Selector(name),keyEquivalent:key)
        }
        let view = group("显示")
        view.addItem(withTitle:"切换侧边栏",action:#selector(sidebar),keyEquivalent:"b").target=self
        view.addItem(withTitle:"进入全屏",action:#selector(NSWindow.toggleFullScreen(_:)),keyEquivalent:"f").keyEquivalentModifierMask=[.command,.control]
    }

    @objc func newTask(){ action("new") }
    @objc func settings(){ action("settings") }
    @objc func commands(){ action("commands") }
    @objc func sidebar(){ action("sidebar") }
    @objc func stop(){ action("stop") }
    @objc func reveal(){ NSWorkspace.shared.open(root.appendingPathComponent("Tasks")) }
    func action(_ name:String){ web.evaluateJavaScript("window.nativeAction?.('\(name)')") }

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.frameInfo.isMainFrame, let endpoint, web.url == endpoint, !closing else { return }
        if message.name == "dictation", let data = message.body as? [String:String],
           let id = data["id"] {
            switch data["action"] {
            case "start": dictation.start(id, language: data["lang"] == "zh-CN" ? "zh-CN" : "en-US")
            case "end": dictation.end(id)
            case "cancel": dictation.cancel()
            default: break
            }
        }
        if message.name == "prefs", let prefs = message.body as? [String:Bool] {
            UserDefaults.standard.set(prefs,forKey:"prefs")
        }
    }

    func start() {
        let resources = Bundle.main.resourceURL!
        let tasks = smoke ? FileManager.default.temporaryDirectory.appendingPathComponent("Robo-smoke-"+UUID().uuidString) : root.appendingPathComponent("Tasks")
        do {
            try FileManager.default.createDirectory(at:tasks,withIntermediateDirectories:true)
            process.executableURL = URL(fileURLWithPath:try String(contentsOf:resources.appendingPathComponent("uv-path"),encoding:.utf8).trimmingCharacters(in:.whitespacesAndNewlines))
            let runtime = resources.appendingPathComponent("runtime")
            let envPath = try String(contentsOf:resources.appendingPathComponent("environment-path"),encoding:.utf8).trimmingCharacters(in:.whitespacesAndNewlines)
            process.arguments = ["run","--no-sync","--offline","--project",runtime.path,"python","-B","-P","-c","from vibe.cli.entrypoint import main;main()","live","--studio",tasks.path]
            process.currentDirectoryURL = tasks
            var env = ProcessInfo.processInfo.environment
            env["UV_PROJECT_ENVIRONMENT"] = envPath
            env["PYTHONPATH"] = runtime.path
            env["PYTHONUNBUFFERED"] = "1"
            env["PYTHONNOUSERSITE"] = "1"
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            env["NUMBA_CACHE_DIR"] = root.appendingPathComponent("Cache").path
            process.environment = env
            let out = Pipe()
            process.standardOutput = out
            let log = tasks.deletingLastPathComponent().appendingPathComponent(smoke ? "Robo-smoke.log":"Robo.log")
            try Data().write(to:log,options:.atomic)
            process.standardError = try FileHandle(forWritingTo:log)
            out.fileHandleForReading.readabilityHandler = { [weak self] file in
                let bytes=file.availableData
                if bytes.isEmpty { file.readabilityHandler=nil; return }
                DispatchQueue.main.async { self?.read(bytes) }
            }
            process.terminationHandler = { [weak self] child in
                DispatchQueue.main.async {
                    guard let self else { return }
                    if self.closing { NSApp.reply(toApplicationShouldTerminate:true) }
                    else { self.failure("仿真服务已退出。请查看 "+log.path) }
                }
            }
            try process.run()
        } catch { failure(error.localizedDescription) }
    }

    func read(_ bytes:Data){
        buffer += String(decoding:bytes,as:UTF8.self)
        while let end=buffer.firstIndex(of:"\n"){
            let line=String(buffer[..<end])
            buffer.removeSubrange(...end)
            if endpoint == nil, let url=URL(string:line),url.scheme=="http",url.host=="127.0.0.1",url.port != nil {
                endpoint=url
                web.load(URLRequest(url:url))
                if smoke { check(0) }
            }
        }
    }

    func check(_ attempt:Int){
        DispatchQueue.main.asyncAfter(deadline:.now()+0.5) { [weak self] in
            guard let self else { return }
            self.web.evaluateJavaScript("typeof shown!=='undefined' && shown && library ? [view,shown.seed,document.documentElement.lang,shown.status].join(' ') : ''") { value,error in
                if let text=value as? String,!text.isEmpty {
                    print("Robo ready \(text)")
                    self.capture()
                } else if attempt < 180 { self.check(attempt+1) }
                else { self.failure("No live frame") }
            }
        }
    }

    func capture() {
        DispatchQueue.main.asyncAfter(deadline:.now()+1.3){
            self.web.takeSnapshot(with:nil) { image,_ in
                        if let data=image?.tiffRepresentation,let png=NSBitmapImageRep(data:data)?.representation(using:.png,properties:[:]){
                            try? png.write(to:FileManager.default.temporaryDirectory.appendingPathComponent("Robo-smoke.png"))
                        }
                NSApp.terminate(nil)
            }
        }
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction:WKNavigationAction,decisionHandler:@escaping (WKNavigationActionPolicy)->Void){
        guard let url=navigationAction.request.url else {decisionHandler(.cancel);return}
        let local=url.scheme=="http" && url.host=="127.0.0.1" && url.port==endpoint?.port
        decisionHandler(local || url.absoluteString=="about:blank" ? .allow:.cancel)
    }
    func webViewWebContentProcessDidTerminate(_ webView: WKWebView){failure("窗口已关闭，请重新启动 Robo。")}
    func failure(_ text:String){
        if closing{return}
        if smoke {print("ERROR \(text)")}
        else {let alert=NSAlert();alert.messageText="Robo";alert.informativeText=text;alert.runModal()}
        NSApp.terminate(nil)
    }
    func windowShouldClose(_ sender:NSWindow)->Bool {NSApp.terminate(nil);return false}
    func applicationShouldTerminate(_ sender:NSApplication)->NSApplication.TerminateReply{
        closing=true
        dictation.cancel()
        if !process.isRunning{return .terminateNow}
        web.evaluateJavaScript("if(typeof ws!=='undefined')ws?.close()")
        if endpoint==nil {process.interrupt()}
        DispatchQueue.main.asyncAfter(deadline:.now()+4){if self.process.isRunning{self.process.interrupt()}}
        DispatchQueue.main.asyncAfter(deadline:.now()+8){if self.process.isRunning{self.process.terminate()}}
        return .terminateLater
    }
}
let application=NSApplication.shared
let delegate=App()
application.delegate=delegate
application.setActivationPolicy(.regular)
application.run()
