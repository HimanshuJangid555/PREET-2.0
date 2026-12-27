import Foundation

let args = CommandLine.arguments
let encoder = JSONEncoder()
encoder.outputFormatting = [.sortedKeys]

if args.contains("--capabilities") {
    let payload: [String: JSONValue] = [
        "platform": .string("macos"),
        "agent": .string("PreetMacAgent"),
        "permissions": .object(checkPermissions()),
        "capabilities": .array([
            .string("media.play_pause"), .string("media.next"), .string("media.previous"),
            .string("media.seek_forward"), .string("media.seek_backward"),
            .string("audio.get_volume"), .string("audio.set_volume"), .string("audio.volume_up"),
            .string("audio.volume_down"), .string("audio.mute"),
            .string("app.open"), .string("app.switch"), .string("app.close"),
            .string("browser.back"), .string("browser.forward"), .string("browser.refresh"),
            .string("browser.search"), .string("browser.open_url"), .string("browser.show_numbers"), .string("browser.select_result"), .string("reader.start"),
            .string("ui.scroll"), .string("ui.swipe"), .string("ui.type_text"), .string("ui.key_press"),
            .string("ui.shortcut"), .string("ui.click_button"), .string("message.send"),
            .string("wifi.toggle"), .string("wifi.scan"),
            .string("bluetooth.toggle"), .string("bluetooth.list"), .string("bluetooth.connect"),
            .string("display.brightness"), .string("hotspot.open"), .string("context.analyze"),
            .string("file.open"), .string("file.hash"),
            .string("device.status"), .string("system.lock"),
            .string("system.sleep"), .string("permission.open_settings"),
            .string("camera.open"), .string("camera.capture")
        ])
    ]
    if let data = try? encoder.encode(payload), let s = String(data: data, encoding: .utf8) {
        print(s)
    }
    exit(0)
}

if args.contains("--execute") {
    let stdinData = FileHandle.standardInput.readDataToEndOfFile()
    guard let action = try? JSONDecoder().decode(AgentAction.self, from: stdinData) else {
        let errResp = AgentResponse(task_id: "unknown", status: "failed", verified: false, message: "Malformed action JSON.", data: [:], error_code: "MALFORMED_SCHEMA")
        if let d = try? encoder.encode(errResp), let s = String(data: d, encoding: .utf8) { print(s) }
        exit(1)
    }
    let resp = executeAction(action)
    if let d = try? encoder.encode(resp), let s = String(data: d, encoding: .utf8) {
        print(s)
    }
    exit(0)
}

print("PreetMacAgent usage: --capabilities | --execute")
