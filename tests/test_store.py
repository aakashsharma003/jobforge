from pathlib import Path

from jobforge import db as dbm
from jobforge.apply.agent import guides_for, load_guides
from jobforge.config import Config
from jobforge.rank import gate


def make_db(tmp_path: Path) -> dbm.DB:
    return dbm.DB(tmp_path / "t.db")


def test_same_job_on_two_sites_is_marked_duplicate(tmp_path):
    db = make_db(tmp_path)
    a = db.add_job(url="https://jobs.lever.co/acme/1?utm_source=x", title="Backend Engineer", company="Acme Pvt Ltd")
    assert db.add_job(url="https://jobs.lever.co/acme/1", title="Backend Engineer", company="Acme") is None  # same URL
    b = db.add_job(url="https://www.naukri.com/job/123", title="Backend Engineer (Python)", company="ACME")
    assert db.job(a)["status"] == dbm.NEW
    assert db.job(b)["status"] == dbm.DUPLICATE


def test_answer_memory_matches_other_wordings_and_user_answers_win(tmp_path):
    db = make_db(tmp_path)
    db.remember("What is your notice period?", "30 days", "user")
    assert db.recall("Notice period *")["answer"] == "30 days"
    db.remember("Notice Period", "immediate", "form")  # a form's guess never overwrites yours
    assert db.recall("notice period")["answer"] == "30 days"
    assert db.recall("Expected CTC") is None


def test_questions_are_asked_once_and_cleared_when_answered(tmp_path):
    db = make_db(tmp_path)
    db.ask_later("Expected CTC (annual)", "job1")
    db.ask_later("expected ctc annual", "job2")
    assert len(db.pending()) == 1
    db.remember("Expected CTC (annual)", "12 LPA", "user")
    assert db.pending() == []


def test_gate_skips_senior_roles_for_juniors_and_skip_list(tmp_path):
    cfg = Config(home=tmp_path, skip_companies=["Infosys"])
    junior = {"total_years_experience": 1}
    assert gate({"company": "Acme", "title": "Senior Backend Engineer"}, junior, cfg)
    assert gate({"company": "Infosys Ltd", "title": "Engineer"}, junior, cfg)
    assert not gate({"company": "Acme", "title": "Backend Engineer"}, junior, cfg)
    assert gate({"company": "Acme", "title": "Software Intern"}, {"total_years_experience": 4}, cfg)


def test_site_guides_load_and_match_hosts():
    names = {g.name for g in load_guides()}
    assert {"greenhouse", "lever", "workday", "menus"} <= names
    assert "## greenhouse" in guides_for("https://job-boards.greenhouse.io/acme/jobs/1")
    assert "## menus" in guides_for("https://careers.example.com/x")
    assert "## greenhouse" not in guides_for("https://careers.example.com/x")


def test_values_are_tidied_the_way_a_person_types_them():
    from jobforge.apply.answers import PREVIOUS, tidy
    from jobforge.apply.fields import Field

    given = Field("f0-1", "text", "Given Name(s)*", True)
    phone = Field("f0-2", "tel", "Phone Number*", True)
    assert tidy(given, "AKASH", False) == "Akash"
    assert tidy(given, "Akash", False) == "Akash"
    assert tidy(phone, "+91-9876543210", True) == "9876543210"  # the form asks the country code apart
    assert tidy(phone, "+91-9876543210", False) == "+91-9876543210"
    assert PREVIOUS.search("Have you worked for Postman before?*")  # the wording on Postman's Workday form
