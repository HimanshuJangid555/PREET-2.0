import AppKit
import ApplicationServices
import AVFoundation
import CoreGraphics
import CoreWLAN
import CryptoKit
import Foundation
import IOBluetooth
import PDFKit

// MARK: - Contracts

struct AgentAction: Decodable {
    let action_id: String
    let task_id: String
    let target_device_id: String
    let capability: String
    let parameters: [String: JSONValue]
    let risk: String
    let required_permission: String
    let expires_at: String
    let idempotency_key: String
}

struct AgentResponse: Encodable {
    let task_id: String
    let status: String
    let verified: Bool
    let message: String
    let data: [String: JSONValue]
    let error_code: String?
}

struct RedBadgeTarget {
    let index: Int
    let title: String
    let x: Double
    let y: Double
    let width: Double
    let height: Double
    let url: String?
    var browser: String
    var element: AXUIElement?
}

final class PreetRedBadgeRegistry {
    static let shared = PreetRedBadgeRegistry()
    private let lock = NSLock()
    var targets: [RedBadgeTarget] = []
    var onShowOverlay: (([[String: Any]]) -> Void)?
    var onHideOverlay: (() -> Void)?

    func update(_ items: [RedBadgeTarget], showLabels: Bool = false) {
        lock.lock()
        self.targets = items
        lock.unlock()
        let payload: [[String: Any]] = items.map {
            ["index": $0.index, "title": $0.title, "x": $0.x, "y": $0.y, "w": $0.width, "h": $0.height, "show_label": showLabels]
        }
        onShowOverlay?(payload)
    }

    func target(at index: Int) -> RedBadgeTarget? {
        lock.lock()
        defer { lock.unlock() }
        return targets.first { $0.index == index }
    }

    func clear() {
        lock.lock()
        targets.removeAll()
        lock.unlock()
        onHideOverlay?()
    }
}

enum JSONValue: Codable {
    case string(String)
    case int(Int)
    case double(Double)
    case bool(Bool)
    case array([JSONValue])
    case object([String: JSONValue])
    case null

    init(from decoder: Decoder) throws {
        let c = try decoder.singleValueContainer()
        if c.decodeNil() { self = .null; return }
        if let b = try? c.decode(Bool.self) { self = .bool(b); return }
        if let i = try? c.decode(Int.self) { self = .int(i); return }
        if let d = try? c.decode(Double.self) { self = .double(d); return }
        if let s = try? c.decode(String.self) { self = .string(s); return }
        if let a = try? c.decode([JSONValue].self) { self = .array(a); return }
        if let o = try? c.decode([String: JSONValue].self) { self = .object(o); return }
        throw DecodingError.typeMismatch(JSONValue.self, .init(codingPath: decoder.codingPath, debugDescription: "Unsupported JSON"))
    }

    func encode(to encoder: Encoder) throws {
        var c = encoder.singleValueContainer()
        switch self {
        case .string(let v): try c.encode(v)
        case .int(let v): try c.encode(v)
        case .double(let v): try c.encode(v)
        case .bool(let v): try c.encode(v)
        case .array(let v): try c.encode(v)
        case .object(let v): try c.encode(v)
        case .null: try c.encodeNil()
        }
    }

    var stringVal: String? {
        if case .string(let s) = self { return s }
        return nil
    }

    var intVal: Int? {
        if case .int(let i) = self { return i }
        if case .double(let d) = self { return Int(d) }
        return nil
    }

    var boolVal: Bool? {
        if case .bool(let b) = self { return b }
        return nil
    }
}

// MARK: - Media & System Key Helpers

enum MacMediaController {
    private static let nxKeyPlay: UInt32 = 16
    private static let nxKeyNext: UInt32 = 17
    private static let nxKeyPrev: UInt32 = 18
    private static let nxKeyFast: UInt32 = 19
    private static let nxKeyRewind: UInt32 = 20
    private static let nxKeyBrightUp: UInt32 = 2
    private static let nxKeyBrightDown: UInt32 = 3

    private static func postMediaKey(_ key: UInt32) -> Bool {
        func sendEvent(down: Bool) -> Bool {
            let flags = NSEvent.ModifierFlags(rawValue: down ? 0xa00 : 0xb00)
            let data1 = Int((key << 16) | (down ? 0xa00 : 0xb00))
            guard let ev = NSEvent.otherEvent(
                with: .systemDefined,
                location: .zero,
                modifierFlags: flags,
                timestamp: 0,
                windowNumber: 0,
                context: nil,
                subtype: 8,
                data1: data1,
                data2: -1
            ), let cgEvent = ev.cgEvent else {
                return false
            }
            cgEvent.post(tap: .cghidEventTap)
            return true
        }
        return sendEvent(down: true) && sendEvent(down: false)
    }

    static func playPause() -> Bool { postMediaKey(nxKeyPlay) }
    static func nextTrack() -> Bool { postMediaKey(nxKeyNext) }
    static func prevTrack() -> Bool { postMediaKey(nxKeyPrev) }
    static func seekForward() -> Bool { postMediaKey(nxKeyFast) }
    static func seekBackward() -> Bool { postMediaKey(nxKeyRewind) }
    static func brightnessUp() -> Bool { postMediaKey(nxKeyBrightUp) }
    static func brightnessDown() -> Bool { postMediaKey(nxKeyBrightDown) }

    static func postKeyCombo(keyCode: CGKeyCode, flags: CGEventFlags = []) -> Bool {
        guard let src = CGEventSource(stateID: .hidSystemState),
              let down = CGEvent(keyboardEventSource: src, virtualKey: keyCode, keyDown: true),
              let up = CGEvent(keyboardEventSource: src, virtualKey: keyCode, keyDown: false) else {
            return false
        }
        down.flags = flags
        up.flags = flags
        down.post(tap: .cghidEventTap)
        up.post(tap: .cghidEventTap)
        return true
    }

    static func typeText(_ text: String, pressEnter: Bool = false) -> Bool {
        let pb = NSPasteboard.general
        let prev = pb.string(forType: .string)
        pb.clearContents()
        let copied = pb.setString(text, forType: .string)
        if copied && postKeyCombo(keyCode: 9, flags: .maskCommand) {
            Thread.sleep(forTimeInterval: 0.14)
            if pressEnter {
                _ = postKeyCombo(keyCode: 36)
            }
            if let old = prev {
                pb.clearContents()
                pb.setString(old, forType: .string)
            }
            return true
        }
        guard let src = CGEventSource(stateID: .hidSystemState) else { return false }
        for scalar in text.utf16 {
            var code = scalar
            guard let down = CGEvent(keyboardEventSource: src, virtualKey: 0, keyDown: true),
                  let up = CGEvent(keyboardEventSource: src, virtualKey: 0, keyDown: false) else {
                return false
            }
            down.keyboardSetUnicodeString(stringLength: 1, unicodeString: &code)
            up.keyboardSetUnicodeString(stringLength: 1, unicodeString: &code)
            down.post(tap: .cghidEventTap)
            up.post(tap: .cghidEventTap)
        }
        if pressEnter {
            _ = postKeyCombo(keyCode: 36)
        }
        return true
    }

    static func scroll(direction: String, amount: Int) -> Bool {
        let low = direction.lowercased()
        let vStep: Int32 = (low == "up") ? 36 : (low == "down" ? -36 : 0)
        let hStep: Int32 = (low == "left") ? 36 : (low == "right" ? -36 : 0)
        let ticks = max(6, min(20, amount))
        var anyOk = false
        for _ in 0..<ticks {
            if let ev = CGEvent(
                scrollWheelEvent2Source: nil,
                units: .pixel,
                wheelCount: 2,
                wheel1: vStep,
                wheel2: hStep,
                wheel3: 0
            ) {
                ev.post(tap: .cghidEventTap)
                anyOk = true
            }
            Thread.sleep(forTimeInterval: 0.012)
        }
        return anyOk
    }

    static func swipe(direction: String, count: Int) -> Bool {
        let low = direction.lowercased()
        let keyCode: CGKeyCode = (low == "right") ? 124 : ((low == "up") ? 126 : ((low == "down") ? 125 : 123))
        var ok = true
        for i in 0..<max(1, min(20, count)) {
            if !postKeyCombo(keyCode: keyCode) { ok = false }
            if i + 1 < count { Thread.sleep(forTimeInterval: 0.14) }
        }
        return ok
    }
}

// MARK: - Safe AppleScript Audio & Media Helpers (allowlisted fixed strings only)

