"""The desktop app's backend, against a throwaway data folder (your real ~/.jobforge is never touched)."""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from jobforge import db as dbm
from jobforge.server import create_app
from jobforge.sites import platform_of

TOKEN = "test-token-1234567890"
H = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY",
                 "DEEPSEEK_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("JOBFORGE_HOME", str(tmp_path))
    db = dbm.DB(tmp_path / "jobforge.db")
    a = db.add_job(url="https://acme.wd1.myworkdayjobs.com/x/job/1", title="Backend Engineer", company="Acme",
                   location="Pune", source="linkedin")
    b = db.add_job(url="https://www.naukri.com/job-listings-dev-261126033639", title="Java Developer",
                   company="Beta", location="Noida", source="naukri")
    db.set_job(a, status=dbm.RANKED, score=82)
    db.set_job(b, status=dbm.NEEDS_INPUT, score=60)
    db.ask_later("What is your expected CTC?", b)
    with TestClient(create_app(TOKEN, tmp_path)) as c:
        c.ids = (a, b)
        c.home = tmp_path
        yield c


def test_every_call_needs_the_token(client):
    assert client.get("/api/health").status_code == 200  # the only open one: is the backend up
    assert client.get("/api/overview").status_code == 401
    assert client.get("/api/overview", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get(f"/api/overview?token={TOKEN}").status_code == 200


def test_overview_and_jobs(client):
    o = client.get("/api/overview", headers=H).json()
    assert o["counts"] == {"ranked": 1, "needs_input": 1} and o["pending_questions"] == 1
    assert o["ai"]["ok"] is False and "provider" in o["ai"]["error"].lower()  # no key: said plainly, not a crash
    jobs = client.get("/api/jobs", headers=H).json()
    assert jobs["total"] == 2 and jobs["items"][0]["score"] == 82
    assert {j["platform"] for j in jobs["items"]} == {"Workday", "Naukri"}
    assert client.get("/api/jobs?status=ranked", headers=H).json()["total"] == 1
    assert client.get("/api/jobs?q=java", headers=H).json()["items"][0]["company"] == "Beta"
    assert client.get("/api/jobs?status=ranked;DROP TABLE jobs", headers=H).json()["total"] == 0
    assert client.get("/api/jobs", headers=H).json()["total"] == 2  # still there


def test_add_and_skip_a_job(client):
    r = client.post("/api/jobs", headers=H, json={"url": "https://jobs.lever.co/acme/1", "title": "SRE"})
    assert r.status_code == 200
    assert client.post("/api/jobs", headers=H, json={"url": "https://jobs.lever.co/acme/1"}).status_code == 409
    assert client.post("/api/jobs", headers=H, json={"url": "javascript:alert(1)"}).status_code == 400
    jid = r.json()["id"]
    assert client.patch(f"/api/jobs/{jid}", headers=H, json={"status": "skipped"}).json()["ok"]
    assert client.patch(f"/api/jobs/{jid}", headers=H, json={"status": "bogus"}).status_code == 400
    assert client.get(f"/api/jobs/{jid}", headers=H).json()["status"] == "skipped"


def test_answering_the_last_question_puts_waiting_jobs_back_in_the_queue(client):
    qs = client.get("/api/questions", headers=H).json()
    assert qs[0]["question"] == "What is your expected CTC?" and qs[0]["company"] == "Beta"
    r = client.post("/api/questions", headers=H, json={"question": qs[0]["question"], "answer": "12 LPA"})
    assert r.json() == {"ok": True, "requeued": 1}
    assert client.get("/api/questions", headers=H).json() == []
    assert client.get(f"/api/jobs/{client.ids[1]}", headers=H).json()["status"] == "ranked"
    assert any(a["answer"] == "12 LPA" and a["source"] == "user" for a in client.get("/api/answers", headers=H).json())


def test_settings_never_return_secrets(client):
    s = client.get("/api/settings", headers=H).json()
    assert s["settings"]["daily_cap"] == 25
    r = client.put("/api/settings", headers=H, json={"daily_cap": "10", "skip_companies": ["Acme", " "]})
    assert r.json()["settings"]["daily_cap"] == 10 and r.json()["settings"]["skip_companies"] == ["Acme"]
    assert client.put("/api/settings", headers=H, json={"home": "/etc"}).status_code == 400
    assert client.post("/api/settings/key", headers=H,
                       json={"provider": "gemini", "key": "AIzaSyTESTKEY1234567890abcd"}).json()["key_hint"] == "…abcd"
    text = client.get("/api/settings", headers=H).text
    assert "AIzaSyTESTKEY" not in text and "…abcd" in text
    assert (client.home / "keys.env").stat().st_mode & 0o077 == 0  # readable by you only


def test_screenshots_are_served_from_the_proof_folder_only(client):
    proof = client.home / "proof" / "job-1"
    proof.mkdir(parents=True)
    (proof / "filled.png").write_bytes(b"\x89PNG")
    (client.home / "secret.key").write_text("x")
    assert client.get("/api/proof/job-1/filled.png", headers=H).content == b"\x89PNG"
    assert client.get("/api/proof/../secret.key", headers=H).status_code == 404
    assert client.get("/api/proof/job-1/..%2F..%2Fsecret.key", headers=H).status_code == 404


def test_events_stream_tells_the_app_what_changed(client):
    with client.websocket_connect(f"/api/events?token={TOKEN}") as ws:
        assert ws.receive_json()["kind"] == "snapshot"
        client.post("/api/jobs", headers=H, json={"url": "https://boards.greenhouse.io/x/jobs/9"})
        event = ws.receive_json()
        assert event["kind"] == "data_changed" and event["data"]["what"] == "jobs"


def test_events_need_the_token(client):
    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect), client.websocket_connect("/api/events?token=nope") as ws:
        ws.receive_json()


