# Typed Action Schema & Task State Machine

## 1. Task State Machine

```text
CREATED -> VALIDATING -> WAITING_FOR_APPROVAL -> QUEUED -> RUNNING -> VERIFYING -> SUCCEEDED
```

Alternative terminal states:
- `FAILED` (execution or verification failed)
- `CANCELLED` (owner stopped/cancelled task)
- `REJECTED` (owner denied approval or policy blocked)
- `UNSUPPORTED` (target platform does not support capability)
- `PERMISSION_DENIED` (OS permission missing on target device)
- `EXPIRED` (approval or action window timed out)

---

## 2. Action Object Contract (`/api/v1`)

```json
{
  "action_id": "uuid-v4",
  "task_id": "uuid-v4",
  "target_device_id": "paired-device-id",
  "capability": "audio.set_volume",
  "parameters": { "level": 35 },
  "risk": "low",
  "required_permission": "audio_control",
  "approval_id": null,
  "expires_at": "2026-12-12T15:00:00Z",
  "idempotency_key": "unique-key"
}
```

## 3. Verified Agent Response Contract

```json
{
  "task_id": "uuid-v4",
  "status": "succeeded | failed | unsupported | permission_denied",
  "verified": true,
  "message": "Volume changed to 35%",
  "data": { "actual_level": 35 },
  "error_code": null
}
```

## 4. Initial Allowlisted Capability Namespace

- `app.open`, `app.close`, `app.switch`
- `browser.search`, `browser.open_url`, `browser.back`, `browser.forward`, `browser.refresh`, `browser.find_text`
- `ui.scroll`, `ui.click_accessible_element`, `ui.type_text`, `ui.key_press`
- `audio.get_volume`, `audio.set_volume`, `audio.mute`
- `file.search`, `file.open`, `file.copy`, `file.move`, `file.rename`, `file.hash`, `file.transfer`
- `device.status`, `system.lock`, `system.sleep`, `system.restart`
- `screen.capture`, `screen.share`
