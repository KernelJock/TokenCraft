import SwiftUI

@main
struct HUDApp: App {
    @StateObject private var databaseWatcher = DatabaseWatcher()

    var body: some Scene {
        MenuBarExtra("TokenCraft Telemetry", systemImage: "cpu") {
            VStack(alignment: .leading, spacing: 8) {
                Text("TokenCraft Telemetry")
                    .font(.headline)
                    .padding(.bottom, 4)
                
                Divider()
                
                MetricRow(label: "Local Tokens", value: databaseWatcher.localTokenCount)
                MetricRow(label: "Cloud Tokens", value: databaseWatcher.cloudTokenCount)
                MetricRow(label: "Offload Ratio", value: databaseWatcher.offloadRatio)
                
                Divider()
                
                Button("Open Dashboard") {
                    // Logic to open the dashboard
                }
                
                Button("Quit") {
                    NSApplication.shared.terminate(nil)
                }
                .keyboardShortcut("q", modifiers: .command)
            }
            .padding()
            .frame(width: 200)
        }
    }
}