enum MacOsascriptHelper {
    static func run(_ source: String) -> (Int32, String, String) {
        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: "/usr/bin/osascript")
        proc.arguments = ["-e", source]
        let outPipe = Pipe()
        let errPipe = Pipe()
        proc.standardOutput = outPipe
        proc.standardError = errPipe
        do {
            try proc.run()
            proc.waitUntilExit()
            let out = String(data: outPipe.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
            let err = String(data: errPipe.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
            return (proc.terminationStatus, out.trimmingCharacters(in: .whitespacesAndNewlines), err.trimmingCharacters(in: .whitespacesAndNewlines))
        } catch {
            return (1, "", error.localizedDescription)
        }
    }

    static func getVolume() -> Int? {
        let (code, out, _) = run("output volume of (get volume settings)")
        return code == 0 ? Int(out) : nil
    }

    static func setVolume(_ level: Int) -> Int? {
        let clamped = max(0, min(100, level))
        let (code, _, _) = run("set volume output volume \(clamped)")
        return code == 0 ? getVolume() : nil
    }

    static func setMute(_ muted: Bool) -> Bool {
        let flag = muted ? "true" : "false"
        let (code, _, _) = run("set volume output muted \(flag)")
        return code == 0
    }

    static func controlRunningMusicApp(command: String, seconds: Int = 10, mode: String = "toggle") -> String? {
        let running = Set(NSWorkspace.shared.runningApplications.compactMap { $0.localizedName })
        // 1. Check native media apps first without changing foreground focus
        for appName in ["Spotify", "Music", "VLC"] where running.contains(appName) {
            let scriptCmd: String
            switch command {
            case "playpause":
                if mode == "pause" {
                    scriptCmd = "tell application \"\(appName)\" to pause"
                } else if mode == "play" {
                    scriptCmd = "tell application \"\(appName)\" to play"
                } else {
                    scriptCmd = "tell application \"\(appName)\" to playpause"
                }
            case "next":
                scriptCmd = appName == "VLC" ? "tell application \"VLC\" to next" : "tell application \"\(appName)\" to next track"
            case "previous":
                scriptCmd = appName == "VLC" ? "tell application \"VLC\" to previous" : "tell application \"\(appName)\" to previous track"
            case "seek_forward":
                if appName == "Music" || appName == "Spotify" {
                    scriptCmd = "tell application \"\(appName)\" to set player position to (player position + \(seconds))"
                } else {
                    scriptCmd = "tell application \"VLC\" to step forward"
                }
            case "seek_backward":
                if appName == "Music" || appName == "Spotify" {
                    scriptCmd = "tell application \"\(appName)\" to set player position to (max({0, (player position - \(seconds))}))"
                } else {
                    scriptCmd = "tell application \"VLC\" to step backward"
                }
            default:
                return nil
            }
            let (code, _, _) = run(scriptCmd)
            if code == 0 { return appName }
        }

        // 2. Background browser video control (Chrome / Brave / Arc / Safari) WITHOUT switching windows!
        let jsAction: String
        switch command {
        case "playpause":
            if mode == "pause" {
                jsAction = "var v=document.querySelector('video,audio'); if(v){v.pause(); 'OK';}"
            } else if mode == "play" {
                jsAction = "var v=document.querySelector('video,audio'); if(v){v.play(); 'OK';}"
            } else {
                jsAction = "var v=document.querySelector('video,audio'); if(v){if(v.paused){v.play();}else{v.pause();} 'OK';}"
            }
        case "seek_forward":
            jsAction = "var v=document.querySelector('video,audio'); if(v){v.currentTime+=\(seconds); 'OK';}"
        case "seek_backward":
            jsAction = "var v=document.querySelector('video,audio'); if(v){v.currentTime=Math.max(0,v.currentTime-\(seconds)); 'OK';}"
        case "next":
            jsAction = "var b=document.querySelector('.ytp-next-button'); if(b){b.click(); 'OK';}"
        case "previous":
            jsAction = "window.history.back(); 'OK';"
        default:
            jsAction = ""
        }
        let escapedJS = jsAction.replacingOccurrences(of: "\"", with: "\\\"")
        for browser in ["Google Chrome", "Brave Browser", "Arc"] where running.contains(browser) {
            let script = """
            tell application "\(browser)"
                repeat with w in windows
                    repeat with t in tabs of w
                        if (URL of t contains "youtube.com" or URL of t contains "youtu.be" or URL of t contains "spotify.com" or URL of t contains "music.") then
                            set res to execute t javascript "\(escapedJS)"
                            if res is "OK" then return "\(browser)"
                        end if
                    end repeat
                end repeat
            end tell
            """
            let (code, out, _) = run(script)
            if code == 0 && out.contains(browser) { return browser }
        }
        if running.contains("Safari") {
            let script = """
            tell application "Safari"
                repeat with d in documents
                    if (URL of d contains "youtube.com" or URL of d contains "youtu.be" or URL of d contains "spotify.com") then
                        set res to do JavaScript "\(escapedJS)" in d
                        if res is "OK" then return "Safari"
                    end if
                end repeat
            end tell
            """
            let (code, out, _) = run(script)
            if code == 0 && out.contains("Safari") { return "Safari" }
        }
        return nil
    }

    static func analyzeActiveContext() -> [String: JSONValue] {
        let frontName = NSWorkspace.shared.frontmostApplication?.localizedName ?? "Unknown"
        let running = NSWorkspace.shared.runningApplications.compactMap { $0.localizedName }
        var playingDesc = "No background media detected"
        if running.contains("Google Chrome") {
            let (c, o, _) = run("tell application \"Google Chrome\" to get {title of active tab of front window, URL of active tab of front window}")
            if c == 0 && !o.isEmpty { playingDesc = "Chrome tab: \(o)" }
        } else if running.contains("Safari") {
            let (c, o, _) = run("tell application \"Safari\" to get name of front document")
            if c == 0 && !o.isEmpty { playingDesc = "Safari page: \(o)" }
        }
        for mApp in ["Music", "Spotify"] where running.contains(mApp) {
            let (c, o, _) = run("tell application \"\(mApp)\" to if player state is playing then return name of current track")
            if c == 0 && !o.isEmpty { playingDesc = "\(mApp) playing: \(o)" }
        }
        return [
            "front_app": .string(frontName),
            "media_summary": .string(playingDesc),
            "running_app_count": .int(running.count),
        ]
    }

    static func injectBrowserNumbersAndExtract(preferredBrowser: String = "") -> (items: [[String: String]], jsDisabled: Bool, browser: String, captcha: Bool) {
        let running = Set(NSWorkspace.shared.runningApplications.compactMap { $0.localizedName })
        var orderedBrowsers: [String] = ["Google Chrome", "Microsoft Edge", "Brave Browser", "Arc", "Vivaldi", "Safari"]
        let pl = preferredBrowser.lowercased()
        if pl.contains("safari") {
            orderedBrowsers = ["Safari", "Google Chrome", "Microsoft Edge", "Brave Browser", "Arc", "Vivaldi"]
        } else if pl.contains("edge") {
            orderedBrowsers = ["Microsoft Edge", "Google Chrome", "Brave Browser", "Arc", "Safari"]
        } else if pl.contains("brave") {
            orderedBrowsers = ["Brave Browser", "Google Chrome", "Microsoft Edge", "Arc", "Safari"]
        } else if pl.contains("arc") {
            orderedBrowsers = ["Arc", "Google Chrome", "Microsoft Edge", "Brave Browser", "Safari"]
        }
        let front = NSWorkspace.shared.frontmostApplication?.localizedName ?? ""
        if ["Google Chrome", "Microsoft Edge", "Brave Browser", "Arc", "Vivaldi", "Safari"].contains(front) {
            orderedBrowsers.removeAll { $0 == front }
            orderedBrowsers.insert(front, at: 0)
        }

        let js = """
        (function(){
          var href = String(location.href || '').toLowerCase();
          var bodyTxt = String((document.body && document.body.innerText) || '').slice(0, 1800).toLowerCase();
          if (href.indexOf('/sorry/') >= 0 || href.indexOf('accounts.google.com/signin') >= 0 ||
              document.querySelector('iframe[src*="recaptcha"], iframe[src*="hcaptcha"], iframe[src*="turnstile"], #captcha-form') ||
              bodyTxt.indexOf('verify you are human') >= 0 || bodyTxt.indexOf('unusual traffic from your computer') >= 0) {
            return 'CAPTCHA_OR_LOGIN';
          }
          ['.ytp-skip-ad-button', 'button[aria-label*="Skip ad"]', 'button[aria-label*="No thanks"]', 'button[aria-label*="Reject all"]'].forEach(function(sel){
            try { var b = document.querySelector(sel); if (b && b.offsetParent !== null) b.click(); } catch(e){}
          });
          document.querySelectorAll('.preet-num-badge').forEach(function(e){e.remove();});
          var sels = [
            'ytd-video-renderer a#video-title, ytd-rich-item-renderer a#video-title, ytd-compact-video-renderer a#video-title, a.yt-lockup-metadata-view-model__title, yt-lockup-view-model a[href*="watch"]',
            'div#search a h3, div#rso a h3, a[jsname] h3',
            'li.b_algo h2 a, article a[data-testid="result-title-a"]',
            'a[data-testid="internal-track-link"]',
            'main a[href], article a[href], a[href*="watch?v="]'
          ];
          var picks = [];
          var seen = {};
          for (var s = 0; s < sels.length && picks.length < 8; s++) {
            var list = document.querySelectorAll(sels[s]);
            for (var i = 0; i < list.length && picks.length < 8; i++) {
              var node = list[i];
              if (node.closest('[data-text-ad], ytd-ad-slot-renderer, ytd-promoted-sparkles-web-renderer, [aria-label*="Sponsored"], .ad-showing')) continue;
              var a = node.tagName === 'A' ? node : node.closest('a');
              if (!a || !a.href || a.href.indexOf('http') !== 0) continue;
              if (seen[a.href]) continue;
              var rect = node.getBoundingClientRect();
              if (rect.width < 18 || rect.height < 10 || rect.bottom < 0 || rect.top > window.innerHeight + 180) continue;
              var txt = (node.innerText || node.textContent || a.getAttribute('aria-label') || '').replace(/\\s+/g, ' ').trim();
              if (txt.length < 2) continue;
              seen[a.href] = true;
              var idx = picks.length + 1;
              var badge = document.createElement('span');
              badge.className = 'preet-num-badge';
              badge.textContent = String(idx);
              badge.setAttribute('style', 'display:inline-flex;align-items:center;justify-content:center;min-width:26px;height:26px;padding:0 7px;margin-right:8px;border-radius:999px;background:linear-gradient(135deg,#ff1744,#dc2626);color:#ffffff;border:2px solid #ffffff;font:900 13px/1 -apple-system,sans-serif;box-shadow:0 0 14px rgba(255,23,68,0.95);vertical-align:middle;z-index:999999;letter-spacing:0;');
              if (node.firstChild) { node.insertBefore(badge, node.firstChild); } else { node.appendChild(badge); }
              picks.push(idx + '|||' + txt.slice(0, 78).replace(/\\|\\|\\|/g, ' ') + '|||' + a.href);
            }
            if (picks.length >= 3) break;
          }
          return picks.join('\\n');
        })();
        """
        let oneLineJS = js.components(separatedBy: .newlines).map { $0.trimmingCharacters(in: .whitespaces) }.joined(separator: " ")
        let escapedJS = oneLineJS.replacingOccurrences(of: "\\", with: "\\\\").replacingOccurrences(of: "\"", with: "\\\"")

        var sawJsDisabled = false
        for attempt in 0..<2 {
            for browser in orderedBrowsers where running.contains(browser) {
                let script: String
                if browser == "Safari" {
                    script = "tell application \"Safari\" to do JavaScript \"\(escapedJS)\" in front document"
                } else {
                    script = "tell application \"\(browser)\" to execute active tab of front window javascript \"\(escapedJS)\""
                }
                let (code, out, err) = run(script)
                let errLow = err.lowercased()
                if errLow.contains("apple events") || errLow.contains("turned off") || errLow.contains("javascript") {
                    sawJsDisabled = true
                }
                if code == 0 && out.trimmingCharacters(in: .whitespacesAndNewlines) == "CAPTCHA_OR_LOGIN" {
                    PreetRedBadgeRegistry.shared.clear()
                    return ([], false, browser, true)
                }
                if code == 0 && !out.isEmpty {
                    var parsed: [[String: String]] = []
                    for line in out.components(separatedBy: .newlines) {
                        let parts = line.components(separatedBy: "|||")
                        if parts.count >= 3 {
                            parsed.append(["index": parts[0], "title": parts[1], "url": parts[2]])
                        }
                    }
                    if !parsed.isEmpty {
                        PreetRedBadgeRegistry.shared.clear()
                        return (parsed, false, browser, false)
                    }
                }
            }
            if attempt == 0 && !sawJsDisabled {
                Thread.sleep(forTimeInterval: 0.9)
            } else {
                break
            }
        }
        return ([], sawJsDisabled, orderedBrowsers.first(where: { running.contains($0) }) ?? "", false)
    }

    static func paginateBrowser(direction: String, preferredBrowser: String = "") -> (ok: Bool, browser: String, atEnd: Bool, hasNext: Bool) {
        let running = Set(NSWorkspace.shared.runningApplications.compactMap { $0.localizedName })
        let candidates = ["Google Chrome", "Microsoft Edge", "Brave Browser", "Arc", "Vivaldi", "Safari", "Firefox"]
        var ordered = candidates.filter { running.contains($0) }
        let pref = resolveMacAppName(preferredBrowser)
        if !pref.isEmpty, ordered.contains(pref) {
            ordered.removeAll { $0 == pref }
            ordered.insert(pref, at: 0)
        } else if let front = NSWorkspace.shared.frontmostApplication?.localizedName, ordered.contains(front) {
            ordered.removeAll { $0 == front }
            ordered.insert(front, at: 0)
        }
        let targetBrowser = ordered.first ?? ""
        let jsNext = """
        (function(){
          var dir = '\(direction)';
          var selectors = dir === 'previous'
            ? ['a#pnprev', 'a[aria-label*="Previous"]', 'a[rel="prev"]', 'button[aria-label*="Previous"]', 'a:contains("Previous")', 'button[class*="prev"]']
            : ['a#pnnext', 'a[aria-label*="Next"]', 'a[rel="next"]', 'button[aria-label*="Next"]', 'button[class*="next"]'];
          for (var s = 0; s < selectors.length; s++) {
            try {
              var el = document.querySelector(selectors[s]);
              if (el) { el.click(); return 'CLICKED'; }
            } catch(e){}
          }
          var links = document.querySelectorAll('a, button');
          var needle = dir === 'previous' ? /^(prev|previous|<|‹)$/i : /^(next|>|›|next page)$/i;
          for (var i = 0; i < links.length; i++) {
            var txt = (links[i].innerText || links[i].getAttribute('aria-label') || '').trim();
            if (needle.test(txt)) { links[i].click(); return 'CLICKED'; }
          }
          var delta = (dir === 'previous') ? -Math.round(window.innerHeight * 0.85) : Math.round(window.innerHeight * 0.85);
          window.scrollBy({top: delta, behavior: 'smooth'});
          var atEnd = (window.scrollY + window.innerHeight) >= (document.documentElement.scrollHeight - 40);
          return atEnd ? 'AT_END' : 'SCROLLED';
        })();
        """
        let oneLine = jsNext.components(separatedBy: .newlines).map { $0.trimmingCharacters(in: .whitespaces) }.joined(separator: " ")
        let escaped = oneLine.replacingOccurrences(of: "\\", with: "\\\\").replacingOccurrences(of: "\"", with: "\\\"")
        if !targetBrowser.isEmpty && targetBrowser != "Firefox" {
            let script = targetBrowser == "Safari"
                ? "tell application \"Safari\" to do JavaScript \"\(escaped)\" in front document"
                : "tell application \"\(targetBrowser)\" to execute active tab of front window javascript \"\(escaped)\""
            let (c, out, _) = run(script)
            if c == 0 {
                let res = out.trimmingCharacters(in: .whitespacesAndNewlines)
                return (true, targetBrowser, res == "AT_END", res == "CLICKED")
            }
        }
        // Fallback for Firefox or when JS Apple Events disabled: AX press Next/Previous or PageDown/PageUp
        let pressTitle = direction == "previous" ? "Previous" : "Next"
        if AXIsProcessTrusted() {
            if !targetBrowser.isEmpty, let app = NSWorkspace.shared.runningApplications.first(where: { $0.localizedName == targetBrowser }) {
                app.activate(options: [.activateIgnoringOtherApps])
                Thread.sleep(forTimeInterval: 0.15)
            }
            if findAndPressButton(named: pressTitle) {
                return (true, targetBrowser, false, true)
            }
            _ = MacMediaController.postKeyCombo(keyCode: direction == "previous" ? 116 : 121) // PageUp / PageDown
            return (true, targetBrowser.isEmpty ? "Browser" : targetBrowser, direction == "next", false)
        }
        return (false, targetBrowser, false, false)
    }

    static func checkBrowserPageEnd(preferredBrowser: String = "") -> (atEnd: Bool, browser: String) {
        let running = Set(NSWorkspace.shared.runningApplications.compactMap { $0.localizedName })
        let browsers = ["Google Chrome", "Microsoft Edge", "Brave Browser", "Arc", "Vivaldi", "Safari"]
        let front = NSWorkspace.shared.frontmostApplication?.localizedName ?? ""
        var ordered = browsers.filter { running.contains($0) }
        if !preferredBrowser.isEmpty {
            let res = resolveMacAppName(preferredBrowser)
            ordered.removeAll { $0 == res }; ordered.insert(res, at: 0)
        } else if ordered.contains(front) {
            ordered.removeAll { $0 == front }; ordered.insert(front, at: 0)
        }
        guard let b = ordered.first else { return (false, "") }
        let js = "(function(){ var atEnd = (window.scrollY + window.innerHeight) >= (document.documentElement.scrollHeight - 40); return atEnd ? 'END' : 'MID'; })();"
        let sc = b == "Safari"
            ? "tell application \"Safari\" to do JavaScript \"\(js)\" in front document"
            : "tell application \"\(b)\" to execute active tab of front window javascript \"\(js)\""
        let (c, out, _) = run(sc)
        return (c == 0 && out.trimmingCharacters(in: .whitespacesAndNewlines) == "END", b)
    }

    static func extractAXNumberedOverlay(preferredApp: String = "") -> (items: [[String: String]], targetAppName: String) {
        guard AXIsProcessTrusted() else { return ([], "") }
        let prefLow = preferredApp.lowercased()
        let running = NSWorkspace.shared.runningApplications
        var targetApp: NSRunningApplication?
        if !prefLow.isEmpty {
            let resolved = resolveMacAppName(preferredApp).lowercased()
            targetApp = running.first {
                let nm = ($0.localizedName ?? "").lowercased()
                return !(($0.bundleIdentifier ?? "").contains("com.hj.preet")) && (nm == resolved || nm.contains(prefLow))
            }
        }
        if targetApp == nil {
            if let f = NSWorkspace.shared.frontmostApplication, !(f.bundleIdentifier ?? "").contains("com.hj.preet") {
                targetApp = f
            } else {
                targetApp = running.first { $0.activationPolicy == .regular && !(($0.bundleIdentifier ?? "").contains("com.hj.preet")) && !$0.isHidden }
            }
        }
        guard let app = targetApp else { return ([], "") }
        let appName = app.localizedName ?? "App"
        let appElem = AXUIElementCreateApplication(app.processIdentifier)
        var winRef: AnyObject?
        if AXUIElementCopyAttributeValue(appElem, kAXFocusedWindowAttribute as CFString, &winRef) != .success {
            var winsRef: AnyObject?
            if AXUIElementCopyAttributeValue(appElem, kAXWindowsAttribute as CFString, &winsRef) == .success,
               let wins = winsRef as? [AXUIElement], let first = wins.first {
                winRef = first
            }
        }
        guard let rootWin = winRef else { return ([], appName) }
        let rootElem = rootWin as! AXUIElement

        var badges: [RedBadgeTarget] = []
        var seenCoords: [String] = []
        let screenHeight = Double(NSScreen.screens.first?.frame.height ?? NSScreen.main?.frame.height ?? 900)

        func getCGPoint(_ el: AXUIElement, _ attr: CFString) -> CGPoint? {
            var ref: AnyObject?
            guard AXUIElementCopyAttributeValue(el, attr, &ref) == .success, let val = ref else { return nil }
            var pt = CGPoint.zero
            if AXValueGetValue(val as! AXValue, .cgPoint, &pt) { return pt }
            return nil
        }

        func getCGSize(_ el: AXUIElement, _ attr: CFString) -> CGSize? {
            var ref: AnyObject?
            guard AXUIElementCopyAttributeValue(el, attr, &ref) == .success, let val = ref else { return nil }
            var sz = CGSize.zero
            if AXValueGetValue(val as! AXValue, .cgSize, &sz) { return sz }
            return nil
        }

        func findWebArea(_ el: AXUIElement, depth: Int) -> AXUIElement? {
            if depth > 7 { return nil }
            var rRef: AnyObject?
            AXUIElementCopyAttributeValue(el, kAXRoleAttribute as CFString, &rRef)
            if (rRef as? String) == "AXWebArea" { return el }
            var chRef: AnyObject?
            if AXUIElementCopyAttributeValue(el, kAXChildrenAttribute as CFString, &chRef) == .success,
               let children = chRef as? [AXUIElement] {
                for ch in children.prefix(32) {
                    if let found = findWebArea(ch, depth: depth + 1) { return found }
                }
            }
            return nil
        }

        let scanRoot = findWebArea(rootElem, depth: 0) ?? rootElem
        let isWebArea = (scanRoot !== rootElem)

        func walk(_ el: AXUIElement, depth: Int) {
            if depth > 10 || badges.count >= 8 { return }
            var roleRef: AnyObject?
            AXUIElementCopyAttributeValue(el, kAXRoleAttribute as CFString, &roleRef)
            let role = (roleRef as? String) ?? ""

            let wanted = isWebArea ? (role == "AXLink") : (role == "AXLink" || role == (kAXRowRole as String) || role == (kAXButtonRole as String) || role == (kAXCellRole as String))
            if wanted {
                if let pt = getCGPoint(el, kAXPositionAttribute as CFString),
                   let sz = getCGSize(el, kAXSizeAttribute as CFString),
                   sz.width >= 36, sz.height >= 16, pt.y >= 160, pt.y <= screenHeight - 30, pt.x >= 0 {
                    var tRef: AnyObject?
                    var dRef: AnyObject?
                    var uRef: AnyObject?
                    AXUIElementCopyAttributeValue(el, kAXTitleAttribute as CFString, &tRef)
                    AXUIElementCopyAttributeValue(el, kAXDescriptionAttribute as CFString, &dRef)
                    AXUIElementCopyAttributeValue(el, kAXURLAttribute as CFString, &uRef)
                    let txt = ((tRef as? String) ?? (dRef as? String) ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
                    let lowTxt = txt.lowercased()
                    if lowTxt == "ad" || lowTxt.hasPrefix("sponsored") || lowTxt == "skip ad" || lowTxt == "sign in" {
                        return
                    }
                    let urlStr = (uRef as? URL)?.absoluteString ?? (uRef as? String)
                    let bucket = "\(Int(pt.x / 24))_\(Int(pt.y / 22))"
                    if (!txt.isEmpty || urlStr != nil) && !seenCoords.contains(bucket) {
                        seenCoords.append(bucket)
                        let idx = badges.count + 1
                        let appKitY = screenHeight - Double(pt.y) - 28.0
                        badges.append(RedBadgeTarget(
                            index: idx,
                            title: (txt.isEmpty ? "Item \(idx)" : String(txt.prefix(75))),
                            x: max(12.0, Double(pt.x) - 34.0),
                            y: max(12.0, min(screenHeight - 36.0, appKitY)),
                            width: Double(sz.width),
                            height: Double(sz.height),
                            url: urlStr,
                            browser: appName,
                            element: el
                        ))
                        return
                    }
                }
            }

            var chRef: AnyObject?
            if AXUIElementCopyAttributeValue(el, kAXChildrenAttribute as CFString, &chRef) == .success,
               let children = chRef as? [AXUIElement] {
                for ch in children.prefix(48) {
                    walk(ch, depth: depth + 1)
                    if badges.count >= 8 { break }
                }
            }
        }

        walk(scanRoot, depth: 0)
        if !badges.isEmpty {
            PreetRedBadgeRegistry.shared.update(badges)
            let out = badges.map { b -> [String: String] in
                var d = ["index": "\(b.index)", "title": b.title, "browser": appName]
                if let u = b.url { d["url"] = u }
                return d
            }
            return (out, appName)
        }
        return ([], appName)
    }

    static func captureActiveTextForReader() -> (source: String, text: String, jsDisabled: Bool) {
        let running = Set(NSWorkspace.shared.runningApplications.compactMap { $0.localizedName })
        let front = NSWorkspace.shared.frontmostApplication
        let frontName = front?.localizedName ?? ""

        // 1. Frontmost AX selected text if Accessibility is granted and not PREET itself
        if AXIsProcessTrusted(), let f = front, !(f.bundleIdentifier ?? "").contains("com.hj.preet") {
            let appElem = AXUIElementCreateApplication(f.processIdentifier)
            var focusedRef: AnyObject?
            if AXUIElementCopyAttributeValue(appElem, kAXFocusedUIElementAttribute as CFString, &focusedRef) == .success,
               let focused = focusedRef {
                var selRef: AnyObject?
                if AXUIElementCopyAttributeValue(focused as! AXUIElement, kAXSelectedTextAttribute as CFString, &selRef) == .success,
                   let sel = selRef as? String, !sel.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                    return ("Selected text in \(frontName)", sel.trimmingCharacters(in: .whitespacesAndNewlines), false)
                }
            }
        }

        // 2. Preview front PDF document (via PDFKit!)
        if running.contains("Preview") && (frontName == "Preview" || !running.contains("Google Chrome") && !running.contains("Safari") || frontName.contains("PREET")) {
            let (code, path, _) = run("tell application \"Preview\" to get POSIX path of (file of document of front window)")
            let cleanPath = path.trimmingCharacters(in: .whitespacesAndNewlines)
            if code == 0, !cleanPath.isEmpty, let pdf = PDFDocument(url: URL(fileURLWithPath: cleanPath)) {
                var chunks: [String] = []
                let maxPages = min(pdf.pageCount, 12)
                for p in 0..<maxPages {
                    if let txt = pdf.page(at: p)?.string, !txt.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                        chunks.append(txt)
                    }
                    if chunks.joined(separator: " ").count >= 11000 { break }
                }
                let joined = String(chunks.joined(separator: " ").prefix(12000)).trimmingCharacters(in: .whitespacesAndNewlines)
                if !joined.isEmpty {
                    let docName = URL(fileURLWithPath: cleanPath).lastPathComponent
                    return ("PDF (\(docName))", joined, false)
                }
            }
        }

        // 3. Browser active page / selection (Chrome, Brave, Arc, Safari)
        let readJS = "(function(){ var s = window.getSelection ? String(window.getSelection()).trim() : ''; if(s && s.length > 2) return s.slice(0,12000); var m = document.querySelector('article, main, [role=\"main\"]'); var t = (m ? m.innerText : (document.body ? document.body.innerText : '')) || ''; return t.replace(/\\s+/g,' ').trim().slice(0,12000); })();"
        let escapedReadJS = readJS.replacingOccurrences(of: "\"", with: "\\\"")
        var browserOrder = ["Google Chrome", "Safari", "Brave Browser", "Arc"]
        if browserOrder.contains(frontName) {
            browserOrder.removeAll { $0 == frontName }
            browserOrder.insert(frontName, at: 0)
        }
        var sawJsDisabled = false
        for browser in browserOrder where running.contains(browser) {
            let script = browser == "Safari"
                ? "tell application \"Safari\" to do JavaScript \"\(escapedReadJS)\" in front document"
                : "tell application \"\(browser)\" to execute active tab of front window javascript \"\(escapedReadJS)\""
            let (code, out, err) = run(script)
            let errLow = err.lowercased()
            if errLow.contains("apple events") || errLow.contains("turned off") { sawJsDisabled = true }
            if code == 0 && !out.isEmpty {
                return ("\(browser) active page", out, false)
            }
        }

        // 4. TextEdit front document
        if running.contains("TextEdit") {
            let (code, out, _) = run("tell application \"TextEdit\" to get text of front document")
            if code == 0 && !out.isEmpty {
                return ("TextEdit", String(out.prefix(12000)), false)
            }
        }

        // 5. General Preview check even when Chrome is running
        if running.contains("Preview") && frontName == "Preview" {
            // already handled above, keep clean
        } else if running.contains("Preview") {
            let (code, path, _) = run("tell application \"Preview\" to get POSIX path of (file of document of front window)")
            let cleanPath = path.trimmingCharacters(in: .whitespacesAndNewlines)
            if code == 0, !cleanPath.isEmpty, let pdf = PDFDocument(url: URL(fileURLWithPath: cleanPath)) {
                var text = ""
                for p in 0..<min(pdf.pageCount, 8) {
                    if let s = pdf.page(at: p)?.string { text += " " + s }
                }
                let trimmed = String(text.trimmingCharacters(in: .whitespacesAndNewlines).prefix(12000))
                if !trimmed.isEmpty {
                    return ("PDF (\(URL(fileURLWithPath: cleanPath).lastPathComponent))", trimmed, false)
                }
            }
        }

        // 6. Clipboard fallback if user copied text
        if let clip = NSPasteboard.general.string(forType: .string)?.trimmingCharacters(in: .whitespacesAndNewlines),
           clip.count > 8 {
            return ("Clipboard", String(clip.prefix(12000)), sawJsDisabled)
        }

        return ("", "", sawJsDisabled)
    }
}