def test_apply_without_an_ai_key_says_so(client):
    r = client.post("/api/apply", headers=H, json={"mode": "dry_run", "job_ids": [client.ids[0]]})
    assert r.status_code == 400 and "AI provider" in r.json()["detail"]
    assert client.post("/api/apply", headers=H, json={"mode": "yolo"}).status_code == 400
    assert client.post("/api/apply/review", headers=H, json={"send": True}).status_code == 409


def test_platform_names():
    assert platform_of("https://h2oai.applytojob.com/apply/1") == "JazzHR"
    assert platform_of("https://career5.successfactors.eu/x") == "SuccessFactors"
    assert platform_of("https://example.com/careers/1") == "Company site"


def test_connections_show_platforms_and_links(client):
    c = client.get("/api/connections", headers=H).json()
    assert c["gmail"] == {"connected": False, "address": ""} and c["ai"]["ok"] is False
    assert c["naukri"]["logged_in"] is None  # browser not open: unknown, not "logged out"
    by = {p["name"]: p for p in c["platforms"]}
    assert by["Workday"]["level"] == "full" and by["Workday"]["ready"] == 1
    assert by["Naukri"]["needs_input"] == 1 and by["LinkedIn"]["level"] == "parked"
    assert client.post("/api/settings/email/check", headers=H).status_code == 409
    assert client.delete("/api/settings/email", headers=H).json()["ok"]


def test_a_late_window_gets_a_snapshot_of_the_present(client):
    with client.websocket_connect(f"/api/events?token={TOKEN}") as ws:
        event = ws.receive_json()
        assert event["kind"] == "snapshot" and event["data"]["run"]["running"] is False
        assert event["data"]["review"] is None


def test_switched_off_platforms_are_never_applied_on(client):
    from jobforge.apply.runner import pick_targets
    from jobforge.config import load

    r = client.put("/api/settings", headers=H, json={"skip_platforms": ["Workday", "LinkedIn"]})
    assert r.json()["settings"]["skip_platforms"] == ["Workday", "LinkedIn"]
    assert client.put("/api/settings", headers=H, json={"skip_platforms": ["Myspace"]}).status_code == 400
    assert client.get("/api/overview", headers=H).json()["ready_now"] == 0  # the one ranked job is on Workday
    by = {p["name"]: p for p in client.get("/api/connections", headers=H).json()["platforms"]}
    assert by["Workday"]["enabled"] is False and by["Naukri"]["enabled"] is True
    db = dbm.DB(client.home / "jobforge.db")
    cfg = load(client.home)
    assert pick_targets(db, cfg) == [] and pick_targets(db, cfg, [client.ids[0]]) == []  # even when picked by hand
    assert [j["id"] for j in pick_targets(db, cfg, [client.ids[1]])] == [client.ids[1]]  # Naukri is still on
    client.put("/api/settings", headers=H, json={"skip_platforms": []})
    assert client.get("/api/overview", headers=H).json()["ready_now"] == 1


