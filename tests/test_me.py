from jobforge import me
from jobforge.db import DB

FILE = """
personal: {first_name: "Akash", email: "new@example.com", phone: ""}
address: {line_1: "Jain PG, Phase 1", city: "Pune", postal_code: "411057"}
work_experience:
  - {title: "Dev", company: "TCS", start: "July 2025", end: "Present"}
answers:
  "Need sponsorship?": "No"
  "Notice period": ""
"""


def test_file_wins_and_answers_follow_edits(tmp_path):
    (tmp_path / "resume.pdf").write_bytes(b"x")
    info = tmp_path / "my_info.yaml"
    info.write_text(FILE)
    db = DB(tmp_path / "t.db")
    db.save_profile({"first_name": "AKASH", "email": "old@example.com", "phone": "123"}, "text")
    me.sync(db, str(tmp_path / "resume.pdf"))
    profile, _ = db.profile()
    assert profile["email"] == "new@example.com" and profile["phone"] == "123"  # empty in the file keeps the resume's
    assert profile["current_company"] == "TCS" and profile["address_line_1"] == "Jain PG, Phase 1"
    assert db.recall("Need sponsorship?")["answer"] == "No" and db.recall("Postal Code")["answer"] == "411057"
    assert db.recall("Notice period") is None and db.recall("Email")["answer"] == "new@example.com"
    info.write_text(FILE.replace('"Need sponsorship?": "No"', ""))  # deleted from the file: gone from the bank
    me.sync(db, str(tmp_path / "resume.pdf"))
    assert db.recall("Need sponsorship?") is None


def test_bad_file_is_a_clear_error(tmp_path):
    (tmp_path / "my_info.yaml").write_text("answers: [1, 2]")
    try:
        me.sync(DB(tmp_path / "t.db"), str(tmp_path / "resume.pdf"))
    except me.InfoError as error:
        assert "answers" in str(error)
    else:
        raise AssertionError("expected InfoError")
