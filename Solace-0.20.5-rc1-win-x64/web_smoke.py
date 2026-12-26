"""Optional UI smoke test. Run from project root with Playwright and Edge installed."""
import argparse
import socket
import subprocess
import tempfile
import time
import wave
from pathlib import Path
from threading import Event, Thread
from unittest.mock import Mock, patch

from playwright.sync_api import sync_playwright, expect
import uvicorn

import api
from job_context import current_job

stopped = Event()


def simulate(provider, question):
    if "weather" in question.lower():
        answer = "Here is a longer spoken reply for testing. You can interrupt this answer before it finishes."
        provider.on_chunk(answer)
        return answer
    if question == "pause":
        provider.on_chunk("First fragment")
        if current_job.get().cancelled.wait(8):
            stopped.set()
        return "First fragment plus more"
    provider.on_chunk("<img")
    provider.on_chunk(" src=x onerror=alert(1)>")
    return "<img src=x onerror=alert(1)>"


def keyboard_check(url):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        try:
            for width, height in [(1200, 800), (360, 740), (320, 640)]:
                print("Keyboard viewport", width, height, flush=True)
                page = browser.new_page(viewport={"width": width, "height": height})
                page.set_default_timeout(6000)
                page.goto(url)
                press = page.keyboard.press
                press("Tab")
                connect = page.locator("#connect")
                expect(connect).to_be_focused()
                press("Enter")
                token = page.locator("#token")
                expect(token).to_be_focused()
                press("Escape")
                expect(connect).to_be_focused()
                press("Enter")
                token.fill("wrong")
                press("Enter")
                expect(token).to_have_attribute("aria-invalid", "true")
                expect(token).to_be_focused()
                token.fill("synthetic")
                press("Enter")
                expect(connect).to_contain_text("Disconnect")
                question = page.get_by_role("textbox", name="Question")
                expect(question).to_be_focused()
                assert question.evaluate("el => getComputedStyle(el).outlineStyle !== 'none'")
                press("Tab")
                expect(page.get_by_role("button", name="Local", exact=True)).to_be_focused()
                press("Shift+Tab")
                page.keyboard.type("first")
                press("Shift+Enter")
                page.keyboard.type("second")
                expect(question).to_have_value("first\nsecond")
                question.fill("pause")
                press("Enter")
                log = page.locator("#log")
                expect(log).to_contain_text("First fragment")
                expect(log).to_have_attribute("aria-busy", "true")
                expect(page.get_by_role("button", name="Stop response")).to_be_focused()
                press("Enter")
                expect(question).to_be_focused()
                expect(question).to_have_value("pause")
                expect(log).to_have_attribute("aria-busy", "false")
                question.fill("hello")
                press("Enter")
                expect(log).to_contain_text("<img")
                expect(question).to_be_focused()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
                for selector in ("#modes", "#mic", "#send", "#connect"):
                    box = page.locator(selector).bounding_box()
                    assert box["x"] >= 0 and box["x"] + box["width"] <= width, (width, selector, box)
                page.locator("#clear").press("Enter")
                expect(question).to_be_focused()
                expect(log).to_be_empty()
                page.close()
        finally:
            browser.close()