@pytest.fixture
def fresh(tmp_path, monkeypatch):
    """A first-time user: a resume read in, nothing else set up."""
    for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY",
                 "DEEPSEEK_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("JOBFORGE_HOME", str(tmp_path))
    (tmp_path / "resume").mkdir()
    (tmp_path / "resume" / "cv.pdf").write_bytes(b"%PDF-1.4")
    (tmp_path / "config.yaml").write_text(f"resume: {tmp_path / 'resume' / 'cv.pdf'}\n")
    db = dbm.DB(tmp_path / "jobforge.db")
    db.save_profile({"first_name": "Asha", "last_name": "Rao", "email": "asha@example.com", "phone": "",
                     "skills": ["Java", "SQL"], "experience": [{"title": "Dev", "company": "Acme", "start": "01/2024",
                                                                "end": "Present"}], "target_titles": ["Java Developer"]}, "cv")
    with TestClient(create_app(TOKEN, tmp_path)) as c:
        c.home = tmp_path
        yield c


def test_onboarding_and_details_without_touching_files(fresh):
    o = fresh.get("/api/onboarding", headers=H).json()
    assert o["done"] is False and o["steps"]["resume"] and not o["steps"]["ai"] and not o["steps"]["details"]
    me_ = fresh.get("/api/me", headers=H).json()
    assert me_["source"] == "resume" and me_["data"]["personal"]["first_name"] == "Asha"
    assert "Expected CTC (annual)" in me_["data"]["answers"]  # asked up front, shown even when empty
    data = me_["data"]
    data["personal"]["phone"] = "+91 90000 00000"
    data["address"]["city"] = "Pune"
    data["answers"]["Expected CTC (annual)"] = "8 LPA"
    assert fresh.put("/api/me", headers=H, json=data).json()["ok"]
    saved = (fresh.home / "resume" / "my_info.yaml").read_text()
    assert "+91 90000 00000" in saved and "8 LPA" in saved
    assert fresh.get("/api/me", headers=H).json()["source"] == "file"
    assert fresh.get("/api/onboarding", headers=H).json()["steps"]["details"] is True
    assert any(a["answer"] == "8 LPA" for a in fresh.get("/api/answers", headers=H).json())
    assert fresh.get("/api/profile", headers=H).json()["profile"]["city"] == "Pune"
    # a second save keeps the first hand-written file as a backup, once
    data["answers"]["Notice period"] = "30 days"
    fresh.put("/api/me", headers=H, json=data)
    assert (fresh.home / "resume" / "my_info.yaml.bak").is_file()
    fresh.post("/api/onboarding", headers=H, json={"done": True})
    assert fresh.get("/api/onboarding", headers=H).json()["done"] is True


def test_bad_details_never_break_the_file(fresh):
    r = fresh.put("/api/me", headers=H, json={"personal": "not a dict", "answers": {}})
    assert r.status_code == 400 and "personal" in r.json()["detail"]
    assert not (fresh.home / "resume" / "my_info.yaml").exists()  # nothing half-written


def test_search_preferences_are_saved(fresh):
    r = fresh.put("/api/settings", headers=H, json={"search_titles": ["Java Developer", " "], "search_location": "Pune"})
    assert r.json()["settings"]["search_titles"] == ["Java Developer"]
    assert fresh.get("/api/onboarding", headers=H).json()["steps"]["preferences"] is True


def test_resume_upload_explains_problems(fresh, monkeypatch):
    def up(name, data):
        return fresh.post("/api/tasks/resume", headers=H, files={"file": (name, data, "application/pdf")})

    assert "PDF" in up("cv.docx", b"PK..").json()["detail"]
    assert "AI provider" in up("cv.pdf", b"%PDF-1.4").json()["detail"]  # nothing to read it with yet: said first
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    assert "isn't a real PDF" in up("cv.pdf", b"hello").json()["detail"]
    assert up("scan.pdf", b"%PDF-1.4\n%%EOF").json()["running"] is True
    for _ in range(50):
        task = fresh.get("/api/tasks", headers=H).json()["resume"]
        if not task["running"]:
            break
        time.sleep(0.1)
    assert "scanned image" in task["error"] or "Couldn't open this PDF" in task["error"]
    assert not (fresh.home / "resume" / "scan.pdf").exists()  # a bad upload never replaces your resume


def test_gmail_problems_are_explained(fresh):
    r = fresh.post("/api/settings/email", headers=H, json={"address": "me@gmail.com", "app_password": "my normal pw"})
    assert r.status_code == 400 and "16 letters" in r.json()["detail"]
    assert "email address" in fresh.post("/api/settings/email", headers=H,
                                         json={"address": "nope", "app_password": "a" * 16}).json()["detail"]
    import imaplib

    from jobforge.server import mail_problem
    assert "wrong" in mail_problem(imaplib.IMAP4.error("[AUTHENTICATIONFAILED] Invalid credentials (Failure)"))
    assert "internet" in mail_problem(OSError("timed out"))
    assert "app password" in mail_problem(imaplib.IMAP4.error("Application-specific password required"))


