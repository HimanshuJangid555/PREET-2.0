"""Functional tests for PREET v0.1 Core: English Brain, Vault, Voice Biometrics, Calls, Shortcuts, Reminders & macOS Agent."""

from __future__ import annotations

import datetime as _dt
import sys
import tempfile
import unittest
from pathlib import Path

PREET_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PREET_ROOT / "core-backend"))

from server import PreetCoreRuntime  # noqa: E402


class TestPreetFunctional(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test_preet.db"
        self.vault_path = Path(self.tmp.name) / "owner_vault.json"
        self.agent_bin = PREET_ROOT / "device-agents" / "macos" / "PreetMacAgent"
        self.core = PreetCoreRuntime(
            db_path=self.db_path,
            macos_agent_bin=self.agent_bin,
            vault_path=self.vault_path,
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_english_intents_media_shortcuts_camera_torch(self) -> None:
        cases = [
            ("play", "media.play_pause"),
            ("pause", "media.play_pause"),
            ("next song", "media.next"),
            ("previous song", "media.previous"),
            ("forwrd 15 seconds", "media.seek_forward"),
            ("bakward 10 sec", "media.seek_backward"),
            ("browser back", "browser.back"),
            ("browser forward", "browser.forward"),
            ("ctrl c", "ui.shortcut"),
            ("paste", "ui.shortcut"),
            ("click Download", "ui.click_button"),
            ("turn on light", "device.torch"),
            ("click my photo after 5 seconds", "camera.capture"),
            ("open camera", "camera.open"),
        ]
        for text, expected_cap in cases:
            res = self.core.intent_engine.parse(text)
            self.assertEqual(res.capability, expected_cap, f"Failed for '{text}': got {res}")

    def test_numbered_browser_search_and_selection(self) -> None:
        yt = self.core.intent_engine.parse("search Python tutorials on YouTube")
        self.assertEqual(yt.capability, "browser.search")
        self.assertEqual(yt.parameters["engine"], "youtube")
        self.assertEqual(yt.parameters["query"], "python tutorials")

        # Simulate context numbered results and selecting #2
        self.core.context.update(
            numbered_results=[
                {"index": 1, "title": "Result 1", "url": "https://www.youtube.com/watch?v=1"},
                {"index": 2, "title": "Result 2", "url": "https://www.youtube.com/watch?v=2"},
            ]
        )
        sel = self.core.intent_engine.parse("open number 2")
        self.assertEqual(sel.capability, "browser.select_result")
        self.assertEqual(sel.parameters["index"], 2)

    def test_duplicate_contacts_busy_mode_3rd_call_urgent_and_free_summary(self) -> None:
        self.core.calls.add_contact("Rahul Sharma", "+919800000001")
        self.core.calls.add_contact("Rahul Verma", "+919800000002")

        dup = self.core.tasks.submit_command("call Rahul")
        self.assertEqual(dup["state"], "SUCCEEDED")
        self.assertEqual(len(dup["result_data"]["numbered_contacts"]), 2)

        # Enroll owner voice so voice-verified dial executes without nagging
        self.core.voice_auth.enroll([[0.5, 0.3, 0.4, 0.2, 0.6, 0.7]])
        pick = self.core.tasks.submit_command("call number 2")
        self.assertEqual(pick["state"], "SUCCEEDED")
        self.assertEqual(pick["result_data"]["dial_target"]["phone"], "+919800000002")

        busy = self.core.tasks.submit_command("PREET I am busy for 30 minutes")
        self.assertEqual(busy["state"], "SUCCEEDED")
        self.assertTrue(busy["result_data"]["busy"])

        ev1 = self.core.calls.record_incoming_call("Rahul Sharma", "+919800000001", "whatsapp")
        self.assertFalse(ev1["urgent_ring"])
        ev2 = self.core.calls.record_incoming_call("Rahul Sharma", "+919800000001", "whatsapp")
        self.assertFalse(ev2["urgent_ring"])
        ev3 = self.core.calls.record_incoming_call("Rahul Sharma", "+919800000001", "whatsapp")
        self.assertTrue(ev3["urgent_ring"])
        self.assertIn("urgent", ev3["urgent_message"].lower())

        summary = self.core.tasks.submit_command("PREET now I am free")
        self.assertEqual(summary["state"], "SUCCEEDED")
        self.assertIn("Rahul Sharma", summary["result_message"])

    def test_persistent_vault_restores_across_reinstall(self) -> None:
        self.core.handle_request(
            "POST",
            "/api/v1/onboarding",
            {"display_name": "Himanshu", "device_name": "My MacBook"},
        )
        # Simulate fresh database after app delete & reinstall with same vault
        new_db = Path(self.tmp.name) / "reinstalled.db"
        reinstalled = PreetCoreRuntime(db_path=new_db, vault_path=self.vault_path)
        prof = reinstalled.auth.get_profile()
        self.assertTrue(prof["onboarded"])
        self.assertEqual(prof["display_name"], "Himanshu")

    def test_reminders_self_cleanup_and_force_halt(self) -> None:
        daily = self.core.tasks.submit_command("remind me daily at 8 am to drink water")
        self.assertEqual(daily["state"], "SUCCEEDED")
        self.assertEqual(daily["result_data"]["reminder"]["recurrence"], "daily")

        rem = self.core.reminders.create_reminder("remind me in 1 second check lab", now=_dt.datetime.now() - _dt.timedelta(seconds=5))
        fired = self.core.reminders.process_due_reminders()
        self.assertTrue(any(r["reminder_id"] == rem["reminder_id"] for r in fired))

        clean = self.core.tasks.submit_command("clean preet storage")
        self.assertEqual(clean["state"], "SUCCEEDED")

        halt = self.core.tasks.submit_command("force stop preet")
        self.assertEqual(halt["state"], "SUCCEEDED")
        self.assertTrue(halt["result_data"]["force_halted"])

        blocked = self.core.tasks.submit_command("what is the time")
        self.assertEqual(blocked["state"], "REJECTED")

        self.assertTrue(self.core.auth.resume_from_halt())
        resumed = self.core.tasks.submit_command("what is the time")
        self.assertEqual(resumed["state"], "SUCCEEDED")

    def test_short_sir_unmatched_reply_and_real_macos_agent(self) -> None:
        unknown = self.core.tasks.submit_command("xyzzy unknown phrase 123")
        self.assertEqual(unknown["state"], "SUCCEEDED")
        self.assertEqual(unknown["result_message"], "Sorry Sir, I can't do that.")

        if sys.platform == "darwin" and self.agent_bin.exists():
            res = self.core.tasks.submit_command("show me my system details")
            self.assertEqual(res["state"], "SUCCEEDED")
            self.assertIn("memory", res["result_data"])

    def test_hinglish_hindi_intents_and_companion_sync(self) -> None:
        h_open = self.core.intent_engine.parse("chrome kholo")
        self.assertEqual(h_open.capability, "app.open")
        h_vol = self.core.intent_engine.parse("aawaz badhao")
        self.assertEqual(h_vol.capability, "audio.volume_up")
        h_greet = self.core.tasks.submit_command("Namaste PREET")
        self.assertEqual(h_greet["state"], "SUCCEEDED")
        self.assertEqual(h_greet["animation"]["expression"], "happy")
        self.assertEqual(h_greet["animation"]["gesture"], "pulse")

        comp_cfg = self.core.update_companion_config({"quality_mode": "high", "startup_duration_sec": 7.5})
        self.assertEqual(comp_cfg["quality_mode"], "high")
        self.assertEqual(comp_cfg["startup_duration_sec"], 7.5)
        st = self.core.push_companion_event({"session_locked": True})
        self.assertTrue(st["session_locked"])
        code, snap = self.core.handle_request("GET", "/api/v1/system-info")
        self.assertEqual(code, 200)
        self.assertIn("upload_kbps", snap["network"])
        self.assertIn("download_kbps", snap["network"])

    def test_v2_first_name_notes_and_numbered_selection(self) -> None:
        detected = self.core.auth.detect_system_first_name()
        self.assertTrue(len(detected) > 0)
        self.assertNotIn(" ", detected)
        profile = self.core.auth.get_profile()
        self.assertNotIn(" ", profile["display_name"])

        note_res = self.core.tasks.submit_command("take a note finish v2 build")
        self.assertEqual(note_res["state"], "SUCCEEDED")
        list_res = self.core.tasks.submit_command("show my notes")
        self.assertEqual(list_res["state"], "SUCCEEDED")
        self.assertTrue(any("finish v2 build" in n["text"] for n in list_res["result_data"]["notes"]))

        self.core.context.update(
            numbered_results=[
                {"index": 1, "title": "First", "url": "https://example.com/1"},
                {"index": 2, "title": "Second", "url": "https://example.com/2"},
            ]
        )
        pick_2 = self.core.intent_engine.parse("open second")
        self.assertEqual(pick_2.capability, "browser.select_result")
        self.assertEqual(pick_2.parameters["index"], 2)

        scr = self.core.intent_engine.parse("scroll down")
        self.assertEqual(scr.capability, "ui.scroll")
        self.assertEqual(scr.parameters["direction"], "down")

        sw = self.core.intent_engine.parse("slide 4 times left")
        self.assertEqual(sw.capability, "ui.swipe")
        self.assertEqual(sw.parameters["direction"], "left")
        self.assertEqual(sw.parameters["count"], 4)

        cam4 = self.core.intent_engine.parse("click 4 photos")
        self.assertEqual(cam4.capability, "camera.capture")
        self.assertEqual(cam4.parameters["count"], 4)

        nxt3 = self.core.intent_engine.parse("next 3")
        self.assertEqual(nxt3.capability, "media.next")
        self.assertEqual(nxt3.parameters["count"], 3)

        prv2 = self.core.intent_engine.parse("previous two times")
        self.assertEqual(prv2.capability, "media.previous")
        self.assertEqual(prv2.parameters["count"], 2)

        lck = self.core.intent_engine.parse("lock phone")
        self.assertEqual(lck.capability, "system.lock")

        sd = self.core.tasks.submit_command("PREET shut down")
        self.assertEqual(sd["state"], "SUCCEEDED")
        self.assertTrue(sd["result_data"]["assistant_shutdown"])
        _, st1 = self.core.handle_request("GET", "/api/v1/startup")
        self.assertTrue(st1["manual_shutdown"])
        _, st_res = self.core.handle_request("POST", "/api/v1/assistant/start", {})
        self.assertFalse(st_res["manual_shutdown"])

    def test_v3_sticky_followups_wifi_bt_brightness_emotions_and_security(self) -> None:
        # 1. Sticky scroll follow-ups without repeating "scroll" or "up"
        s1 = self.core.intent_engine.parse("scroll up")
        self.assertEqual(s1.capability, "ui.scroll")
        self.assertEqual(s1.parameters["direction"], "up")
        s2 = self.core.intent_engine.parse("more")
        self.assertEqual(s2.capability, "ui.scroll")
        self.assertEqual(s2.parameters["direction"], "up")
        s3 = self.core.intent_engine.parse("down")
        self.assertEqual(s3.capability, "ui.scroll")
        self.assertEqual(s3.parameters["direction"], "down")

        # 2. Sticky brightness & volume
        b1 = self.core.intent_engine.parse("brightness up")
        self.assertEqual(b1.capability, "display.brightness")
        b2 = self.core.intent_engine.parse("more")
        self.assertEqual(b2.capability, "display.brightness")
        self.assertEqual(b2.parameters["direction"], "up")

        # 3. Open app & search + close without approval nag
        ys = self.core.intent_engine.parse("open youtube and search python tutorial")
        self.assertEqual(ys.capability, "browser.search")
        self.assertEqual(ys.parameters["engine"], "youtube")
        self.assertEqual(ys.parameters["query"], "python tutorial")
        self.assertEqual(self.core.planner.build_action(self.core.intent_engine.parse("close safari"), "macos-local").risk, "low")

        # 4. Wi-Fi, Bluetooth, Hotspot, Clear Notifications, Type, Send Message
        self.assertEqual(self.core.intent_engine.parse("show nearby wifi devices").capability, "wifi.scan")
        self.assertEqual(self.core.intent_engine.parse("connect bluetooth boat").capability, "bluetooth.connect")
        self.assertEqual(self.core.intent_engine.parse("turn on hotspot").capability, "hotspot.open")
        self.assertEqual(self.core.intent_engine.parse("clear notifications").capability, "notifications.clear")
        self.assertEqual(self.core.intent_engine.parse("type hello world").capability, "ui.type_text")
        self.assertEqual(self.core.intent_engine.parse("send message meeting at 5").capability, "message.send")

        # 5. Nickname, warm greetings, audio routing, and suspicious file scan
        self.core.handle_request("PUT", "/api/v1/profile", {"display_name": "Himanshu", "nickname": "Boss"})
        _, st = self.core.handle_request("GET", "/api/v1/startup")
        self.assertIn("Boss", st["greeting"]["greeting"])
        self.assertNotIn("connected", st["greeting"]["greeting"].lower())
        g = self.core.tasks.submit_command("good morning preet")
        self.assertEqual(g["state"], "SUCCEEDED")
        self.assertEqual(g["animation"]["emotion"], "warm")
        _, ar = self.core.handle_request("PUT", "/api/v1/audio-routing", {"mic_policy": "preferred", "preferred_mic_uid": "usb-mic-1"})
        self.assertEqual(ar["mic_policy"], "preferred")
        scan_res = self.core.tasks.submit_command("scan suspicious files")
        self.assertEqual(scan_res["state"], "SUCCEEDED")

    def test_reader_lifecycle_browser_numbers_and_professional_greeting(self) -> None:
        # 1. Reader & in-app browser numbers intents (when idle vs reading)
        self.assertEqual(self.core.intent_engine.parse("read this").capability, "reader.start")
        self.assertEqual(self.core.intent_engine.parse("speak this for me").capability, "reader.start")
        self.assertEqual(self.core.intent_engine.parse("stop").capability, "task.cancel")
        self.assertEqual(self.core.intent_engine.parse("continue").capability, "reader.continue")
        self.assertEqual(self.core.intent_engine.parse("restart reading").capability, "reader.restart")
        self.assertEqual(self.core.intent_engine.parse("show numbers").capability, "browser.show_numbers")

        # 2. Reader pause/continue/restart preserves exact chunk index via Core + API
        self.core.context.set_reader(["First sentence.", "Second sentence.", "Third sentence."], "UnitTest PDF")
        self.assertEqual(self.core.intent_engine.parse("stop").capability, "reader.stop")
        self.assertEqual(self.core.intent_engine.parse("restart").capability, "reader.restart")
        stop_res = self.core.tasks.submit_command("stop")
        self.assertEqual(stop_res["state"], "SUCCEEDED")
        self.assertEqual(stop_res["result_data"]["reader_action"], "stop")

        _, prog = self.core.handle_request("POST", "/api/v1/reader/progress", {"index": 1, "active": True})
        self.assertEqual(prog["reader_index"], 1)

        cont_res = self.core.tasks.submit_command("continue")
        self.assertEqual(cont_res["state"], "SUCCEEDED")
        self.assertEqual(cont_res["result_data"]["reader_action"], "continue")
        self.assertEqual(cont_res["result_data"]["reader_index"], 1)

        rest_res = self.core.tasks.submit_command("restart")
        self.assertEqual(rest_res["state"], "SUCCEEDED")
        self.assertEqual(rest_res["result_data"]["reader_action"], "restart")
        self.assertEqual(rest_res["result_data"]["reader_index"], 0)

        # 3. Ensure startup greeting is concise and contains no "namaste", no screen_recording gate, and zero guest-mode lock in normal runtime
        _, st = self.core.handle_request("GET", "/api/v1/startup")
        greet = st["greeting"]["greeting"]
        self.assertTrue(greet.startswith("Good "))
        self.assertTrue(greet.endswith("!"))
        self.assertNotIn("namaste", greet.lower())
        self.assertNotIn("screen_recording", st["permissions"])
        self.core.set_auth_mode(True)
        _, unlocked_res = self.core.handle_request("POST", "/api/v1/tasks", {"input": "continue reading", "input_source": "voice"})
        self.assertNotEqual(unlocked_res.get("error_code"), "GUEST_MODE_RESTRICTED")
        g_hello = self.core.tasks.submit_command("hello preet")
        self.assertEqual(g_hello["state"], "SUCCEEDED")
        self.assertNotIn("namaste", g_hello["result_message"].lower())

        # 4. Expanded power: natural "play <song>", offline math, web app aliases, "ctrl f" find shortcut
        p_song = self.core.intent_engine.parse("play shape of you")
        self.assertEqual(p_song.capability, "browser.search")
        self.assertEqual(p_song.parameters["engine"], "youtube")
        self.assertEqual(p_song.parameters["query"], "shape of you")
        self.assertEqual(self.core.intent_engine.parse("please open whatsapp").capability, "browser.open_url")
        self.assertEqual(self.core.intent_engine.parse("ctrl f").parameters["shortcut"], "find")
        m_res = self.core.tasks.submit_command("what is 25 * 4")
        self.assertEqual(m_res["state"], "SUCCEEDED")
        self.assertIn("100", m_res["result_message"])

        # 5. Pure mode show/hide desktop items, Eye reveal IP, Creator Q&A, Remember fact & Linux agent
        _, c0 = self.core.handle_request("GET", "/api/v1/companion/config")
        self.assertFalse(c0["desktop_items_visible"])
        show_res = self.core.tasks.submit_command("show desktop items")
        self.assertEqual(show_res["state"], "SUCCEEDED")
        self.assertEqual(show_res["result_data"]["companion_action"], "show_desktop_items")
        hide_res = self.core.tasks.submit_command("hide desktop items")
        self.assertEqual(hide_res["result_data"]["companion_action"], "hide_desktop_items")

        _, masked_info = self.core.handle_request("GET", "/api/v1/system-info")
        self.assertEqual(masked_info["network"]["local_ip"], "Hidden (Protected)")
        _, full_info = self.core.handle_request("GET", "/api/v1/system-info", {"reveal": True})
        self.assertFalse(full_info["network"]["masked"])

        cr = self.core.tasks.submit_command("who created you")
        self.assertEqual(cr["state"], "SUCCEEDED")
        self.assertIn("Himanshu Sharma", cr["result_message"])

        rem = self.core.tasks.submit_command("remember that my favorite language is Python")
        self.assertEqual(rem["state"], "SUCCEEDED")
        rec = self.core.tasks.submit_command("what did i tell you about favorite language")
        self.assertEqual(rec["state"], "SUCCEEDED")
        self.assertIn("Python", rec["result_message"])

        sys.path.insert(0, str(PREET_ROOT / "device-agents" / "linux"))
        import preet_linux_agent
        l_stat = preet_linux_agent.execute_action({"task_id": "lin1", "capability": "device.status"})
        self.assertTrue(l_stat["verified"])

        # 6. Specific Month/Date/Weekday Reminders, Alarms, Unfinished Work Persistence, Search Extraction, Brain Math/Units & Speech Probe
        import datetime as _dt
        rem_res = self.core.tasks.submit_command("set a reminder for Tuesday December 15 at 4:30 pm submit project report")
        self.assertEqual(rem_res["state"], "SUCCEEDED")
        self.assertIn("-12-15T16:30:00", rem_res["result_data"]["reminder"]["due_at"])

        alarm_res = self.core.tasks.submit_command("set an alarm for 6:30 am")
        self.assertEqual(alarm_res["state"], "SUCCEEDED")
        self.assertEqual(alarm_res["result_data"]["alarm"]["kind"], "alarm")

        # Verify overdue work persists until explicitly completed
        due_now = self.core.reminders.process_due_reminders(now=_dt.datetime.fromisoformat(rem_res["result_data"]["reminder"]["due_at"]) + _dt.timedelta(minutes=1))
        self.assertGreaterEqual(len(due_now), 1)
        pending_check = self.core.tasks.submit_command("remind me my work")
        self.assertEqual(pending_check["state"], "SUCCEEDED")
        self.assertGreaterEqual(pending_check["result_data"]["overdue_count"], 1)
        comp_res = self.core.tasks.submit_command("completed my work submit project report")
        self.assertEqual(comp_res["state"], "SUCCEEDED")

        # Smart Safari+YouTube chained command cleaning
        s_intent = self.core.intent_engine.parse("open safari and search for youtube and search haryanvi music")
        self.assertEqual(s_intent.capability, "browser.search")
        self.assertEqual(s_intent.parameters["engine"], "youtube")
        self.assertEqual(s_intent.parameters["app_name"], "safari")
        self.assertEqual(s_intent.parameters["query"], "haryanvi music")

        # Offline percentage, unit conversion & low-end speech service probe
        pct_res = self.core.tasks.submit_command("what is 15% of 2400")
        self.assertEqual(pct_res["state"], "SUCCEEDED")
        self.assertIn("360", pct_res["result_message"])
        conv_res = self.core.tasks.submit_command("convert 5 km to miles")
        self.assertEqual(conv_res["state"], "SUCCEEDED")
        self.assertIn("3.107", conv_res["result_message"])
        _, sp_caps = self.core.handle_request("GET", "/api/v1/speech/capabilities")
        self.assertIn("stt_engines", sp_caps)
        low_end_cfg = self.core.speech.detect_engines(total_ram_gb=4.0)
        self.assertTrue(low_end_cfg["low_end_optimized"])
        self.assertEqual(low_end_cfg["recommended_mode"], "lightweight_fast")

    def test_preetx_routing_chaining_toggles_and_honest_offline_guard(self) -> None:
        import json as _json
        from services.intent_service.normalizer import extract_routing_metadata
        from services.intent_service.engine import resolve_target_node, split_chained_commands

        m1 = extract_routing_metadata("hey preet, lock sonam")
        self.assertEqual(m1.wake_speaker, "preet")
        self.assertEqual(m1.explicit_target, "sonam")
        self.assertEqual(m1.cleaned, "lock")
        self.assertEqual(resolve_target_node("preet", m1), "sonam")

        m2 = extract_routing_metadata("Sonam, volume up on preet")
        self.assertEqual(m2.wake_speaker, "sonam")
        self.assertEqual(m2.explicit_target, "preet")
        self.assertEqual(m2.cleaned, "volume up")
        self.assertEqual(resolve_target_node("sonam", m2), "preet")

        m3 = extract_routing_metadata("brightness 50 in sonam")
        self.assertEqual(m3.explicit_target, "sonam")
        self.assertEqual(m3.cleaned, "brightness 50")

        parts = split_chained_commands("pause music, volume 20 and lock sonam")
        self.assertEqual(parts, ["pause music", "volume 20", "lock sonam"])

        # Call routing & reader handoff intents
        self.assertEqual(self.core.intent_engine.parse("pick my call").capability, "call.accept")
        self.assertEqual(self.core.intent_engine.parse("decline call").capability, "call.reject")
        self.core.context.set_reader(["Line 1.", "Line 2."], "Notes")
        ho = self.core.intent_engine.parse("send this reading to sonam")
        self.assertEqual(ho.capability, "reader.handoff")
        self.assertEqual(ho.explicit_target, "sonam")

        # DB v6 default toggles: proximity_auto_lock MUST default False
        _, tog_res = self.core.handle_request("GET", "/api/v1/toggles")
        self.assertFalse(tog_res["toggles"]["proximity_auto_lock"])
        self.assertTrue(tog_res["toggles"]["corner_hud_toast"])

        _, upd_tog = self.core.handle_request("PUT", "/api/v1/toggles", {"proximity_auto_lock": True})
        self.assertTrue(upd_tog["toggles"]["proximity_auto_lock"])

        # Vault persistence across reinstall for toggles
        reinstalled = PreetCoreRuntime(db_path=Path(self.tmp.name) / "v6_reinstall.db", vault_path=self.vault_path)
        self.assertTrue(reinstalled.get_feature_toggles()["proximity_auto_lock"])

        # Honest offline guard when SONAM is not connected
        _, off_res = self.core.handle_request("POST", "/api/v1/tasks", {"input": "lock sonam"})
        self.assertFalse(off_res["ok"])
        self.assertEqual(off_res["status"], "target_offline")
        self.assertEqual(off_res["speak_text"], "Sir, Sonam is not connected.")

        # Heartbeat transitions OFFLINE -> ONLINE and emits link_restored event
        _, hb = self.core.handle_request(
            "POST",
            "/api/v1/devices/heartbeat",
            {
                "node_id": "sonam-android",
                "label": "SONAM",
                "node_role": "sonam",
                "platform": "android",
                "battery_pct": 88,
                "is_charging": True,
                "storage_free_gb": 42.5,
                "rssi_ema": -52.0,
            },
        )
        self.assertTrue(hb["ok"])
        self.assertTrue(hb["was_offline"])
        _, st = self.core.handle_request("GET", "/api/v1/companion/state")
        self.assertTrue(any(e.get("event_type") == "link_restored" for e in st["events"]))

        # Incoming call emits incoming_call event
        self.core.handle_request(
            "POST",
            "/api/v1/calls/incoming",
            {"caller_name": "Aman", "caller_number": "+919999999999", "source_app": "phone"},
        )
        _, st2 = self.core.handle_request("GET", "/api/v1/companion/state")
        self.assertTrue(any(e.get("event_type") == "incoming_call" for e in st2["events"]))

        # HMAC-SHA256 verification on /api/v1/remote/execute
        remote_body = {"input": "what is the time"}
        sig = self.core.sign_payload(_json.dumps(remote_body, sort_keys=True).encode("utf-8"))
        c_ok, r_ok = self.core.handle_request("POST", "/api/v1/remote/execute", remote_body, headers={"X-Preet-Signature": sig})
        self.assertEqual(c_ok, 200)
        self.assertEqual(r_ok["state"], "SUCCEEDED")
        c_bad, _ = self.core.handle_request("POST", "/api/v1/remote/execute", remote_body, headers={"X-Preet-Signature": "bad-sig"})
        self.assertEqual(c_bad, 403)

    def test_random_pairing_codes_bt_scan_messages_and_disconnect_auto_lock(self) -> None:
        # 1. Fresh random 6-digit pairing codes never repeat
        _, p1 = self.core.handle_request("POST", "/api/v1/pairing/code", {"device_id": "sonam-android", "bt_name": "MyAndroid"})
        _, p2 = self.core.handle_request("POST", "/api/v1/pairing/code", {"device_id": "sonam-android", "bt_name": "MyAndroid"})
        self.assertEqual(len(p1["code"]), 6)
        self.assertEqual(len(p2["code"]), 6)
        self.assertNotEqual(p1["code"], p2["code"])
        self.assertIn("core_url", p2)

        # 2. Wrong code rejected; valid code verifies & pairs; reuse rejected
        c_wrong, _ = self.core.handle_request("POST", "/api/v1/pairing/verify", {"code": "000000", "device_id": "sonam-android"})
        self.assertEqual(c_wrong, 400)
        c_ok, v_ok = self.core.handle_request(
            "POST",
            "/api/v1/pairing/verify",
            {"code": p2["code"], "device_id": "sonam-android", "label": "SONAM (Pixel)", "bt_name": "MyAndroid"},
        )
        self.assertEqual(c_ok, 200)
        self.assertTrue(v_ok["paired"])
        self.assertEqual(v_ok["device"]["bt_name"], "MyAndroid")
        c_reuse, _ = self.core.handle_request("POST", "/api/v1/pairing/verify", {"code": p2["code"], "device_id": "sonam-android"})
        self.assertEqual(c_reuse, 400)

        # 3. Bluetooth nearby endpoint + Incoming Message mirroring
        c_bt, bt_res = self.core.handle_request("GET", "/api/v1/bluetooth/nearby")
        self.assertEqual(c_bt, 200)
        self.assertIn("lan_core_url", bt_res)

        c_msg, msg_res = self.core.handle_request(
            "POST",
            "/api/v1/messages/incoming",
            {"sender": "Aman", "preview": "Are you free?", "source_app": "whatsapp"},
        )
        self.assertEqual(c_msg, 200)
        self.assertTrue(msg_res["ok"])
        _, recent = self.core.handle_request("GET", "/api/v1/messages/recent")
        self.assertEqual(recent["messages"][0]["sender"], "Aman")

        # 4. Disconnect Auto-Lock watchdog (mocking gateway lock so test screen doesn't sleep)
        from unittest.mock import patch
        from schemas.contracts import AgentResponse

        self.core.handle_request("PUT", "/api/v1/toggles", {"proximity_auto_lock": True})
        with patch.object(
            self.core.gateway,
            "execute_action",
            return_value=AgentResponse(task_id="lock1", status="succeeded", verified=True, message="Locked"),
        ) as mock_exec:
            _, prox = self.core.handle_request("POST", "/api/v1/devices/check-proximity", {"max_stale_sec": -1})
            self.assertIn("sonam-android", prox["lost_devices"])
            self.assertTrue(prox["auto_locked"])
            self.assertTrue(mock_exec.called)
            self.assertEqual(mock_exec.call_args[0][0].capability, "system.lock")

        # 5. Health build_id and client IP inference when endpoint_url is omitted/loopback
        _, health = self.core.handle_request("GET", "/api/v1/health")
        self.assertEqual(health["build_id"], "2.0.1-preetx-sonam")

        _, p3 = self.core.handle_request("POST", "/api/v1/pairing/code", {"device_id": "sonam-android"})
        c_ip, v_ip = self.core.handle_request(
            "POST",
            "/api/v1/pairing/verify",
            {"code": p3["code"], "device_id": "sonam-android", "endpoint_url": "http://127.0.0.1:8766"},
            headers={"x-client-ip": "192.168.1.44"},
        )
        self.assertEqual(c_ip, 200)
        self.assertEqual(v_ip["device"]["endpoint_url"], "http://192.168.1.44:8766")

        c_hb, hb_res = self.core.handle_request(
            "POST",
            "/api/v1/devices/heartbeat",
            {"node_id": "sonam-android", "battery_pct": 87},
            headers={"x-client-ip": "192.168.1.45"},
        )
        self.assertEqual(c_hb, 200)
        self.assertEqual(hb_res["device"]["endpoint_url"], "http://192.168.1.45:8766")

    def test_basic_greetings_bye_time_date_day_and_conversational_commands(self) -> None:
        # Greetings, acknowledgements & farewells never fall into "I can't do that"
        for phrase, expect_sub in [
            ("hello", "!"),
            ("hi", "!"),
            ("hey", "!"),
            ("ok", "Ready"),
            ("okay", "Ready"),
            ("morning", "Good morning"),
            ("good morning", "Good morning"),
            ("good afternoon", "Good afternoon"),
            ("good evening", "Good evening"),
            ("good night", "Good night"),
            ("bye", "Goodbye"),
            ("goodbye", "Goodbye"),
            ("see you", "Goodbye"),
            ("thanks", "Anytime"),
            ("what is your name", "PREET"),
            ("who is your creator", "Himanshu Sharma"),
            ("who is you creator", "Himanshu Sharma"),
        ]:
            _, r = self.core.handle_request("POST", "/api/v1/tasks", {"input": phrase, "input_source": "text"})
            self.assertEqual(r["state"], "SUCCEEDED", msg=f"Failed on {phrase}: {r}")
            self.assertNotIn("can't do that", r["result_message"].lower(), msg=f"Unmatched {phrase}")
            self.assertIn(expect_sub, r["result_message"], msg=f"Phrase={phrase}, got={r}")

        # Time, Date, Day phrasing variants
        for t_phrase in ("time now", "what the time now", "what time is it", "current time"):
            _, tr = self.core.handle_request("POST", "/api/v1/tasks", {"input": t_phrase, "input_source": "text"})
            self.assertEqual(tr["state"], "SUCCEEDED")
            self.assertTrue("AM" in tr["result_message"] or "PM" in tr["result_message"], msg=f"Phrase={t_phrase}, got={tr}")

        for d_phrase in ("today date", "which day today", "what day is it", "date today"):
            _, dr = self.core.handle_request("POST", "/api/v1/tasks", {"input": d_phrase, "input_source": "text"})
            self.assertEqual(dr["state"], "SUCCEEDED")
            self.assertIn("202", dr["result_message"], msg=f"Phrase={d_phrase}, got={dr}")

        # Reminders & alarms with "today" / "time" are never hijacked by chat matcher
        rem_i = self.core.intent_engine.parse("remind me in 10 seconds to drink water")
        self.assertEqual(rem_i.capability, "reminder.create")
        alm_i = self.core.intent_engine.parse("set alarm for 7 am")
        self.assertEqual(alm_i.capability, "alarm.create")

    def test_offline_suite_dictionary_workspace_cerebro_lan_timer_organizer(self) -> None:
        # 1. Offline dictionary lookup (from J.A.R.V.I.S data.json -> shared/data/dictionary.json)
        _, d_res = self.core.handle_request("POST", "/api/v1/tasks", {"input": "define algorithm", "input_source": "text"})
        self.assertEqual(d_res["state"], "SUCCEEDED", msg=f"Dictionary failed: {d_res}")
        self.assertIn("Algorithm:", d_res["result_message"])

        # 2. Offline Cerebro knowledge graph link & cosine recall
        _, cl = self.core.handle_request("POST", "/api/v1/tasks", {"input": "link PREET Core to SQLite Brain", "input_source": "text"})
        self.assertEqual(cl["state"], "SUCCEEDED")
        _, cr = self.core.handle_request("POST", "/api/v1/tasks", {"input": "recall SQLite Brain", "input_source": "text"})
        self.assertEqual(cr["state"], "SUCCEEDED")
        self.assertIn("PREET Core", cr["result_message"])

        # 3. Offline Workspace Matrix & Macro Protocol
        _, wm = self.core.handle_request("POST", "/api/v1/tasks", {"input": "coding mode", "input_source": "text"})
        self.assertEqual(wm["state"], "SUCCEEDED")
        self.assertIn("Focus Workspace", wm["result_message"])
        from services.offline_suite.engine import WORKSPACE_PRESETS
        self.assertNotIn("vscode", WORKSPACE_PRESETS["coding"]["apps"])

        _, pr = self.core.handle_request("POST", "/api/v1/tasks", {"input": "protocol cinema", "input_source": "text"})
        self.assertEqual(pr["state"], "SUCCEEDED")
        self.assertIn("Cinema", pr["result_message"])

        # 4. Offline Countdown Timer (non-blocking)
        _, tm = self.core.handle_request("POST", "/api/v1/tasks", {"input": "set timer for 2 seconds for tea", "input_source": "text"})
        self.assertEqual(tm["state"], "SUCCEEDED")
        self.assertIn("Timer set", tm["result_message"])

        # 5. Offline LAN Scan & Folder Organizer + Undo
        _, lan = self.core.handle_request("POST", "/api/v1/tasks", {"input": "scan lan", "input_source": "text"})
        self.assertEqual(lan["state"], "SUCCEEDED")
        self.assertIn("LAN scan", lan["result_message"])

        _, cw = self.core.handle_request("POST", "/api/v1/tasks", {"input": "copy hello_preet to clipboard", "input_source": "text"})
        self.assertEqual(cw["state"], "SUCCEEDED")

    def test_v2_mac_core_notifications_bluetooth_limit_browser_pagination(self) -> None:
        # 1. Custom saved greeting
        _, sg = self.core.handle_request("POST", "/api/v1/tasks", {"input": "save greeting Good morning, Boss Himanshu!"})
        self.assertEqual(sg["state"], "SUCCEEDED")
        _, gr = self.core.handle_request("POST", "/api/v1/tasks", {"input": "good morning"})
        self.assertEqual(gr["result_message"], "Good morning, Boss Himanshu!")

        # 2. Browser tabs, bookmarks, downloads, in-app, open file, and interactive pagination
        self.assertEqual(self.core.intent_engine.parse("open a new tab").capability, "browser.action")
        self.assertEqual(self.core.intent_engine.parse("open downloads").parameters["action"], "downloads")
        self.assertEqual(self.core.intent_engine.parse("open bookmarks").parameters["action"], "bookmarks")
        self.assertEqual(self.core.intent_engine.parse("show bookmarks").parameters["action"], "bookmarks")
        self.assertEqual(self.core.intent_engine.parse("next page").capability, "browser.paginate")
        self.assertEqual(self.core.intent_engine.parse("previous page").parameters["direction"], "previous")
        self.assertEqual(self.core.intent_engine.parse("open file resume.pdf").capability, "file.open")
        in_saf = self.core.intent_engine.parse("in safari search quantum computing")
        self.assertEqual(in_saf.capability, "browser.search")
        self.assertEqual(in_saf.parameters["app_name"], "safari")
        self.core.context.set_pagination(True, stage="ask_next", browser="Safari")
        yes_p = self.core.intent_engine.parse("yes")
        self.assertEqual(yes_p.capability, "browser.paginate")
        self.assertEqual(yes_p.parameters["direction"], "next")
        no_p = self.core.intent_engine.parse("no")
        self.assertEqual(no_p.capability, "browser.paginate")
        self.assertEqual(no_p.parameters["direction"], "cancel")

        # 3. 2-Device limit + Bluetooth auto-link + Remove Device
        c1, r1 = self.core.handle_request("POST", "/api/v1/bluetooth/pair-auto", {"bt_name": "PhoneOne", "connected": True, "node_role": "sonam"})
        self.assertEqual(c1, 200)
        self.assertTrue(r1["paired"])
        c2, r2 = self.core.handle_request("POST", "/api/v1/bluetooth/pair-auto", {"bt_name": "PhoneTwo", "connected": True, "node_role": "sonam"})
        self.assertEqual(c2, 200)
        c3, r3 = self.core.handle_request("POST", "/api/v1/bluetooth/pair-auto", {"bt_name": "PhoneThree", "connected": True, "node_role": "sonam"})
        self.assertEqual(c3, 400)
        self.assertIn("limit", r3["error"].lower())

        # Remove one device, then 3rd device succeeds!
        c_rm, rm_res = self.core.handle_request("POST", f"/api/v1/devices/{r2['device']['device_id']}/remove", {})
        self.assertEqual(c_rm, 200)
        self.assertTrue(rm_res["removed"])
        c3_ok, _ = self.core.handle_request("POST", "/api/v1/bluetooth/pair-auto", {"bt_name": "PhoneThree", "connected": True, "node_role": "sonam"})
        self.assertEqual(c3_ok, 200)

        # 4. Unified Notifications: local + SONAM priority only when connected, dismiss X, inline reply, clear
        self.core.record_notification("local", "system", "Local Test", "Battery full", source_app="system")
        self.core.handle_request("POST", "/api/v1/messages/incoming", {"sender": "Rahul", "preview": "Meet at 5?", "source_app": "whatsapp"})
        _, n_conn = self.core.handle_request("GET", "/api/v1/notifications")
        self.assertTrue(n_conn["sonam_connected"])
        self.assertEqual(len(n_conn["sonam"]), 1)
        self.assertEqual(len(n_conn["local"]), 1)
        nid = n_conn["sonam"][0]["notif_id"]
        c_rep, rep_res = self.core.handle_request("POST", f"/api/v1/notifications/{nid}/reply", {"text": "Sure, 5 PM!"})
        self.assertEqual(c_rep, 200)
        self.assertEqual(rep_res["replied_text"], "Sure, 5 PM!")
        c_dis, _ = self.core.handle_request("POST", f"/api/v1/notifications/{nid}/dismiss", {})
        self.assertEqual(c_dis, 200)

        # When SONAM disconnects, SONAM notifications are hidden
        for dev in self.core.devices.list_devices():
            if dev.get("role") != "core+agent":
                self.core.devices.disconnect_device(dev["device_id"])
        _, n_disc = self.core.handle_request("GET", "/api/v1/notifications")
        self.assertFalse(n_disc["sonam_connected"])
        self.assertEqual(n_disc["sonam"], [])

        # 5. System telemetry includes CPU temp / thermal reading on macOS + Desktop Command Center report
        _, sys_i = self.core.handle_request("GET", "/api/v1/system-info")
        self.assertNotIn("Unavailable", str(sys_i["performance"]["cpu_temperature"]))
        c_rep2, drep = self.core.handle_request("GET", "/api/v1/desktop-report")
        self.assertEqual(c_rep2, 200)
        self.assertIn("security", drep)
        self.assertIn("recent_tasks", drep)
        self.assertIn("notifications", drep)

        # 6. Multi-result new tab & more-scroll intent routing
        self.core.context.update(numbered_results=[{"index": 1, "title": "A"}, {"index": 2, "title": "B"}, {"index": 3, "title": "C"}])
        nt = self.core.intent_engine.parse("open 3 in new tab")
        self.assertEqual(nt.capability, "browser.select_result")
        self.assertEqual(nt.parameters["index"], 3)
        self.assertTrue(nt.parameters["new_tab"])
        mr = self.core.intent_engine.parse("more")
        self.assertEqual(mr.capability, "ui.scroll")
        self.assertTrue(mr.parameters["refresh_numbers"])


if __name__ == "__main__":
    unittest.main()
