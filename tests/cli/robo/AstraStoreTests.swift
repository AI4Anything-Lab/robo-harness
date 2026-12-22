import Foundation

@main
struct AstraStoreTests {
    static func main() throws {
        let files = FileManager.default
        let home = files.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try files.createDirectory(at: home, withIntermediateDirectories: false)
        defer { try? files.removeItem(at: home) }
        let store = AstraStore(home: home)
        let path = store.directory.appendingPathComponent("auth.json")
        let base = "https://gateway.example/v1"
        func check(_ condition: @autoclosure () throws -> Bool) throws {
            if try !condition() { fatalError("Astra credential test failed") }
        }
        func fails(_ body: () throws -> Void) {
            do { try body(); fatalError("Unsafe operation succeeded") } catch {}
        }
        func permissions(_ url: URL) throws -> Int {
            (try files.attributesOfItem(atPath: url.path)[.posixPermissions] as? Int) ?? 0
        }

        try check(store.load() == nil)
        try check(!files.fileExists(atPath: store.directory.path))
        fails { try store.save(base: base, key: "") }
        fails { try store.save(base: "http://example.com", key: "fixture") }
        fails { try store.save(base: base, key: "line\nbreak") }
        try store.save(base: base, key: "fixture", importing: true)
        try check(permissions(store.directory) == 0o700)
        try check(permissions(path) == 0o600)
        try check(AstraStore(home: home).key(for: base) == "fixture")
        try store.save(base: base, key: "")
        fails { try store.save(base: base + "/alt", key: "") }
        fails { _ = try store.key(for: base + "/alt") }
        fails { try store.save(base: base, key: "legacy", importing: true) }
        try check(store.key(for: base) == "fixture")
        try store.save(base: base, key: "new")
        try check(store.key(for: base) == "new")
        try check(files.contentsOfDirectory(atPath: store.directory.path) == ["auth.json"])
        try files.setAttributes([.posixPermissions: 0o644], ofItemAtPath: path.path)
        fails { _ = try store.load() }
        try store.clear()
        try store.clear()
        try check(store.load() == nil)
        let other = home.appendingPathComponent("other")
        try Data("untouched".utf8).write(to: other)
        try files.createSymbolicLink(at: path, withDestinationURL: other)
        fails { _ = try store.load() }
        try store.save(base: base, key: "fixture")
        try check(Data(contentsOf: other) == Data("untouched".utf8))
        try Data("broken".utf8).write(to: path)
        fails { _ = try store.load() }
        try files.removeItem(at: store.directory)
        try files.createSymbolicLink(at: store.directory, withDestinationURL: home)
        fails { try store.save(base: base, key: "fixture") }
        fails { _ = try store.load() }
        print("Astra credential lifecycle and file permissions passed")
    }
}