def test_onboarding_lists_missing_details(fresh):
    o = fresh.get("/api/onboarding", headers=H).json()
    assert o["missing_details"] == ["Phone"] and o["steps"]["details"] is False
    assert o["pending"] == 0


def test_a_platform_switched_off_covers_jobs_found_there(client):
    """The bug: Indeed/LinkedIn off, yet jobs found on them (linking to company sites) were still applied to."""
    from jobforge.apply.runner import pick_targets
    from jobforge.config import load

    client.put("/api/settings", headers=H, json={"skip_platforms": ["LinkedIn"]})  # job a: Workday link, found on LinkedIn
    assert client.get("/api/overview", headers=H).json()["ready_now"] == 0
    items = {j["id"]: j for j in client.get("/api/jobs", headers=H).json()["items"]}
    assert items[client.ids[0]]["off"] == "LinkedIn" and items[client.ids[0]]["found_on"] == "LinkedIn"
    assert items[client.ids[1]]["off"] is None
    assert client.get(f"/api/jobs/{client.ids[0]}", headers=H).json()["off"] == "LinkedIn"
    db, cfg = dbm.DB(client.home / "jobforge.db"), load(client.home)
    assert pick_targets(db, cfg) == [] and pick_targets(db, cfg, [client.ids[0]]) == []
    by = {p["name"]: p for p in client.get("/api/connections", headers=H).json()["platforms"]}
    assert by["LinkedIn"]["found"] == 1 and by["LinkedIn"]["jobs"] == 0
    client.put("/api/settings", headers=H, json={"skip_platforms": ["Indeed"]})  # nothing of Indeed's here
    assert [j["id"] for j in pick_targets(db, load(client.home))] == [client.ids[0]]


def test_platform_rules():
    from jobforge import sites

    assert sites.blocked_by("https://boards.greenhouse.io/x/jobs/1", "indeed", ["Indeed"]) == "Indeed"
    assert sites.blocked_by("https://in.indeed.com/viewjob?jk=1", "", ["Indeed"]) == "Indeed"
    assert sites.blocked_by("https://boards.greenhouse.io/x/jobs/1", "", ["Indeed"]) is None  # added by hand
    assert sites.blocked_by("https://x.com/jobs/1", "INDEED ", ["Indeed"]) == "Indeed"  # case and spaces
    assert sites.blocked_by("https://x.com/jobs/1", "indeed", []) is None
    assert sites.redirect_blocked("https://acme.wd3.myworkdayjobs.com/en-US/x", ["Workday"]) == "Workday"
    # a sign-in or captcha page elsewhere is part of applying, even with "Company site" off
    assert sites.redirect_blocked("https://accounts.google.com/signin", ["Company site"]) is None
    assert sites.redirect_blocked(None, ["Workday"]) is None


def test_failure_log_api(client):
    from jobforge.db import DB

    db = DB(client.home / "jobforge.db")
    db.record_application(client.ids[1], "dry_run", "needs_input", "missing_info", "questions only you can answer", "",
                          3, 0, 0, "gemini")
    db.record_application(client.ids[0], "dry_run", "blocked", "login", "needs an account", "", 5, 0, 0, "gemini")
    db.record_application(client.ids[0], "dry_run", "ready", "none", "filled", "", 5, 0, 0, "gemini")
    r = client.get("/api/failures", headers=H).json()
    assert r["entries"] == [] and r["history_failures"] == 2 and r["enabled"] is True
    assert client.post("/api/failures/rebuild", headers=H).json()["count"] == 2
    r = client.get("/api/failures", headers=H).json()
    assert {e["gap"] for e in r["entries"]} == {"Answers only you can give", "Sites that need an account"}
    needs = next(e for e in r["entries"] if e["status"] == "needs_input")
    assert needs["missing"] == ["What is your expected CTC?"] and needs["found_on"] == "Naukri"
    assert r["summary"]["missing"] == [["What is your expected CTC?", 1]]
    text = client.get("/api/failures/text", headers=H).json()["text"]
    assert "Missing data:\n  - What is your expected CTC?" in text and "What would fix it:" in text
    assert client.put("/api/settings", headers=H, json={"failure_log": False}).json()["settings"]["failure_log"] is False
    client.delete("/api/failures", headers=H)
    assert client.get("/api/failures", headers=H).json()["entries"] == []