// MARK: - Camera Helper

final class MacPhotoCaptureHelper: NSObject, AVCapturePhotoCaptureDelegate {
    private let sem = DispatchSemaphore(value: 0)
    private var outputURL: URL?
    private var errorMsg: String?

    func capture(delaySeconds: Int, taskId: String) -> (Bool, String?, String?) {
        let status = AVCaptureDevice.authorizationStatus(for: .video)
        if status == .denied || status == .restricted {
            return (false, nil, "Sir, you haven't given me Camera permission to do that.")
        }
        if status == .notDetermined {
            let permSem = DispatchSemaphore(value: 0)
            var granted = false
            AVCaptureDevice.requestAccess(for: .video) { g in
                granted = g
                permSem.signal()
            }
            _ = permSem.wait(timeout: .now() + 20)
            if !granted {
                return (false, nil, "Sir, you haven't given me Camera permission to do that.")
            }
        }

        if delaySeconds > 0 {
            Thread.sleep(forTimeInterval: TimeInterval(min(delaySeconds, 30)))
        }

        guard let device = AVCaptureDevice.default(for: .video),
              let input = try? AVCaptureDeviceInput(device: device) else {
            return (false, nil, "Sir, I can't access the camera on this Mac.")
        }

        let session = AVCaptureSession()
        session.sessionPreset = .photo
        let photoOutput = AVCapturePhotoOutput()
        guard session.canAddInput(input), session.canAddOutput(photoOutput) else {
            return (false, nil, "Sir, I can't configure camera capture.")
        }
        session.addInput(input)
        session.addOutput(photoOutput)
        session.startRunning()
        Thread.sleep(forTimeInterval: 0.9)

        let pics = FileManager.default.urls(for: .picturesDirectory, in: .userDomainMask).first!
            .appendingPathComponent("PREET", isDirectory: true)
        try? FileManager.default.createDirectory(at: pics, withIntermediateDirectories: true)
        let dest = pics.appendingPathComponent("preet_photo_\(taskId).jpg")
        self.outputURL = dest

        let settings = AVCapturePhotoSettings()
        photoOutput.capturePhoto(with: settings, delegate: self)
        _ = sem.wait(timeout: .now() + 8)
        session.stopRunning()

        if let err = errorMsg {
            return (false, nil, err)
        }
        if FileManager.default.fileExists(atPath: dest.path) {
            return (true, dest.path, nil)
        }
        return (false, nil, "Sir, photo capture failed.")
    }

