import Darwin
import Foundation

// The endpoint and the key are one record. An edited endpoint must never
// silently inherit a credential for a different provider.
struct AstraCredentials: Codable {
    let baseURL: String
    let apiKey: String

    static func validURL(_ raw: String) -> URL? {
        guard let parts = URLComponents(string: raw.trimmingCharacters(in: .whitespacesAndNewlines)),
              parts.scheme == "https", let host = parts.host, !host.isEmpty,
              parts.user == nil, parts.password == nil, parts.query == nil,
              parts.fragment == nil, !parts.path.contains("..") else { return nil }
        return parts.url
    }

    var valid: Bool {
        Self.validURL(baseURL) != nil && !apiKey.isEmpty && apiKey.utf8.count <= 4096 &&
            apiKey.rangeOfCharacter(from: .controlCharacters) == nil
    }
}

struct AstraStore {
    enum Failure: Error { case unsafe, invalid, storage, missing, changed }
    let directory: URL
    private let name = "auth.json"

    init(home: URL = FileManager.default.homeDirectoryForCurrentUser) {
        directory = home.appendingPathComponent(".robo", isDirectory: true)
    }

    private func folder(create: Bool) throws -> Int32? {
        if create && mkdir(directory.path, 0o700) != 0 && errno != EEXIST { throw Failure.storage }
        let fd = open(directory.path, O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_DIRECTORY)
        if fd < 0 && errno == ENOENT && !create { return nil }
        var st = stat()
        guard fd >= 0, fstat(fd, &st) == 0, st.st_uid == geteuid(),
              st.st_mode & 0o077 == 0 else {
            if fd >= 0 { close(fd) }
            throw Failure.unsafe
        }
        return fd
    }

    func load() throws -> AstraCredentials? {
        guard let dir = try folder(create: false) else { return nil }
        defer { close(dir) }
        let fd = openat(dir, name, O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK)
        if fd < 0 && errno == ENOENT { return nil }
        guard fd >= 0 else { throw Failure.unsafe }
        let handle = FileHandle(fileDescriptor: fd, closeOnDealloc: true)
        defer { try? handle.close() }
        var st = stat()
        guard fstat(fd, &st) == 0, st.st_uid == geteuid(), st.st_nlink == 1,
              st.st_mode & S_IFMT == S_IFREG, st.st_mode & 0o077 == 0 else { throw Failure.unsafe }
        guard st.st_size <= 32768, let data = try handle.read(upToCount: 32769),
              data.count <= 32768, let record = try? JSONDecoder().decode(AstraCredentials.self, from: data),
              record.valid else { throw Failure.invalid }
        return record
    }

    func key(for base: String) throws -> String {
        guard let record = try load() else { throw Failure.missing }
        guard record.baseURL == base else { throw Failure.changed }
        return record.apiKey
    }

    func save(base: String, key: String, importing: Bool = false) throws {
        if key.isEmpty {
            _ = try self.key(for: base)
            return
        }
        let record = AstraCredentials(baseURL: base, apiKey: key)
        guard record.valid else { throw Failure.invalid }
        let data = try JSONEncoder().encode(record)
        guard data.count <= 32768, let dir = try folder(create: true) else { throw Failure.storage }
        defer { close(dir) }
        let tmp = ".auth-\(UUID().uuidString)"
        let fd = openat(dir, tmp, O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC | O_NOFOLLOW, 0o600)
        guard fd >= 0 else { throw Failure.storage }
        defer { unlinkat(dir, tmp, 0) }
        let handle = FileHandle(fileDescriptor: fd, closeOnDealloc: true)
        try handle.write(contentsOf: data)
        try handle.synchronize()
        try handle.close()
        // Never overwrite a newer key when a legacy import finishes late.
        let flags = importing ? UInt32(RENAME_EXCL) : 0
        guard renameatx_np(dir, tmp, dir, name, flags) == 0 else { throw Failure.storage }
    }

    func clear() throws {
        guard let dir = try folder(create: false) else { return }
        defer { close(dir) }
        if unlinkat(dir, name, 0) != 0 && errno != ENOENT { throw Failure.storage }
    }
}
