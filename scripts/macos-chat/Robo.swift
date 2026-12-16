import AppKit
import WebKit

final class AppDelegate: NSObject, NSApplicationDelegate, WKNavigationDelegate {
    var window: NSWindow!
    var web: WKWebView!
    var process: Process?
    var output = ""
    var serverURL: URL?
    var closing = false
    var attempts = 0

    func applicationDidFinishLaunching(_ notification: Notification) {
        buildMenu()
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1360, height: 880), styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        window.title = "robo"
        window.minSize = NSSize(width: 900, height: 640)
        window.center()
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        web = WKWebView(frame: .zero, configuration: config)
        web.navigationDelegate = self
        window.contentView = web
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        web.loadHTMLString("<html><body style='font:15px -apple-system;color:#777;display:grid;place-items:center;height:90vh'><div style='text-align:center'><h1 style='color:#333;letter-spacing:-2px'>robo</h1>正在启动…</div></body></html>", baseURL: nil)
        start()
    }
    func buildMenu() {
        let menu = NSMenu()
        let appItem = NSMenuItem(); menu.addItem(appItem)
        let appMenu = NSMenu();appItem.submenu = appMenu
        appMenu.addItem(withTitle: "设置…", action: #selector(settings), keyEquivalent: ",").target = self
        appMenu.addItem(NSMenuItem.separator())
        appMenu.addItem(withTitle: "退出 robo", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        let taskItem = NSMenuItem();taskItem.title="任务";menu.addItem(taskItem)
        let tasks = NSMenu(title:"任务");taskItem.submenu=tasks
        tasks.addItem(withTitle:"新任务",action:#selector(newTask),keyEquivalent:"n").target=self
        tasks.addItem(withTitle:"停止机器人",action:#selector(stop),keyEquivalent:".").target=self
        let editItem=NSMenuItem();editItem.title="编辑";menu.addItem(editItem)
        let edit=NSMenu(title:"编辑");editItem.submenu=edit
        edit.addItem(withTitle:"撤销",action:Selector(("undo:")),keyEquivalent:"z")
        edit.addItem(withTitle:"剪切",action:#selector(NSText.cut(_:)),keyEquivalent:"x")
        edit.addItem(withTitle:"复制",action:#selector(NSText.copy(_:)),keyEquivalent:"c")
        edit.addItem(withTitle:"粘贴",action:#selector(NSText.paste(_:)),keyEquivalent:"v")
        edit.addItem(withTitle:"全选",action:#selector(NSText.selectAll(_:)),keyEquivalent:"a")
        NSApp.mainMenu=menu
    }
    @objc func settings(){ web.evaluateJavaScript("window.roboAction?.('settings')") }
    @objc func newTask(){ web.evaluateJavaScript("window.roboAction?.('new')") }
    @objc func stop(){ web.evaluateJavaScript("window.roboAction?.('stop')") }
    func start() {
        do {
            let resources=Bundle.main.resourceURL!
            let data=try Data(contentsOf:resources.appendingPathComponent("runtime.json"))
            let runtime=try JSONSerialization.jsonObject(with:data) as! [String:String]
            let task=Process();task.executableURL=URL(fileURLWithPath:runtime["uv"]!)
            task.arguments=["run","--no-project","--python",runtime["python"]!,"python","-m","vibe.cli.web_ui"]
            var env=ProcessInfo.processInfo.environment
            env["PATH"]=URL(fileURLWithPath:runtime["uv"]!).deletingLastPathComponent().path+":"+(env["PATH"] ?? "/usr/bin:/bin")
            env["PYTHONPATH"]=resources.appendingPathComponent("runtime").path
            env["PYTHONUNBUFFERED"]="1"
            task.environment=env
            let pipe=Pipe();task.standardOutput=pipe
            let errors=Pipe();task.standardError=errors
            errors.fileHandleForReading.readabilityHandler={ handle in _ = handle.availableData }
            pipe.fileHandleForReading.readabilityHandler={ [weak self] handle in
                let data=handle.availableData
                guard !data.isEmpty,let text=String(data:data,encoding:.utf8) else{return}
                DispatchQueue.main.async {
                    guard let self=self else{return};self.output+=text
                    if self.serverURL==nil,let line=self.output.components(separatedBy:"\n").first(where:{$0.hasPrefix("ROBO_URL=")}),let url=URL(string:String(line.dropFirst(9))) {
                        self.serverURL=url;self.loadWhenReady(url)
                    }
                }
            }
            task.terminationHandler={ [weak self] task in DispatchQueue.main.async {
                guard let self=self else{return}
                if self.closing {NSApp.reply(toApplicationShouldTerminate:true)}
                else {self.fail("本地服务已退出（\(task.terminationStatus)），请重新打开 robo")}
            }}
            process=task;try task.run()
        } catch {fail("启动失败，请检查本机运行环境。\(error.localizedDescription)")}
    }
    func loadWhenReady(_ url:URL) {
        URLSession.shared.dataTask(with:url.appendingPathComponent("api/state")){[weak self] data,response,error in
            DispatchQueue.main.async {guard let self=self else{return}
                if let response=response as? HTTPURLResponse,response.statusCode==200 {self.web.load(URLRequest(url:url))}
                else if self.attempts<80 {self.attempts+=1;DispatchQueue.main.asyncAfter(deadline:.now()+0.25){self.loadWhenReady(url)}}
                else{self.fail("本地服务未能启动，请重新打开 robo")}
            }
        }.resume()
    }
    func fail(_ message:String){
        let alert=NSAlert();alert.messageText="robo 启动遇到问题";alert.informativeText=message;alert.addButton(withTitle:"退出");alert.runModal();NSApp.terminate(nil)
    }
    func webView(_ webView:WKWebView,decidePolicyFor navigationAction:WKNavigationAction,decisionHandler:@escaping(WKNavigationActionPolicy)->Void){
        guard let url=navigationAction.request.url else {decisionHandler(.cancel);return}
        if url.scheme=="about" || (url.host=="127.0.0.1" && url.port==serverURL?.port) {decisionHandler(.allow)} else {decisionHandler(.cancel)}
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender:NSApplication)->Bool{true}
    func applicationShouldTerminate(_ sender:NSApplication)->NSApplication.TerminateReply {
        guard let process=process,process.isRunning else{return .terminateNow}
        if !closing {
            closing=true
            web.evaluateJavaScript("window.roboAction?.('stop')")
            process.terminate()
            DispatchQueue.main.asyncAfter(deadline:.now()+25){ if process.isRunning {kill(process.processIdentifier,SIGKILL);NSApp.reply(toApplicationShouldTerminate:true)} }
        }
        return .terminateLater
    }
}
let app=NSApplication.shared
let delegate=AppDelegate()
app.delegate=delegate
app.setActivationPolicy(.regular)
app.run()