def exercise(url, folder, wake=False):
    wav = Path(folder) / "synthetic.wav"
    subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", """
        $ErrorActionPreference = 'Stop'
        Add-Type -AssemblyName System.Speech
        $tts = New-Object System.Speech.Synthesis.SpeechSynthesizer
        $tts.SetOutputToWaveFile('synthetic.wav')
        $tts.Speak('What is the weather today')
        $tts.Dispose()
    """.replace("What is the weather today", "Hey Solace" if wake else "What is the weather today")],
        cwd=folder, check=True)
    # Chromium loops the fake microphone. Leave room for end-of-speech detection.
    with wave.open(str(wav), "rb") as source:
        params = source.getparams()
        audio = source.readframes(params.nframes)
    with wave.open(str(wav), "wb") as target:
        target.setparams(params)
        second = params.framerate * params.nchannels * params.sampwidth
        target.writeframes(bytes(second // 2) + audio + bytes(2 * second))
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True, args=[
            "--mute-audio", "--use-fake-device-for-media-stream", "--use-file-for-fake-audio-capture=" + str(wav)])
        page = browser.new_page(viewport={"width": 1200, "height": 800})
        page.context.grant_permissions(["microphone"], origin=url)
        page.add_init_script("""
            window.testTracks = [];
            const devices = navigator.mediaDevices;
            const capture = devices.getUserMedia.bind(devices);
            devices.getUserMedia = async options => {
                const stream = await capture(options);
                window.testTracks.push(...stream.getAudioTracks());
                return stream;
            };
        """)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(url)
        for width, height in [(1200,800), (360,740)]:
            page.set_viewport_size({"width":width, "height":height})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert page.locator("#send").bounding_box()["y"] < height
        page.locator("#connect").click()
        page.locator("#token").fill("wrong")
        page.locator("#token").press("Enter")
        expect(page.locator("#error")).to_contain_text("Invalid")
        page.locator("#token").fill("synthetic")
        page.locator("#token").press("Enter")
        expect(page.locator("#connect")).to_contain_text("Disconnect")
        hands = page.locator("#handsFree")
        page.once("dialog", lambda dialog: dialog.accept())
        with page.expect_response("**/api/v1/speech/wake", timeout=20000) as detection:
            page.locator("#wake").click()
        assert detection.value.json() == {"matched":wake}, detection.value.json()
        expect(page.locator("#notice")).to_contain_text("Listening ·" if wake else "Mic on")
        expect(page.locator("#log")).to_be_empty()
        hands.click()
        assert page.evaluate("testTracks.every(t => t.readyState === 'ended')")
        if wake:
            assert not errors, errors
            browser.close()
            return
        page.once("dialog", lambda dialog: dialog.dismiss())
        hands.click()
        expect(hands).to_have_attribute("aria-pressed", "false")
        page.once("dialog", lambda dialog: dialog.accept())
        hands.click()
        for count in (1, 2):
            expect(page.locator("#notice")).to_contain_text("Listening", timeout=12000)
            expect(page.locator("#notice")).to_contain_text("Speaking", timeout=30000)
            expect(page.locator("#log .user")).to_have_count(count)
            assert "weather" in page.locator("#log .user").last.inner_text().lower()
            assert page.evaluate("testTracks.length > 0 && testTracks.every(t => t.readyState === 'ended')")
        page.locator("#interrupt").click()
        expect(page.locator("#notice")).to_contain_text("Listening")
        assert page.evaluate("playback === null && hands !== null")
        page.keyboard.press("Escape")
        expect(hands).to_have_attribute("aria-pressed", "false")
        page.wait_for_timeout(700)
        assert page.evaluate("voice === null && playback === null")
        page.locator("#clear").click()
        page.locator("#barge").check()
        page.once("dialog", lambda dialog: dialog.accept())
        hands.click()
        expect(page.locator("#notice")).to_contain_text("Speak to interrupt", timeout=30000)
        assert page.evaluate("testTracks.at(-1).readyState === 'live'")
        expect(page.locator("#notice")).to_contain_text("Listening", timeout=3500)
        assert page.evaluate("playback === null && hands !== null")
        expect(page.locator("#log .user")).to_have_count(2, timeout=20000)
        assert "weather" in page.locator("#log .user").last.inner_text().lower()
        expect(page.locator("#notice")).to_contain_text("Speak to interrupt", timeout=15000)
        page.keyboard.press("Escape")
        expect(hands).to_have_attribute("aria-pressed", "false")
        assert page.evaluate("playback === null && testTracks.every(t => t.readyState === 'ended')")
        page.locator("#barge").uncheck()
        page.locator("#clear").click()
        page.once("dialog", lambda dialog: dialog.accept())
        hands.click()
        expect(page.locator("#notice")).to_contain_text("Listening")
        hands.click()
        expect(hands).to_have_attribute("aria-pressed", "false")
        assert page.evaluate("testTracks.every(t => t.readyState === 'ended')")
        page.route("**/api/v1/speech", lambda route: route.fulfill(json={"text":"Stop listening."}), times=1)
        page.once("dialog", lambda dialog: dialog.accept())
        hands.click()
        expect(hands).to_have_attribute("aria-pressed", "true")
        expect(hands).to_have_attribute("aria-pressed", "false", timeout=15000)
        expect(page.locator("#notice")).to_contain_text("Hands-free mode ended")
        expect(page.locator("#log")).to_be_empty()
        page.locator("#question").fill("Draft:")
        page.locator("#mic").click()
        expect(page.locator("#notice")).to_contain_text("Listening")
        page.locator("#discard").click()
        expect(page.locator("#question")).to_have_value("Draft:")
        page.locator("#mic").click()
        expect(page.locator("#notice")).to_contain_text("Listening")
        page.wait_for_timeout(3500)
        page.get_by_role("button", name="Stop and transcribe").click()
        expect(page.locator("#notice")).to_contain_text("Review", timeout=50000)
        transcript = page.locator("#question").input_value().lower()
        assert transcript.startswith("draft: ") and "weather" in transcript, transcript
        expect(page.locator("#log")).to_be_empty()
        page.locator("#question").fill("hello")
        page.locator("#question").press("Enter")
        expect(page.locator("#log")).to_contain_text("<img")
        expect(page.locator("#log img")).to_have_count(0)
        expect(page.locator("#autoSpeak")).not_to_be_checked()
        page.locator(".read").click()
        expect(page.locator(".read")).to_have_text("Stop reading", timeout=15000)
        page.locator("#stopVoice").click()
        expect(page.locator(".read")).to_have_text("Read aloud")
        page.locator("#clear").click()
        expect(page.locator("#log")).to_be_empty()
        page.locator("#save").check()
        page.locator("#question").fill("pause")
        page.locator("#send").click()
        expect(page.locator("#log")).to_contain_text("First fragment")
        page.get_by_role("button", name="Stop response").click()
        expect(page.locator("#notice")).to_contain_text("Response stopped")
        expect(page.locator("#question")).to_have_value("pause")
        assert stopped.wait(4), "Streaming worker did not cancel"
        assert page.request.get(url + "/api/v1/conversations", headers={"Authorization":"Bearer synthetic"}).json() == []
        page.locator("#autoSpeak").check()
        page.locator("#settings").click()
        expect(page.locator("#speaker")).to_be_enabled(timeout=15000)
        selected = page.locator("#speaker").select_option(index=1)[0]
        page.locator("#rate").select_option("2")
        page.locator("#volume").fill("38")
        page.locator("#preview").click()
        expect(page.locator("#preview")).to_have_text("Stop reading", timeout=15000)
        assert page.evaluate("playback.audio.volume === 0.38")
        page.locator("#preview").click()
        page.locator("#apply").click()
        expect(page.locator("#voices")).not_to_be_visible()
        page.locator("#question").fill("Remember this thread")
        page.locator("#send").click()
        expect(page.locator("#log")).to_contain_text("<img")
        expect(page.locator("#question")).to_be_enabled()
        expect(page.locator(".read")).to_have_text("Stop reading", timeout=15000)
        assert page.evaluate("playback.audio.volume === 0.38 && playback.rate === 2")
        page.keyboard.press("Escape")
        expect(page.locator("#stopVoice")).to_be_hidden()
        page.reload()
        page.locator("#connect").click()
        page.locator("#token").fill("synthetic")
        page.locator("#token").press("Enter")
        page.locator("#settings").click()
        expect(page.locator("#speaker")).to_have_value(selected)
        expect(page.locator("#volume")).to_have_value("38")
        expect(page.locator("#rate")).to_have_value("2")
        page.locator("#defaults").click()
        expect(page.locator("#volume")).to_have_value("100")
        page.locator("#dismiss").click()
        page.locator("#history").click()
        page.get_by_text("Remember this thread").click()
        expect(page.locator(".read")).to_have_text("Read aloud")
        expect(page.locator("#log")).to_contain_text("<img")
        page.locator("#question").fill("Continue")
        page.locator("#send").click()
        expect(page.locator("#log article")).to_have_count(4)
        page.locator("#history").click()
        page.once("dialog", lambda dialog: dialog.accept())
        page.get_by_text("Delete", exact=True).click()
        expect(page.locator("#threads")).to_contain_text("No saved chats")
        page.locator("#closeLibrary").click()
        expect(page.locator("#log")).to_be_empty()
        page.locator("#connect").click()
        grant = page.request.post(url + "/api/v1/tokens", headers={"Authorization":"Bearer synthetic"},
                                  data={"scopes":["chat"]}).json()
        page.locator("#question").fill("hello")
        page.locator("#send").click()
        page.locator("#token").fill(grant["token"])
        page.locator("#token").press("Enter")
        expect(page.locator("#log")).to_contain_text("<img")
        expect(page.locator("[data-mode=memory]")).to_be_disabled()
        expect(page.locator("#question")).to_be_enabled()
        page.request.delete(url + "/api/v1/tokens/" + grant["id"], headers={"Authorization":"Bearer synthetic"})
        page.locator("#question").fill("expired")
        page.locator("#send").click()
        expect(page.locator("#log")).to_be_empty()
        expect(page.locator("#notice")).to_contain_text("Session ended")
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keyboard-only", action="store_true", help="skip voice checks")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp, socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        owner = Mock()
        owner._load.return_value = {"salt":"test"}
        app = api.create_app((owner, "test"), "synthetic")
        server = uvicorn.Server(uvicorn.Config(app, proxy_headers=False, access_log=False, ws="none"))
        with patch("api.Memory", return_value=api.Memory(Path(tmp)/"test.db")), \
             patch("api.LocalProvider.generate", simulate):
            thread = Thread(target=server.run, kwargs={"sockets":[listener]}, daemon=True)
            thread.start()
            try:
                for _ in range(100):
                    if server.started:
                        break
                    time.sleep(.05)
                url = "http://127.0.0.1:" + str(listener.getsockname()[1])
                if not args.keyboard_only:
                    exercise(url, tmp, wake=True)
                    exercise(url, tmp)
                keyboard_check(url)
                print("Web smoke test passed")
            finally:
                server.should_exit = True
                thread.join(5)