    func photoOutput(_ output: AVCapturePhotoOutput, didFinishProcessingPhoto photo: AVCapturePhoto, error: Error?) {
        defer { sem.signal() }
        if let error = error {
            self.errorMsg = error.localizedDescription
            return
        }
        guard let data = photo.fileDataRepresentation(), let url = outputURL else {
            self.errorMsg = "Empty photo data."
            return
        }
        do {
            try data.write(to: url)
        } catch {
            self.errorMsg = error.localizedDescription
        }
    }
}

// MARK: - Accessibility Button Finder

func findAndPressButton(named target: String) -> Bool {
    guard let frontApp = NSWorkspace.shared.frontmostApplication else { return false }
    let appElem = AXUIElementCreateApplication(frontApp.processIdentifier)
    let lowTarget = target.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()

    func search(_ element: AXUIElement, depth: Int) -> Bool {
        if depth > 6 { return false }
        var roleRef: AnyObject?
        AXUIElementCopyAttributeValue(element, kAXRoleAttribute as CFString, &roleRef)
        let role = (roleRef as? String) ?? ""

        if role == kAXButtonRole as String || role == kAXMenuItemRole as String || role == "AXLink" {
            var titleRef: AnyObject?
            var descRef: AnyObject?
            AXUIElementCopyAttributeValue(element, kAXTitleAttribute as CFString, &titleRef)
            AXUIElementCopyAttributeValue(element, kAXDescriptionAttribute as CFString, &descRef)
            let title = ((titleRef as? String) ?? "").lowercased()
            let desc = ((descRef as? String) ?? "").lowercased()
            if (!title.isEmpty && title.contains(lowTarget)) || (!desc.isEmpty && desc.contains(lowTarget)) {
                return AXUIElementPerformAction(element, kAXPressAction as CFString) == .success
            }
        }

        var childrenRef: AnyObject?
        if AXUIElementCopyAttributeValue(element, kAXChildrenAttribute as CFString, &childrenRef) == .success,
           let children = childrenRef as? [AXUIElement] {
            for child in children.prefix(40) {
                if search(child, depth: depth + 1) { return true }
            }
        }
        return false
    }

    return search(appElem, depth: 0)
}

// MARK: - App Name Resolver & Permission Helpers

let appAliasMap: [String: String] = [
    "chrome": "Google Chrome",
    "google chrome": "Google Chrome",
    "edge": "Microsoft Edge",
    "microsoft edge": "Microsoft Edge",
    "brave": "Brave Browser",
    "brave browser": "Brave Browser",
    "arc": "Arc",
    "firefox": "Firefox",
    "vivaldi": "Vivaldi",
    "opera": "Opera",
    "vscode": "Visual Studio Code",
    "vs code": "Visual Studio Code",
    "settings": "System Settings",
    "system settings": "System Settings",
    "finder": "Finder",
    "safari": "Safari",
    "notes": "Notes",
    "terminal": "Terminal",
    "calculator": "Calculator",
    "music": "Music",
    "spotify": "Spotify",
    "vlc": "VLC",
    "mail": "Mail",
    "messages": "Messages",
    "calendar": "Calendar",
    "preview": "Preview"
]

func resolveMacAppName(_ raw: String) -> String {
    let key = raw.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
    return appAliasMap[key] ?? raw.trimmingCharacters(in: .whitespacesAndNewlines)
}

func resolveHostAppURL() -> URL? {
    let exePath = Bundle.main.bundleURL.path
    if let range = exePath.range(of: ".app") {
        let candidate = String(exePath[..<range.upperBound])
        if FileManager.default.fileExists(atPath: candidate) {
            return URL(fileURLWithPath: candidate)
        }
    }
    let std = "/Applications/HJ-PREET.app"
    if FileManager.default.fileExists(atPath: std) {
        return URL(fileURLWithPath: std)
    }
    return nil
}

@discardableResult
func openPermissionPath(_ pane: String, revealApp: Bool = false) -> (opened: Bool, appPath: String?) {
    let p = pane.lowercased()
    let appURL = resolveHostAppURL()
    if revealApp, let u = appURL {
        NSWorkspace.shared.activateFileViewerSelecting([u])
    }
    let urlStr: String
    switch p {
    case "camera":
        urlStr = "x-apple.systempreferences:com.apple.preference.security?Privacy_Camera"
    case "microphone", "mic":
        urlStr = "x-apple.systempreferences:com.apple.preference.security?Privacy_Microphone"
    case "voices", "spoken_content", "speech":
        urlStr = "x-apple.systempreferences:com.apple.SpokenContent-Settings.extension"
    default:
        let opts = [kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: true] as CFDictionary
        _ = AXIsProcessTrustedWithOptions(opts)
        urlStr = "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"
    }
    if let url = URL(string: urlStr) {
        return (NSWorkspace.shared.open(url), appURL?.path)
    }
    return (false, appURL?.path)
}

func accessibilityDeniedResponse(taskId: String, message: String, autoOpen: Bool = false) -> AgentResponse {
    var data: [String: JSONValue] = ["settings_pane": .string("Privacy_Accessibility")]
    if autoOpen {
        let (_, appPath) = openPermissionPath("accessibility", revealApp: false)
        if let ap = appPath { data["app_path"] = .string(ap) }
    } else if let ap = resolveHostAppURL()?.path {
        data["app_path"] = .string(ap)
    }
    return AgentResponse(task_id: taskId, status: "permission_denied", verified: false, message: message, data: data, error_code: "ACCESSIBILITY_REQUIRED")
}

func checkPermissions() -> [String: JSONValue] {
    let axTrusted = AXIsProcessTrusted()
    return [
        "accessibility": .string(axTrusted ? "granted" : "permission_needed"),
        "app_control": .string("granted"),
        "media_control": .string(axTrusted ? "granted" : "permission_needed"),
        "audio_control": .string("granted"),
        "approved_folders": .string("granted"),
        "system_status": .string("granted")
    ]
}

// MARK: - Execution Router

