import Foundation
import Combine
import SQLite

class DatabaseWatcher: ObservableObject {
    @Published var localTokenCount: String = "0"
    @Published var cloudTokenCount: String = "0"
    @Published var offloadRatio: String = "0%"

    private var timer: Timer?
    private var db: Connection?
    
    // Schema mapping based on tokencraft/db.py
    private let events = Table("events")
    private let source = Expression<String>("source")
    private let promptTokens = Expression<Int64>("prompt_tokens")
    private let completionTokens = Expression<Int64>("completion_tokens")
    private let timestamp = Expression<Date>("timestamp")

    init() {
        setupDatabase()
        startPolling()
    }

    private func setupDatabase() {
        let home = FileManager.default.homeDirectoryForCurrentUser
        let dbPath = home.appendingPathComponent(".tokencraft/telemetry.db").path
        
        do {
            db = try Connection(dbPath)
            try db?.execute("PRAGMA journal_mode = WAL;")
            try db?.execute("PRAGMA synchronous = NORMAL;")
        } catch {
            print("Error connecting to database: \(error)")
        }
    }

    private func startPolling() {
        timer = Timer.scheduledTimer(withTimeInterval: 2.0, repeats: true) { [weak self] _ in
            self?.pollDatabase()
        }
    }

    private func pollDatabase() {
        guard let db = db else { return }

        do {
            // Fetch the last 10 events to get a snapshot of recent usage
            let recentEvents = try db.prepare(events.order(timestamp.desc).limit(10))
            
            var totalLocal: Int64 = 0
            var totalCloud: Int64 = 0

            for row in recentEvents {
                let src = row[source]
                let p = row[promptTokens]
                let c = row[completionTokens]
                
                if src == "local" {
                    totalLocal += (p + c)
                } else if src == "cloud" {
                    totalCloud += (p + c)
                }
            }

            let total = Double(totalLocal + totalCloud)
            let ratio = total > 0 ? (Double(totalLocal) / total) * 100 : 0

            DispatchQueue.main.async {
                self.localTokenCount = "\(totalLocal)"
                self.cloudTokenCount = "\(totalCloud)"
                self.offloadRatio = String(format: "%.0f%%", ratio)
            }
        } catch {
            print("Failed to fetch telemetry: \(error)")
        }
    }
}
