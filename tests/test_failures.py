import json

from jobforge import failures

JOB = {"id": "j1", "title": "Backend Engineer", "company": "Acme", "url": "https://acme.wd1.myworkdayjobs.com/x/1",
       "source": "indeed"}


def test_each_reason_has_a_kind_and_a_fix():
    for reason, d in failures.RULES.items():
        assert d.kind in failures.KINDS and d.why and d.fix, reason
    assert failures.diagnose("blocked", "step_limit").kind == "capability"
    assert failures.diagnose("needs_input", "missing_info").kind == "missing_data"
    assert failures.diagnose("failed", "model_error").kind == "setup"
    assert failures.diagnose("blocked", "closed").kind == "site"
    assert failures.diagnose("failed", "error").kind == "bug"
    assert failures.diagnose("blocked", "Naukri refused the session: log in again").gap == "Sites that need an account"
    assert failures.diagnose("blocked", "something new").gap == "Other"
    # the AI said "closed", the text says the browser tab went away: that's not a closed posting
    assert failures.diagnose("blocked", "closed", "The browser target page was closed or unavailable.").gap == \
        "Browser closed mid-application"
    assert failures.diagnose("failed", "error", "RateLimitError: quota exceeded").gap == "AI provider errors"


def test_what_counts_as_a_failure():
    assert failures.is_failure("blocked", "login") and failures.is_failure("failed", "timeout")
    assert not failures.is_failure("submitted", "") and not failures.is_failure("ready", "dry_run")
    assert not failures.is_failure("skipped", "platform_off")  # your choice, not a gap
    assert not failures.is_failure("failed", "cancelled")  # you pressed Stop


def test_entries_are_written_readably_and_survive_a_torn_line(tmp_path):
    proof = tmp_path / "proof" / "j1-1"
    proof.mkdir(parents=True)
    (proof / "transcript.txt").write_text("\n".join(f"step {i}" for i in range(30)))
    e = failures.build(JOB, "auto", "blocked", "step_limit", "ran out of steps", steps=15, seconds=88.04,
                       model="gemini", proof=str(proof), missing=["  Notice period ", "Notice period", ""])
    assert e.platform == "Workday" and e.found_on == "Indeed" and e.missing == ["Notice period"]
    assert e.last_steps[-1] == "step 29" and len(e.last_steps) == failures.TAIL_LINES
    failures.record(tmp_path, e)
    with (tmp_path / "logs" / failures.DATA_NAME).open("a") as out:
        out.write('{"broken": ')  # a crash mid-write
    failures.record(tmp_path, failures.build(JOB, "auto", "blocked", "captcha", "puzzle"))
    text = (tmp_path / "logs" / failures.LOG_NAME).read_text()
    assert "Platform:   Workday (found on Indeed)" in text and "  | step 29" in text and "88 s" in text
    entries = failures.read(tmp_path)
    assert [x["reason"] for x in entries] == ["step_limit"]  # the torn line swallowed the next one: never a crash
    s = failures.summary(entries)
    assert s["gaps"][0]["gap"] == "Long or unusual forms" and s["kinds"] == {"capability": 1}


def test_files_roll_over_instead_of_growing_forever(tmp_path, monkeypatch):
    monkeypatch.setattr(failures, "MAX_BYTES", 200)
    for _ in range(5):
        failures.record(tmp_path, failures.build(JOB, "auto", "blocked", "login", "x" * 100))
    logs = tmp_path / "logs"
    assert (logs / (failures.DATA_NAME + ".1")).is_file()
    assert all(json.loads(ln) for ln in (logs / failures.DATA_NAME).read_text().splitlines())


def test_recording_never_raises(tmp_path):
    blocker = tmp_path / "home"
    blocker.write_text("a file where the folder should be")
    failures.record(blocker, failures.build(JOB, "auto", "blocked", "login", "x"))  # no exception