func executeAction(_ action: AgentAction) -> AgentResponse {
    let iso = ISO8601DateFormatter()
    iso.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
    if let exp = iso.date(from: action.expires_at) ?? ISO8601DateFormatter().date(from: action.expires_at),
       Date() > exp {
        return AgentResponse(task_id: action.task_id, status: "failed", verified: false, message: "Action expired.", data: [:], error_code: "EXPIRED")
    }

    switch action.capability {
    case "permission.open_settings":
        let pane = (action.parameters["pane"]?.stringVal ?? "accessibility").lowercased()
        let reveal = action.parameters["reveal_app"]?.boolVal ?? (pane == "accessibility")
        let (ok, appPath) = openPermissionPath(pane, revealApp: reveal)
        var data: [String: JSONValue] = ["pane": .string(pane)]
        if let ap = appPath { data["app_path"] = .string(ap) }
        return AgentResponse(task_id: action.task_id, status: ok ? "succeeded" : "failed", verified: ok, message: ok ? "Opened exact macOS \(pane) settings path, Sir." : "Could not open System Settings.", data: data, error_code: ok ? nil : "SETTINGS_OPEN_FAILED")

    case "media.play_pause":
        let mode = action.parameters["mode"]?.stringVal ?? "toggle"
        if let app = MacOsascriptHelper.controlRunningMusicApp(command: "playpause", mode: mode) {
            return AgentResponse(task_id: action.task_id, status: "succeeded", verified: true, message: "Toggled play/pause in \(app) without switching windows.", data: ["app": .string(app)], error_code: nil)
        }
        if !AXIsProcessTrusted() {
            return accessibilityDeniedResponse(taskId: action.task_id, message: "Please confirm HJ-PREET is enabled in System Settings -> Accessibility for system-wide media keys, Sir.", autoOpen: action.parameters["auto_open"]?.boolVal ?? false)
        }
        let ok = MacMediaController.playPause()
        return AgentResponse(task_id: action.task_id, status: ok ? "succeeded" : "failed", verified: ok, message: ok ? "Media play/pause toggled on macOS." : "Failed media play/pause.", data: [:], error_code: ok ? nil : "MEDIA_KEY_ERROR")

    case "media.next":
        let cnt = max(1, min(20, action.parameters["count"]?.intVal ?? 1))
        if let app = MacOsascriptHelper.controlRunningMusicApp(command: "next") {
            if cnt > 1 {
                for _ in 1..<cnt {
                    Thread.sleep(forTimeInterval: 0.15)
                    _ = MacOsascriptHelper.controlRunningMusicApp(command: "next")
                }
            }
            return AgentResponse(task_id: action.task_id, status: "succeeded", verified: true, message: "Skipped next \(cnt) time(s) in \(app) without switching windows.", data: ["app": .string(app), "count": .int(cnt)], error_code: nil)
        }
        guard AXIsProcessTrusted() else {
            return AgentResponse(task_id: action.task_id, status: "permission_denied", verified: false, message: "Accessibility permission needed for media next key.", data: [:], error_code: "ACCESSIBILITY_REQUIRED")
        }
        var ok = true
        for i in 0..<cnt {
            if !MacMediaController.nextTrack() { ok = false }
            if i + 1 < cnt { Thread.sleep(forTimeInterval: 0.14) }
        }
        return AgentResponse(task_id: action.task_id, status: ok ? "succeeded" : "failed", verified: ok, message: ok ? "Skipped next \(cnt) time(s)." : "Failed.", data: [:], error_code: ok ? nil : "MEDIA_KEY_ERROR")

    case "media.previous":
        let cnt = max(1, min(20, action.parameters["count"]?.intVal ?? 1))
        if let app = MacOsascriptHelper.controlRunningMusicApp(command: "previous") {
            if cnt > 1 {
                for _ in 1..<cnt {
                    Thread.sleep(forTimeInterval: 0.15)
                    _ = MacOsascriptHelper.controlRunningMusicApp(command: "previous")
                }
            }
            return AgentResponse(task_id: action.task_id, status: "succeeded", verified: true, message: "Returned previous \(cnt) time(s) in \(app) without switching windows.", data: ["app": .string(app), "count": .int(cnt)], error_code: nil)
        }
        guard AXIsProcessTrusted() else {
            return AgentResponse(task_id: action.task_id, status: "permission_denied", verified: false, message: "Accessibility permission needed for media previous key.", data: [:], error_code: "ACCESSIBILITY_REQUIRED")
        }
        var ok = true
        for i in 0..<cnt {
            if !MacMediaController.prevTrack() { ok = false }
            if i + 1 < cnt { Thread.sleep(forTimeInterval: 0.14) }
        }
        return AgentResponse(task_id: action.task_id, status: ok ? "succeeded" : "failed", verified: ok, message: ok ? "Returned previous \(cnt) time(s)." : "Failed.", data: [:], error_code: ok ? nil : "MEDIA_KEY_ERROR")

    case "media.seek_forward":
        let secs = action.parameters["seconds"]?.intVal ?? 10
        if let app = MacOsascriptHelper.controlRunningMusicApp(command: "seek_forward", seconds: secs) {
            return AgentResponse(task_id: action.task_id, status: "succeeded", verified: true, message: "Skipped forward \(secs)s in \(app) without switching windows.", data: ["app": .string(app), "seconds": .int(secs)], error_code: nil)
        }
        guard AXIsProcessTrusted() else {
            return AgentResponse(task_id: action.task_id, status: "permission_denied", verified: false, message: "Accessibility permission needed for media seek forward.", data: [:], error_code: "ACCESSIBILITY_REQUIRED")
        }
        let cnt = max(1, min(12, action.parameters["count"]?.intVal ?? 1))
        var ok = true
        for i in 0..<cnt {
            if !MacMediaController.seekForward() { ok = false }
            if i + 1 < cnt { Thread.sleep(forTimeInterval: 0.12) }
        }
        return AgentResponse(task_id: action.task_id, status: ok ? "succeeded" : "failed", verified: ok, message: ok ? "Media seeked forward \(secs)s." : "Failed.", data: [:], error_code: ok ? nil : "MEDIA_KEY_ERROR")

    case "media.seek_backward":
        let secs = action.parameters["seconds"]?.intVal ?? 10
        if let app = MacOsascriptHelper.controlRunningMusicApp(command: "seek_backward", seconds: secs) {
            return AgentResponse(task_id: action.task_id, status: "succeeded", verified: true, message: "Rewound \(secs)s in \(app) without switching windows.", data: ["app": .string(app), "seconds": .int(secs)], error_code: nil)
        }
        guard AXIsProcessTrusted() else {
            return AgentResponse(task_id: action.task_id, status: "permission_denied", verified: false, message: "Accessibility permission needed for media seek backward.", data: [:], error_code: "ACCESSIBILITY_REQUIRED")
        }
        let cnt = max(1, min(12, action.parameters["count"]?.intVal ?? 1))
        var ok = true
        for i in 0..<cnt {
            if !MacMediaController.seekBackward() { ok = false }
            if i + 1 < cnt { Thread.sleep(forTimeInterval: 0.12) }
        }
        return AgentResponse(task_id: action.task_id, status: ok ? "succeeded" : "failed", verified: ok, message: ok ? "Media rewound \(secs)s." : "Failed.", data: [:], error_code: ok ? nil : "MEDIA_KEY_ERROR")

    case "audio.get_volume":
        if let v = MacOsascriptHelper.getVolume() {
            return AgentResponse(task_id: action.task_id, status: "succeeded", verified: true, message: "Current macOS volume is \(v)%.", data: ["actual_level": .int(v)], error_code: nil)
        }
        return AgentResponse(task_id: action.task_id, status: "failed", verified: false, message: "Could not read volume.", data: [:], error_code: "AUDIO_READ_ERROR")

    case "audio.set_volume":
        let lvl = action.parameters["level"]?.intVal ?? 50
        if let actual = MacOsascriptHelper.setVolume(lvl) {
            return AgentResponse(task_id: action.task_id, status: "succeeded", verified: true, message: "Volume set to \(actual)%.", data: ["actual_level": .int(actual)], error_code: nil)
        }
        return AgentResponse(task_id: action.task_id, status: "failed", verified: false, message: "Could not set volume.", data: [:], error_code: "AUDIO_WRITE_ERROR")

    case "audio.volume_up":
        let step = action.parameters["step"]?.intVal ?? 10
        let curr = MacOsascriptHelper.getVolume() ?? 50
        if let actual = MacOsascriptHelper.setVolume(curr + step) {
            return AgentResponse(task_id: action.task_id, status: "succeeded", verified: true, message: "Volume increased to \(actual)%.", data: ["actual_level": .int(actual)], error_code: nil)
        }
        return AgentResponse(task_id: action.task_id, status: "failed", verified: false, message: "Could not increase volume.", data: [:], error_code: "AUDIO_WRITE_ERROR")

    case "audio.volume_down":
        let step = action.parameters["step"]?.intVal ?? 10
        let curr = MacOsascriptHelper.getVolume() ?? 50
        if let actual = MacOsascriptHelper.setVolume(curr - step) {
            return AgentResponse(task_id: action.task_id, status: "succeeded", verified: true, message: "Volume decreased to \(actual)%.", data: ["actual_level": .int(actual)], error_code: nil)
        }
        return AgentResponse(task_id: action.task_id, status: "failed", verified: false, message: "Could not decrease volume.", data: [:], error_code: "AUDIO_WRITE_ERROR")

    case "audio.mute":
        let muted = action.parameters["muted"]?.boolVal ?? true
        let ok = MacOsascriptHelper.setMute(muted)
        return AgentResponse(task_id: action.task_id, status: ok ? "succeeded" : "failed", verified: ok, message: ok ? (muted ? "Audio muted." : "Audio unmuted.") : "Failed to change mute.", data: ["muted": .bool(muted)], error_code: ok ? nil : "AUDIO_MUTE_ERROR")

    case "app.open", "app.switch":
        let rawName = action.parameters["app_name"]?.stringVal ?? ""
        let cleanName = resolveMacAppName(rawName)
        guard !cleanName.isEmpty else {
            return AgentResponse(task_id: action.task_id, status: "failed", verified: false, message: "Missing app_name.", data: [:], error_code: "INVALID_PARAMETERS")
        }
        // Smart folder resolution for Desktop / Documents / Downloads / PREET folders
        let fm = FileManager.default
        let home = fm.homeDirectoryForCurrentUser
        let lowClean = cleanName.lowercased()
        let folderShortcuts: [String: URL] = [
            "desktop": home.appendingPathComponent("Desktop"),
            "desktop folder": home.appendingPathComponent("Desktop"),
            "downloads": home.appendingPathComponent("Downloads"),
            "downloads folder": home.appendingPathComponent("Downloads"),
            "documents": home.appendingPathComponent("Documents"),
            "documents folder": home.appendingPathComponent("Documents"),
            "pictures": home.appendingPathComponent("Pictures"),
            "applications": URL(fileURLWithPath: "/Applications"),
            "preet folder": home.appendingPathComponent("Desktop/PREET"),
            "preet": home.appendingPathComponent("Desktop/PREET")
        ]
        if let dirUrl = folderShortcuts[lowClean], fm.fileExists(atPath: dirUrl.path) {
            let ok = NSWorkspace.shared.open(dirUrl)
            return AgentResponse(task_id: action.task_id, status: ok ? "succeeded" : "failed", verified: ok, message: ok ? "Opened \(dirUrl.lastPathComponent) folder in Finder." : "Could not open folder.", data: ["path": .string(dirUrl.path)], error_code: ok ? nil : "FOLDER_OPEN_FAILED")
        }
        for rootDir in [home.appendingPathComponent("Desktop"), home.appendingPathComponent("Documents"), home.appendingPathComponent("Downloads")] {
            let candidate = rootDir.appendingPathComponent(cleanName)
            let stripped = rootDir.appendingPathComponent(lowClean.replacingOccurrences(of: " folder", with: "").trimmingCharacters(in: .whitespaces))
            if fm.fileExists(atPath: candidate.path) {
                let ok = NSWorkspace.shared.open(candidate)
                return AgentResponse(task_id: action.task_id, status: ok ? "succeeded" : "failed", verified: ok, message: ok ? "Opened \(candidate.lastPathComponent)." : "Could not open.", data: ["path": .string(candidate.path)], error_code: ok ? nil : "FOLDER_OPEN_FAILED")
            }
            if !lowClean.hasSuffix("store"), fm.fileExists(atPath: stripped.path) {
                let ok = NSWorkspace.shared.open(stripped)
                return AgentResponse(task_id: action.task_id, status: ok ? "succeeded" : "failed", verified: ok, message: ok ? "Opened \(stripped.lastPathComponent)." : "Could not open.", data: ["path": .string(stripped.path)], error_code: ok ? nil : "FOLDER_OPEN_FAILED")
            }
        }
        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: "/usr/bin/open")
        proc.arguments = ["-a", cleanName]
        do {
            try proc.run()
            proc.waitUntilExit()
            let ok = proc.terminationStatus == 0
            if !ok {
                let webAliases: [String: String] = [
                    "youtube": "https://www.youtube.com",
                    "whatsapp": "https://web.whatsapp.com",
                    "instagram": "https://www.instagram.com",
                    "gmail": "https://mail.google.com",
                    "chatgpt": "https://chatgpt.com",
                    "gemini": "https://gemini.google.com",
                    "claude": "https://claude.ai",
                    "github": "https://github.com",
                    "google": "https://www.google.com",
                    "netflix": "https://www.netflix.com",
                    "spotify": "https://open.spotify.com"
                ]
                if let urlStr = webAliases[lowClean], let url = URL(string: urlStr), NSWorkspace.shared.open(url) {
                    return AgentResponse(task_id: action.task_id, status: "succeeded", verified: true, message: "Opened \(cleanName) in browser, Sir.", data: ["url": .string(urlStr)], error_code: nil)
                }
            }
            return AgentResponse(
                task_id: action.task_id,
                status: ok ? "succeeded" : "failed",
                verified: ok,
                message: ok ? "Opened \(cleanName) on macOS." : "Could not find or launch app '\(cleanName)'.",
                data: ["app_name": .string(cleanName)],
                error_code: ok ? nil : "APP_LAUNCH_FAILED"
            )
        } catch {
            return AgentResponse(task_id: action.task_id, status: "failed", verified: false, message: error.localizedDescription, data: [:], error_code: "APP_LAUNCH_FAILED")
        }

    case "app.close":
        let rawName = action.parameters["app_name"]?.stringVal ?? ""
        let cleanName = resolveMacAppName(rawName)
        let matches = NSWorkspace.shared.runningApplications.filter {
            ($0.localizedName ?? "").localizedCaseInsensitiveCompare(cleanName) == .orderedSame
                || ($0.localizedName ?? "").localizedCaseInsensitiveContains(rawName.trimmingCharacters(in: .whitespacesAndNewlines))
        }
        guard !matches.isEmpty else {
            return AgentResponse(task_id: action.task_id, status: "failed", verified: false, message: "App '\(cleanName)' is not currently running.", data: [:], error_code: "APP_NOT_RUNNING")
        }
        var closed = true
        for app in matches {
            if !app.terminate() { closed = false }
        }
        return AgentResponse(task_id: action.task_id, status: closed ? "succeeded" : "failed", verified: closed, message: closed ? "Closed \(cleanName)." : "Could not terminate \(cleanName).", data: ["app_name": .string(cleanName)], error_code: closed ? nil : "APP_CLOSE_FAILED")

    case "browser.back":
        if AXIsProcessTrusted() {
            let ok = MacMediaController.postKeyCombo(keyCode: 33, flags: .maskCommand)
            return AgentResponse(task_id: action.task_id, status: ok ? "succeeded" : "failed", verified: ok, message: ok ? "Browser navigated back." : "Failed browser back.", data: [:], error_code: ok ? nil : "INPUT_ERROR")
        }
        let (codeB, _, _) = MacOsascriptHelper.run("tell application \"Google Chrome\" to go back active tab of front window")
        if codeB == 0 {
            return AgentResponse(task_id: action.task_id, status: "succeeded", verified: true, message: "Browser navigated back.", data: [:], error_code: nil)
        }
        let (codeSB, _, _) = MacOsascriptHelper.run("tell application \"Safari\" to do JavaScript \"history.back()\" in front document")
        if codeSB == 0 {
            return AgentResponse(task_id: action.task_id, status: "succeeded", verified: true, message: "Safari navigated back.", data: [:], error_code: nil)
        }
        return AgentResponse(task_id: action.task_id, status: "permission_denied", verified: false, message: "Accessibility permission required for browser navigation.", data: [:], error_code: "ACCESSIBILITY_REQUIRED")

    case "browser.forward":
        if AXIsProcessTrusted() {
            let ok = MacMediaController.postKeyCombo(keyCode: 30, flags: .maskCommand)
            return AgentResponse(task_id: action.task_id, status: ok ? "succeeded" : "failed", verified: ok, message: ok ? "Browser navigated forward." : "Failed browser forward.", data: [:], error_code: ok ? nil : "INPUT_ERROR")
        }
        let (codeF, _, _) = MacOsascriptHelper.run("tell application \"Google Chrome\" to go forward active tab of front window")
        if codeF == 0 {
            return AgentResponse(task_id: action.task_id, status: "succeeded", verified: true, message: "Browser navigated forward.", data: [:], error_code: nil)
        }
        let (codeSF, _, _) = MacOsascriptHelper.run("tell application \"Safari\" to do JavaScript \"history.forward()\" in front document")
        if codeSF == 0 {
            return AgentResponse(task_id: action.task_id, status: "succeeded", verified: true, message: "Safari navigated forward.", data: [:], error_code: nil)
        }
        return AgentResponse(task_id: action.task_id, status: "permission_denied", verified: false, message: "Accessibility permission required for browser navigation.", data: [:], error_code: "ACCESSIBILITY_REQUIRED")

    case "browser.refresh":
        if AXIsProcessTrusted() {
            let ok = MacMediaController.postKeyCombo(keyCode: 15, flags: .maskCommand)
            return AgentResponse(task_id: action.task_id, status: ok ? "succeeded" : "failed", verified: ok, message: ok ? "Browser refreshed." : "Failed browser refresh.", data: [:], error_code: ok ? nil : "INPUT_ERROR")
        }
        let (codeR, _, _) = MacOsascriptHelper.run("tell application \"Google Chrome\" to reload active tab of front window")
        if codeR == 0 {
            return AgentResponse(task_id: action.task_id, status: "succeeded", verified: true, message: "Browser refreshed.", data: [:], error_code: nil)
        }
        let (codeSR, _, _) = MacOsascriptHelper.run("tell application \"Safari\" to do JavaScript \"location.reload()\" in front document")
        if codeSR == 0 {
            return AgentResponse(task_id: action.task_id, status: "succeeded", verified: true, message: "Safari refreshed.", data: [:], error_code: nil)
        }
        return AgentResponse(task_id: action.task_id, status: "permission_denied", verified: false, message: "Accessibility permission required for browser refresh.", data: [:], error_code: "ACCESSIBILITY_REQUIRED")

    case "browser.search":
        let engine = (action.parameters["engine"]?.stringVal ?? "google").lowercased()
        let query = action.parameters["query"]?.stringVal ?? ""
        let reqApp = (action.parameters["app_name"]?.stringVal ?? "").lowercased()
        guard !query.isEmpty,
              let encoded = query.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) else {
            return AgentResponse(task_id: action.task_id, status: "failed", verified: false, message: "Missing search query.", data: [:], error_code: "INVALID_PARAMETERS")
        }
        let targetStr = engine == "youtube"
            ? "https://www.youtube.com/results?search_query=\(encoded)"
            : (engine == "spotify" ? "https://open.spotify.com/search/\(encoded)" : "https://www.google.com/search?q=\(encoded)")
        guard let url = URL(string: targetStr) else {
            return AgentResponse(task_id: action.task_id, status: "failed", verified: false, message: "Invalid search URL.", data: [:], error_code: "INVALID_URL")
        }
        PreetRedBadgeRegistry.shared.clear()
        var ok = false
        var launchedBrowser = ""
        if reqApp.contains("chrome") || reqApp.contains("safari") || reqApp.contains("edge") || reqApp.contains("brave") || reqApp.contains("arc") || reqApp.contains("firefox") {
            let bApp = resolveMacAppName(reqApp)
            launchedBrowser = bApp
            let p = Process()
            p.executableURL = URL(fileURLWithPath: "/usr/bin/open")
            p.arguments = ["-a", bApp, url.absoluteString]
            try? p.run()
            p.waitUntilExit()
            ok = (p.terminationStatus == 0)
        }
        if !ok { ok = NSWorkspace.shared.open(url) }
        var respData: [String: JSONValue] = ["url": .string(targetStr)]
        var msg = ok ? "Sir, results are ready." : "Sorry Sir, I can't do that."
        if ok {
            Thread.sleep(forTimeInterval: 1.9)
            let (items, jsDisabled, browserName, captcha) = MacOsascriptHelper.injectBrowserNumbersAndExtract(preferredBrowser: reqApp.isEmpty ? launchedBrowser : reqApp)
            if captcha {
                respData["captcha_detected"] = .bool(true)
                respData["browser"] = .string(browserName)
                msg = "Please check the screen, Sir."
            } else if !items.isEmpty {
                let encodedItems: [JSONValue] = items.map { item in
                    .object([
                        "index": .int(Int(item["index"] ?? "1") ?? 1),
                        "title": .string(item["title"] ?? "Result"),
                        "url": .string(item["url"] ?? ""),
                        "browser": .string(browserName)
                    ])
                }
                respData["browser_numbered_results"] = .array(encodedItems)
                respData["in_app_badges_active"] = .bool(true)
                respData["browser"] = .string(browserName)
                msg = "Sir, 1 to \(items.count) results are ready."
            } else {
                // Native Accessibility Fallback: overlay RED 1..8 circles directly over Chrome/Safari/Firefox links!
                let (axItems, axApp) = MacOsascriptHelper.extractAXNumberedOverlay(preferredApp: reqApp.isEmpty ? (browserName.isEmpty ? launchedBrowser : browserName) : reqApp)
                if !axItems.isEmpty {
                    let encodedItems: [JSONValue] = axItems.map { item in
                        var obj: [String: JSONValue] = [
                            "index": .int(Int(item["index"] ?? "1") ?? 1),
                            "title": .string(item["title"] ?? "Item"),
                            "browser": .string(axApp)
                        ]
                        if let u = item["url"] { obj["url"] = .string(u) }
                        return .object(obj)
                    }
                    respData["browser_numbered_results"] = .array(encodedItems)
                    respData["in_app_badges_active"] = .bool(true)
                    respData["browser"] = .string(axApp)
                    msg = "Sir, 1 to \(axItems.count) results are ready."
                } else if jsDisabled {
                    respData["in_app_badges_active"] = .bool(true)
                    respData["in_app_badges_js_disabled"] = .bool(true)
                    msg = "Opened search in \(browserName.isEmpty ? launchedBrowser : browserName). Please check the screen, Sir."
                }
            }
        }
        return AgentResponse(task_id: action.task_id, status: ok ? "succeeded" : "failed", verified: ok, message: msg, data: respData, error_code: ok ? nil : "URL_OPEN_FAILED")

    case "browser.show_numbers":
        if action.parameters["clear"]?.boolVal == true {
            PreetRedBadgeRegistry.shared.clear()
            return AgentResponse(task_id: action.task_id, status: "succeeded", verified: true, message: "Cleared red number badges from screen, Sir.", data: ["in_app_badges_active": .bool(false)], error_code: nil)
        }
        let (items, jsDisabled, browserName, captcha) = MacOsascriptHelper.injectBrowserNumbersAndExtract()
        if captcha {
            return AgentResponse(task_id: action.task_id, status: "succeeded", verified: true, message: "Please check the screen, Sir.", data: ["captcha_detected": .bool(true)], error_code: nil)
        }
        if !items.isEmpty {
            let encodedItems: [JSONValue] = items.map { item in
                .object([
                    "index": .int(Int(item["index"] ?? "1") ?? 1),
                    "title": .string(item["title"] ?? "Result"),
                    "url": .string(item["url"] ?? ""),
                    "browser": .string(browserName)
                ])
            }
            return AgentResponse(
                task_id: action.task_id,
                status: "succeeded",
                verified: true,
                message: "Sir, 1 to \(items.count) results are ready.",
                data: ["browser_numbered_results": .array(encodedItems), "in_app_badges_active": .bool(true), "browser": .string(browserName)],
                error_code: nil
            )
        }
        let (axItems, axApp) = MacOsascriptHelper.extractAXNumberedOverlay()
        if !axItems.isEmpty {
            let encodedItems: [JSONValue] = axItems.map { item in
                var obj: [String: JSONValue] = [
                    "index": .int(Int(item["index"] ?? "1") ?? 1),
                    "title": .string(item["title"] ?? "Item"),
                    "browser": .string(axApp)
                ]
                if let u = item["url"] { obj["url"] = .string(u) }
                return .object(obj)
            }
            return AgentResponse(
                task_id: action.task_id,
                status: "succeeded",
                verified: true,
                message: "Sir, 1 to \(axItems.count) results are ready.",
                data: ["browser_numbered_results": .array(encodedItems), "in_app_badges_active": .bool(true), "browser": .string(axApp)],
                error_code: nil
            )
        }
        if jsDisabled {
            return AgentResponse(
                task_id: action.task_id,
                status: "permission_denied",
                verified: false,
                message: "Please check the screen, Sir.",
                data: ["in_app_badges_active": .bool(false), "in_app_badges_js_disabled": .bool(true)],
                error_code: "BROWSER_JS_APPLE_EVENTS_DISABLED"
            )
        }
        return AgentResponse(task_id: action.task_id, status: "failed", verified: false, message: "Sorry Sir, I can't do that.", data: ["in_app_badges_active": .bool(false)], error_code: "NO_RESULTS_FOUND")

    case "browser.select_result":
        let idx = action.parameters["index"]?.intVal ?? 1
        let urlParam = action.parameters["url"]?.stringVal ?? ""
        let prefBrowser = action.parameters["app_name"]?.stringVal ?? ""
        let openInNewTab = action.parameters["new_tab"]?.boolVal ?? false
        let cachedTarget = PreetRedBadgeRegistry.shared.target(at: idx)
        PreetRedBadgeRegistry.shared.clear()
        let chosenURL = cachedTarget?.url ?? urlParam
        let bName = !(cachedTarget?.browser ?? "").isEmpty ? (cachedTarget?.browser ?? "") : (prefBrowser.isEmpty ? "Google Chrome" : resolveMacAppName(prefBrowser))

        if openInNewTab, !chosenURL.isEmpty {
            let escUrl = chosenURL.replacingOccurrences(of: "\"", with: "\\\"")
            let tabScript: String
            if bName == "Safari" {
                tabScript = "tell application \"Safari\" to tell front window to make new tab with properties {URL:\"\(escUrl)\"}"
            } else {
                tabScript = "tell application \"\(bName)\" to make new tab at end of tabs of front window with properties {URL:\"\(escUrl)\"}"
            }
            let (cTab, _, _) = MacOsascriptHelper.run(tabScript)
            if cTab == 0 {
                return AgentResponse(task_id: action.task_id, status: "succeeded", verified: true, message: "Opened \(idx) in new tab, Sir.", data: ["url": .string(chosenURL)], error_code: nil)
            }
        }
        if let t = cachedTarget {
            if !openInNewTab, let el = t.element, AXUIElementPerformAction(el, kAXPressAction as CFString) == .success {
                return AgentResponse(task_id: action.task_id, status: "succeeded", verified: true, message: "Opened \(idx), Sir.", data: ["title": .string(t.title)], error_code: nil)
            }
            if let u = t.url, let urlObj = URL(string: u) {
                let ok = NSWorkspace.shared.open(urlObj)
                return AgentResponse(task_id: action.task_id, status: ok ? "succeeded" : "failed", verified: ok, message: ok ? "Opened \(idx), Sir." : "Sorry Sir, I can't do that.", data: ["url": .string(u)], error_code: ok ? nil : "URL_OPEN_FAILED")
            }
        }
        guard !urlParam.isEmpty, let url = URL(string: urlParam),
              let scheme = url.scheme?.lowercased(), (scheme == "http" || scheme == "https") else {
            return AgentResponse(task_id: action.task_id, status: "failed", verified: false, message: "Sorry Sir, I can't do that.", data: [:], error_code: "INVALID_INDEX")
        }
        var ok = false
        if !prefBrowser.isEmpty {
            let bApp = resolveMacAppName(prefBrowser)
            let p = Process()
            p.executableURL = URL(fileURLWithPath: "/usr/bin/open")
            p.arguments = ["-a", bApp, url.absoluteString]
            try? p.run()
            p.waitUntilExit()
            ok = (p.terminationStatus == 0)
        }
        if !ok { ok = NSWorkspace.shared.open(url) }
        return AgentResponse(task_id: action.task_id, status: ok ? "succeeded" : "failed", verified: ok, message: ok ? "Opened \(idx), Sir." : "Sorry Sir, I can't do that.", data: ["url": .string(urlParam)], error_code: ok ? nil : "URL_OPEN_FAILED")

    case "browser.paginate":
        let dir = (action.parameters["direction"]?.stringVal ?? "next").lowercased()
        let pref = action.parameters["browser"]?.stringVal ?? ""
        let (ok, bName, atEnd, _) = MacOsascriptHelper.paginateBrowser(direction: dir, preferredBrowser: pref)
        if !ok {
            return AgentResponse(task_id: action.task_id, status: "failed", verified: false, message: "Sorry Sir, I can't do that.", data: [:], error_code: "NO_BROWSER")
        }
        Thread.sleep(forTimeInterval: 1.0)
        var extraData: [String: JSONValue] = [
            "browser": .string(bName),
            "pagination_prompt": .bool(true),
            "keep_pagination": .bool(true),
            "pagination_stage": .string("ask_which"),
        ]
        let (reItems, _, _, _) = MacOsascriptHelper.injectBrowserNumbersAndExtract(preferredBrowser: bName)
        if !reItems.isEmpty {
            extraData["browser_numbered_results"] = .array(reItems.map { item in
                .object(["index": .int(Int(item["index"] ?? "1") ?? 1), "title": .string(item["title"] ?? "Result"), "url": .string(item["url"] ?? ""), "browser": .string(bName)])
            })
            extraData["in_app_badges_active"] = .bool(true)
        }
        let msg = dir == "previous"
            ? "Okay Sir, showing previous page."
            : (atEnd ? "Page is end, if you want I will show you next page." : "Okay Sir, I will show you.")
        extraData["spoken_reply"] = .string(msg)
        return AgentResponse(task_id: action.task_id, status: "succeeded", verified: true, message: msg, data: extraData, error_code: nil)

    case "browser.action":
        let act = (action.parameters["action"]?.stringVal ?? "new_tab").lowercased()
        let runningNames = Set(NSWorkspace.shared.runningApplications.compactMap { $0.localizedName })
        let knownBrowsers = ["Google Chrome", "Safari", "Microsoft Edge", "Brave Browser", "Arc", "Firefox", "Vivaldi"]
        var activeBrowser = knownBrowsers.first(where: { NSWorkspace.shared.frontmostApplication?.localizedName == $0 })
            ?? knownBrowsers.first(where: { runningNames.contains($0) })
            ?? "Google Chrome"
        if act == "downloads" && !runningNames.contains(activeBrowser) {
            let dl = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Downloads")
            _ = NSWorkspace.shared.open(dl)
            return AgentResponse(task_id: action.task_id, status: "succeeded", verified: true, message: "Opened Downloads, Sir.", data: [:], error_code: nil)
        }
        if let app = NSWorkspace.shared.runningApplications.first(where: { $0.localizedName == activeBrowser }) {
            app.activate(options: [.activateIgnoringOtherApps])
            Thread.sleep(forTimeInterval: 0.18)
        } else {
            let p = Process()
            p.executableURL = URL(fileURLWithPath: "/usr/bin/open")
            p.arguments = ["-a", activeBrowser]
            try? p.run(); p.waitUntilExit()
            Thread.sleep(forTimeInterval: 0.4)
        }
        guard AXIsProcessTrusted() else {
            return accessibilityDeniedResponse(taskId: action.task_id, message: "Enable Accessibility for browser shortcuts, Sir.", autoOpen: true)
        }
        var ok = false
        switch act {
        case "new_tab":
            ok = MacMediaController.postKeyCombo(keyCode: 17, flags: .maskCommand)
        case "close_tab":
            ok = MacMediaController.postKeyCombo(keyCode: 13, flags: .maskCommand)
        case "bookmarks":
            let flags: CGEventFlags = activeBrowser == "Safari" ? [.maskCommand, .maskAlternate] : [.maskCommand, .maskAlternate]
            ok = MacMediaController.postKeyCombo(keyCode: 11, flags: flags) // Cmd+Opt+B
        case "downloads":
            if activeBrowser == "Safari" {
                ok = MacMediaController.postKeyCombo(keyCode: 37, flags: [.maskCommand, .maskAlternate]) // Cmd+Opt+L
            } else {
                ok = MacMediaController.postKeyCombo(keyCode: 38, flags: [.maskCommand, .maskShift]) // Cmd+Shift+J
            }
        case "history":
            ok = MacMediaController.postKeyCombo(keyCode: 16, flags: .maskCommand) // Cmd+Y
        default:
            ok = false
        }
        let nice = act.replacingOccurrences(of: "_", with: " ")
        return AgentResponse(task_id: action.task_id, status: ok ? "succeeded" : "failed", verified: ok, message: ok ? "Opened \(nice) in \(activeBrowser), Sir." : "Couldn't run \(nice).", data: ["browser": .string(activeBrowser)], error_code: ok ? nil : "INPUT_ERROR")

    case "ui.in_app_command":
        let rawApp = action.parameters["app_name"]?.stringVal ?? ""
        let query = action.parameters["query"]?.stringVal ?? ""
        let targetApp = resolveMacAppName(rawApp)
        guard !targetApp.isEmpty, !query.isEmpty else {
            return AgentResponse(task_id: action.task_id, status: "failed", verified: false, message: "Missing app or query.", data: [:], error_code: "INVALID_PARAMETERS")
        }
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/usr/bin/open")
        p.arguments = ["-a", targetApp]
        try? p.run(); p.waitUntilExit()
        Thread.sleep(forTimeInterval: 0.45)
        guard AXIsProcessTrusted() else {
            return accessibilityDeniedResponse(taskId: action.task_id, message: "Enable Accessibility for in-app control, Sir.", autoOpen: true)
        }
        _ = MacMediaController.postKeyCombo(keyCode: 3, flags: .maskCommand) // Cmd+F inside app
        Thread.sleep(forTimeInterval: 0.18)
        let ok = MacMediaController.typeText(query, pressEnter: true)
        return AgentResponse(task_id: action.task_id, status: ok ? "succeeded" : "failed", verified: ok, message: ok ? "Searched '\(query)' in \(targetApp), Sir." : "Failed to search inside \(targetApp).", data: ["app_name": .string(targetApp)], error_code: ok ? nil : "INPUT_ERROR")

    case "reader.start":
        let (source, docText, jsDisabled) = MacOsascriptHelper.captureActiveTextForReader()
        if !docText.isEmpty {
            return AgentResponse(
                task_id: action.task_id,
                status: "succeeded",
                verified: true,
                message: "Captured text from \(source).",
                data: ["reader_text": .string(docText), "reader_source": .string(source)],
                error_code: nil
            )
        }
        if jsDisabled {
            return AgentResponse(
                task_id: action.task_id,
                status: "permission_denied",
                verified: false,
                message: "Enable View -> Developer -> Allow JavaScript from Apple Events in Chrome (or open PDF in Preview / select text) so I can read pages aloud, Sir.",
                data: [:],
                error_code: "BROWSER_JS_APPLE_EVENTS_DISABLED"
            )
        }
        return AgentResponse(task_id: action.task_id, status: "failed", verified: false, message: "No open PDF in Preview, active webpage, or copied text found to read, Sir.", data: [:], error_code: "NO_READABLE_CONTENT")

    case "browser.open_url":
        guard let urlStr = action.parameters["url"]?.stringVal,
              let url = URL(string: urlStr),
              let scheme = url.scheme?.lowercased(),
              scheme == "http" || scheme == "https" else {
            return AgentResponse(task_id: action.task_id, status: "failed", verified: false, message: "Invalid HTTP/HTTPS URL.", data: [:], error_code: "INVALID_URL")
        }
        let ok = NSWorkspace.shared.open(url)
        return AgentResponse(task_id: action.task_id, status: ok ? "succeeded" : "failed", verified: ok, message: ok ? "Opened \(urlStr)." : "Failed to open URL.", data: ["url": .string(urlStr)], error_code: ok ? nil : "URL_OPEN_FAILED")

    case "ui.scroll":
        let dir = (action.parameters["direction"]?.stringVal ?? "down").lowercased()
        let amt = max(8, action.parameters["amount"]?.intVal ?? 12)
        let cnt = max(1, min(20, action.parameters["count"]?.intVal ?? 1))
        let refreshNums = action.parameters["refresh_numbers"]?.boolVal ?? false
        if AXIsProcessTrusted() {
            var ok = true
            for i in 0..<cnt {
                if !MacMediaController.scroll(direction: dir, amount: amt) { ok = false }
                if i + 1 < cnt { Thread.sleep(forTimeInterval: 0.10) }
            }
            if ok && dir == "down" {
                let (atEnd, bName) = MacOsascriptHelper.checkBrowserPageEnd()
                if atEnd {
                    let endMsg = "Page is end, if you want I will show you next page."
                    return AgentResponse(
                        task_id: action.task_id,
                        status: "succeeded",
                        verified: true,
                        message: endMsg,
                        data: [
                            "count": .int(cnt),
                            "browser": .string(bName),
                            "pagination_prompt": .bool(true),
                            "pagination_stage": .string("ask_next"),
                            "spoken_reply": .string(endMsg)
                        ],
                        error_code: nil
                    )
                }
            }
            if ok && refreshNums {
                Thread.sleep(forTimeInterval: 0.25)
                let (reItems, _, bName, _) = MacOsascriptHelper.injectBrowserNumbersAndExtract()
                if !reItems.isEmpty {
                    let enc = reItems.map { item -> JSONValue in
                        .object(["index": .int(Int(item["index"] ?? "1") ?? 1), "title": .string(item["title"] ?? "Result"), "url": .string(item["url"] ?? ""), "browser": .string(bName)])
                    }
                    return AgentResponse(task_id: action.task_id, status: "succeeded", verified: true, message: "Sir, 1 to \(reItems.count) results are ready.", data: ["browser_numbered_results": .array(enc), "in_app_badges_active": .bool(true), "browser": .string(bName)], error_code: nil)
                }
                let (axItems, axApp) = MacOsascriptHelper.extractAXNumberedOverlay()
                if !axItems.isEmpty {
                    let enc = axItems.map { item -> JSONValue in
                        var obj: [String: JSONValue] = ["index": .int(Int(item["index"] ?? "1") ?? 1), "title": .string(item["title"] ?? "Item"), "browser": .string(axApp)]
                        if let u = item["url"] { obj["url"] = .string(u) }
                        return .object(obj)
                    }
                    return AgentResponse(task_id: action.task_id, status: "succeeded", verified: true, message: "Sir, 1 to \(axItems.count) results are ready.", data: ["browser_numbered_results": .array(enc), "in_app_badges_active": .bool(true), "browser": .string(axApp)], error_code: nil)
                }
            }
            return AgentResponse(task_id: action.task_id, status: ok ? "succeeded" : "failed", verified: ok, message: ok ? "Scrolled \(dir), Sir." : "Scroll failed.", data: ["count": .int(cnt)], error_code: ok ? nil : "SCROLL_ERROR")
        }
        let deltaY = (dir == "up") ? (-420 * cnt) : (420 * cnt)
        let deltaX = (dir == "left") ? (-360 * cnt) : ((dir == "right") ? (360 * cnt) : 0)
        let jsScroll = "window.scrollBy({left:\(deltaX),top:\(deltaY),behavior:'smooth'}); 'OK';"
        let frontName = NSWorkspace.shared.frontmostApplication?.localizedName ?? ""
        if frontName.contains("Chrome") {
            let (c, _, _) = MacOsascriptHelper.run("tell application \"Google Chrome\" to execute active tab of front window javascript \"\(jsScroll)\"")
            if c == 0 {
                return AgentResponse(task_id: action.task_id, status: "succeeded", verified: true, message: "Scrolled Chrome \(dir) \(cnt) time(s), Sir.", data: ["count": .int(cnt)], error_code: nil)
            }
        }
        if frontName.contains("Safari") {
            let (c, _, _) = MacOsascriptHelper.run("tell application \"Safari\" to do JavaScript \"\(jsScroll)\" in front document")
            if c == 0 {
                return AgentResponse(task_id: action.task_id, status: "succeeded", verified: true, message: "Scrolled Safari \(dir) \(cnt) time(s), Sir.", data: ["count": .int(cnt)], error_code: nil)
            }
        }
        return accessibilityDeniedResponse(taskId: action.task_id, message: "Please make sure HJ-PREET has Accessibility enabled in System Settings -> Accessibility for universal scroll, Sir.", autoOpen: action.parameters["auto_open"]?.boolVal ?? false)

    case "ui.swipe":
        guard AXIsProcessTrusted() else {
            return accessibilityDeniedResponse(taskId: action.task_id, message: "Please make sure HJ-PREET has Accessibility enabled for slide/swipe control, Sir.", autoOpen: action.parameters["auto_open"]?.boolVal ?? false)
        }
        let dir = action.parameters["direction"]?.stringVal ?? "left"
        let cnt = max(1, min(20, action.parameters["count"]?.intVal ?? 1))
        let ok = MacMediaController.swipe(direction: dir, count: cnt)
        return AgentResponse(task_id: action.task_id, status: ok ? "succeeded" : "failed", verified: ok, message: ok ? "Slid \(dir) \(cnt) time(s), Sir." : "Slide failed.", data: ["direction": .string(dir), "count": .int(cnt)], error_code: ok ? nil : "SWIPE_ERROR")

    case "ui.type_text", "message.send":
        let txt = action.parameters["text"]?.stringVal ?? ""
        let submit = action.parameters["submit"]?.boolVal ?? (action.capability == "message.send")
        guard !txt.isEmpty else {
            return AgentResponse(task_id: action.task_id, status: "failed", verified: false, message: "Missing text to type.", data: [:], error_code: "INVALID_PARAMETERS")
        }
        guard AXIsProcessTrusted() else {
            let pb = NSPasteboard.general
            pb.clearContents()
            pb.setString(txt, forType: .string)
            return accessibilityDeniedResponse(taskId: action.task_id, message: "Copied '\(txt)' to clipboard! Enable Accessibility for HJ-PREET in System Settings if direct typing isn't active.", autoOpen: action.parameters["auto_open"]?.boolVal ?? false)
        }
        let ok = MacMediaController.typeText(txt, pressEnter: submit)
        return AgentResponse(task_id: action.task_id, status: ok ? "succeeded" : "failed", verified: ok, message: ok ? (submit ? "Sent: '\(txt)'." : "Typed: '\(txt)'.") : "Typing failed.", data: [:], error_code: ok ? nil : "INPUT_ERROR")

    case "ui.key_press":
        guard AXIsProcessTrusted() else {
            return accessibilityDeniedResponse(taskId: action.task_id, message: "Accessibility permission needed for key press, Sir.", autoOpen: action.parameters["auto_open"]?.boolVal ?? false)
        }
        let key = (action.parameters["key"]?.stringVal ?? "").lowercased()
        let keyMap: [String: CGKeyCode] = ["enter": 36, "return": 36, "space": 49, "escape": 53, "esc": 53, "tab": 48]
        guard let code = keyMap[key] else {
            return AgentResponse(task_id: action.task_id, status: "unsupported", verified: false, message: "Unsupported key '\(key)'.", data: [:], error_code: "UNSUPPORTED_KEY")
        }
        let ok = MacMediaController.postKeyCombo(keyCode: code)
        return AgentResponse(task_id: action.task_id, status: ok ? "succeeded" : "failed", verified: ok, message: ok ? "Pressed '\(key)', Sir." : "Key press failed.", data: [:], error_code: ok ? nil : "INPUT_ERROR")

    case "ui.shortcut":
        guard AXIsProcessTrusted() else {
            return accessibilityDeniedResponse(taskId: action.task_id, message: "Please enable Accessibility for HJ-PREET for keyboard shortcuts, Sir.", autoOpen: action.parameters["auto_open"]?.boolVal ?? false)
        }
        let sc = (action.parameters["shortcut"]?.stringVal ?? "").lowercased()
        let scMap: [String: CGKeyCode] = [
            "copy": 8,       // Cmd+C
            "paste": 9,      // Cmd+V
            "cut": 7,        // Cmd+X
            "select_all": 0, // Cmd+A
            "undo": 6,       // Cmd+Z
            "save": 1,       // Cmd+S
            "new_tab": 17,   // Cmd+T
            "close_tab": 13, // Cmd+W
            "find": 3,       // Cmd+F
            "zoom_in": 24,   // Cmd+=
            "zoom_out": 27,  // Cmd+-
            "new_window": 45,// Cmd+N
            "minimize": 46   // Cmd+M
        ]
        guard let code = scMap[sc] else {
            return AgentResponse(task_id: action.task_id, status: "unsupported", verified: false, message: "Sir, I can't run shortcut '\(sc)'.", data: [:], error_code: "UNSUPPORTED_SHORTCUT")
        }
        let ok = MacMediaController.postKeyCombo(keyCode: code, flags: .maskCommand)
        return AgentResponse(task_id: action.task_id, status: ok ? "succeeded" : "failed", verified: ok, message: ok ? "Executed \(sc) shortcut, Sir." : "Shortcut failed.", data: [:], error_code: ok ? nil : "INPUT_ERROR")

    case "ui.click_button":
        guard AXIsProcessTrusted() else {
            return accessibilityDeniedResponse(taskId: action.task_id, message: "Please enable Accessibility for HJ-PREET to click buttons, Sir.", autoOpen: action.parameters["auto_open"]?.boolVal ?? false)
        }
        let btn = action.parameters["button_name"]?.stringVal ?? ""
        let ok = findAndPressButton(named: btn)
        return AgentResponse(task_id: action.task_id, status: ok ? "succeeded" : "failed", verified: ok, message: ok ? "Clicked '\(btn)', Sir." : "Sir, I couldn't find a '\(btn)' button in the active app.", data: [:], error_code: ok ? nil : "BUTTON_NOT_FOUND")

    case "file.open":
        guard let path = action.parameters["path"]?.stringVal else {
            return AgentResponse(task_id: action.task_id, status: "failed", verified: false, message: "Missing file path.", data: [:], error_code: "INVALID_PARAMETERS")
        }
        let ok = NSWorkspace.shared.open(URL(fileURLWithPath: path))
        return AgentResponse(task_id: action.task_id, status: ok ? "succeeded" : "failed", verified: ok, message: ok ? "Opened \(path)." : "Failed to open file.", data: ["path": .string(path)], error_code: ok ? nil : "FILE_OPEN_FAILED")

    case "file.hash":
        guard let path = action.parameters["path"]?.stringVal,
              let data = try? Data(contentsOf: URL(fileURLWithPath: path)) else {
            return AgentResponse(task_id: action.task_id, status: "failed", verified: false, message: "Cannot read file for SHA-256.", data: [:], error_code: "FILE_READ_ERROR")
        }
        let digest = SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
        return AgentResponse(task_id: action.task_id, status: "succeeded", verified: true, message: "Computed SHA-256.", data: ["sha256": .string(digest)], error_code: nil)

    case "device.status":
        let info = ProcessInfo.processInfo
        let ramGB = Double(info.physicalMemory) / 1_073_741_824.0
        let btDevs = (IOBluetoothDevice.pairedDevices() as? [IOBluetoothDevice]) ?? []
        let hfpConnected = btDevs.contains(where: { $0.isConnected() })
        let pairedNames = btDevs.compactMap { $0.name }.prefix(6).map { JSONValue.string($0) }
        return AgentResponse(
            task_id: action.task_id,
            status: "succeeded",
            verified: true,
            message: "macOS status verified.",
            data: [
                "os_version": .string(info.operatingSystemVersionString),
                "cpu_count": .int(info.processorCount),
                "total_ram_gb": .double((ramGB * 100).rounded() / 100),
                "uptime_seconds": .int(Int(info.systemUptime)),
                "hfp_connected": .bool(hfpConnected),
                "paired_bluetooth": .array(pairedNames),
                "permissions": .object(checkPermissions())
            ],
            error_code: nil
        )

    case "screen.capture":
        return AgentResponse(task_id: action.task_id, status: "unsupported", verified: false, message: "Screen recording is disabled on your Mac for privacy, Sir.", data: [:], error_code: "SCREEN_RECORDING_DISABLED")

    case "system.lock":
        if (action.parameters["proximity_trigger"]?.boolVal ?? false) && !(action.parameters["proximity_auto_lock"]?.boolVal ?? false) {
            return AgentResponse(task_id: action.task_id, status: "failed", verified: false, message: "Proximity auto-lock is disabled in toggles.", data: [:], error_code: "PROXIMITY_LOCK_DISABLED")
        }
        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: "/usr/bin/pmset")
        proc.arguments = ["displaysleepnow"]
        try? proc.run()
        proc.waitUntilExit()
        let ok = proc.terminationStatus == 0
        return AgentResponse(task_id: action.task_id, status: ok ? "succeeded" : "failed", verified: ok, message: ok ? "Display locked/slept." : "Lock failed.", data: [:], error_code: ok ? nil : "LOCK_FAILED")

    case "system.sleep":
        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: "/usr/bin/pmset")
        proc.arguments = ["sleepnow"]
        try? proc.run()
        proc.waitUntilExit()
        let ok = proc.terminationStatus == 0
        return AgentResponse(task_id: action.task_id, status: ok ? "succeeded" : "failed", verified: ok, message: ok ? "Mac sleeping." : "Sleep failed.", data: [:], error_code: ok ? nil : "SLEEP_FAILED")

    case "device.torch":
        return AgentResponse(task_id: action.task_id, status: "unsupported", verified: false, message: "Sir, this MacBook has no flashlight hardware. Select your Android phone to turn on the torch.", data: [:], error_code: "NO_HARDWARE_TORCH")

    case "camera.open":
        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: "/usr/bin/open")
        proc.arguments = ["-a", "Photo Booth"]
        try? proc.run()
        proc.waitUntilExit()
        let ok = proc.terminationStatus == 0
        return AgentResponse(task_id: action.task_id, status: ok ? "succeeded" : "failed", verified: ok, message: ok ? "Opened Camera (Photo Booth), Sir." : "Sir, I can't open the camera app.", data: [:], error_code: ok ? nil : "CAMERA_OPEN_FAILED")

    case "wifi.toggle":
        let on = action.parameters["on"]?.boolVal ?? true
        var ifaceName = "en0"
        if let cw = CWWiFiClient.shared().interface(), let name = cw.interfaceName {
            ifaceName = name
        }
        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: "/usr/sbin/networksetup")
        proc.arguments = ["-setairportpower", ifaceName, on ? "on" : "off"]
        try? proc.run()
        proc.waitUntilExit()
        let ok = proc.terminationStatus == 0
        return AgentResponse(task_id: action.task_id, status: ok ? "succeeded" : "failed", verified: ok, message: ok ? "Wi-Fi turned \(on ? "ON" : "OFF") on \(ifaceName), Sir." : "Could not change Wi-Fi power.", data: ["interface": .string(ifaceName), "on": .bool(on)], error_code: ok ? nil : "WIFI_ERROR")

    case "wifi.scan":
        if let cw = CWWiFiClient.shared().interface() {
            do {
                let nets = try cw.scanForNetworks(withName: nil)
                let list = Array(Set(nets.compactMap { $0.ssid }).filter { !$0.isEmpty }).sorted()
                let items = list.prefix(10).map { JSONValue.string($0) }
                let summary = list.isEmpty ? "No nearby Wi-Fi networks detected (make sure Wi-Fi & Location are enabled)." : "Nearby Wi-Fi: " + list.prefix(6).joined(separator: ", ")
                return AgentResponse(task_id: action.task_id, status: "succeeded", verified: true, message: summary, data: ["networks": .array(items)], error_code: nil)
            } catch {
                return AgentResponse(task_id: action.task_id, status: "failed", verified: false, message: "Wi-Fi scan unavailable: \(error.localizedDescription)", data: [:], error_code: "WIFI_SCAN_ERROR")
            }
        }
        return AgentResponse(task_id: action.task_id, status: "unsupported", verified: false, message: "No Wi-Fi interface available on this Mac.", data: [:], error_code: "NO_WIFI")

    case "bluetooth.list":
        let devs = (IOBluetoothDevice.pairedDevices() as? [IOBluetoothDevice]) ?? []
        let names = devs.compactMap { d -> String? in
            let nm = d.name ?? d.addressString ?? "Device"
            return "\(nm) (\(d.isConnected() ? "Connected" : "Paired"))"
        }
        let summary = names.isEmpty ? "No paired Bluetooth devices found." : "Bluetooth devices: " + names.prefix(8).joined(separator: ", ")
        return AgentResponse(task_id: action.task_id, status: "succeeded", verified: true, message: summary, data: ["devices": .array(names.map { .string($0) })], error_code: nil)

    case "bluetooth.connect":
        let target = (action.parameters["device_name"]?.stringVal ?? "").trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        let devs = (IOBluetoothDevice.pairedDevices() as? [IOBluetoothDevice]) ?? []
        if let match = devs.first(where: { ($0.name ?? "").lowercased().contains(target) }) {
            let st = match.openConnection()
            let ok = (st == kIOReturnSuccess)
            let devName = match.name ?? target
            return AgentResponse(task_id: action.task_id, status: ok ? "succeeded" : "failed", verified: ok, message: ok ? "Connected to \(devName), Sir." : "Couldn't reach \(devName) — make sure it's turned on nearby.", data: ["device": .string(devName)], error_code: ok ? nil : "BT_CONNECT_FAILED")
        }
        return AgentResponse(task_id: action.task_id, status: "failed", verified: false, message: "No paired Bluetooth device matching '\(target)' found. Pair it in Bluetooth Settings first.", data: [:], error_code: "BT_NOT_FOUND")

    case "bluetooth.toggle":
        if let url = URL(string: "x-apple.systempreferences:com.apple.BluetoothSettings") {
            _ = NSWorkspace.shared.open(url)
        }
        return AgentResponse(task_id: action.task_id, status: "succeeded", verified: true, message: "Opened macOS Bluetooth settings for toggling power safely.", data: [:], error_code: nil)

    case "display.brightness":
        guard AXIsProcessTrusted() else {
            return accessibilityDeniedResponse(taskId: action.task_id, message: "Accessibility permission needed for brightness control, Sir.", autoOpen: action.parameters["auto_open"]?.boolVal ?? false)
        }
        let dir = (action.parameters["direction"]?.stringVal ?? "up").lowercased()
        let lvl = action.parameters["level"]?.intVal
        let steps: Int
        let up: Bool
        if let l = lvl {
            up = l >= 50
            steps = l >= 95 || l <= 15 ? 16 : 6
        } else {
            up = dir != "down"
            steps = max(2, min(16, (action.parameters["count"]?.intVal ?? 1) * 2))
        }
        for _ in 0..<steps {
            _ = up ? MacMediaController.brightnessUp() : MacMediaController.brightnessDown()
            Thread.sleep(forTimeInterval: 0.04)
        }
        return AgentResponse(task_id: action.task_id, status: "succeeded", verified: true, message: "Adjusted display brightness \(up ? "up" : "down"), Sir.", data: [:], error_code: nil)

    case "hotspot.open":
        if let url = URL(string: "x-apple.systempreferences:com.apple.Network-Settings.extension") {
            _ = NSWorkspace.shared.open(url)
        }
        return AgentResponse(task_id: action.task_id, status: "succeeded", verified: true, message: "Opened Network & Hotspot settings (macOS requires manual toggle).", data: [:], error_code: nil)

    case "notifications.clear":
        return AgentResponse(task_id: action.task_id, status: "unsupported", verified: false, message: "macOS doesn't allow clearing third-party Notification Center banners silently without manual click (works directly on Android!).", data: [:], error_code: "UNSUPPORTED_OS_NOTIFICATIONS")

    case "context.analyze":
        let ctx = MacOsascriptHelper.analyzeActiveContext()
        let summary = "Front app: \(ctx["front_app"]?.stringVal ?? "Unknown"). Background: \(ctx["media_summary"]?.stringVal ?? "Idle")."
        return AgentResponse(task_id: action.task_id, status: "succeeded", verified: true, message: summary, data: ctx, error_code: nil)

    case "camera.capture":
        let delay = action.parameters["delay_seconds"]?.intVal ?? 0
        let cnt = max(1, min(10, action.parameters["count"]?.intVal ?? 1))
        var paths: [String] = []
        for idx in 1...cnt {
            let helper = MacPhotoCaptureHelper()
            let (ok, path, err) = helper.capture(delaySeconds: idx == 1 ? delay : 1, taskId: "\(action.task_id)_\(idx)")
            if !ok {
                let perm = (err ?? "").contains("permission")
                return AgentResponse(task_id: action.task_id, status: perm ? "permission_denied" : "failed", verified: false, message: err ?? "Sir, I can't capture a photo.", data: [:], error_code: perm ? "CAMERA_PERMISSION_REQUIRED" : "CAPTURE_FAILED")
            }
            if let p = path { paths.append(p) }
        }
        return AgentResponse(task_id: action.task_id, status: "succeeded", verified: true, message: "Captured \(paths.count) photo(s), Sir.", data: ["path": .string(paths.last ?? ""), "count": .int(paths.count)], error_code: nil)

    default:
        return AgentResponse(task_id: action.task_id, status: "unsupported", verified: false, message: "Sir, I can't do '\(action.capability)' on macOS.", data: [:], error_code: "UNSUPPORTED_CAPABILITY")
    }
}

