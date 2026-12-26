# iOS / iPadOS Companion App (`device-agents/ios/`)

**Recommended Implementation:** Native Swift companion app.

## Responsibilities & APIs (Part 1.G, Phase 8)
- **Supported Workflows:** Pairing, device status, Shortcuts, App Intents, Share Extension, and permitted notifications.
- **Honest Platform Boundaries:** Do **not** promise unrestricted background control of arbitrary apps. Actions requiring user interaction must open the relevant app or hand off to the user; clearly mark unsupported capabilities.
- **Security:** Secure Enclave / iOS Keychain for device keys, authenticated TLS over reachable local network.
