"""Rules learned from real dry runs (2026-12-10)."""

from jobforge.apply.answers import profile_value, tidy
from jobforge.apply.fields import Field

PROFILE = {"phone": "+91 9876543210", "email": "a@example.com", "github": "https://github.com/me", "first_name": "Akash"}


def f(label: str, kind: str = "text") -> Field:
    return Field("r", kind, label, True)


def test_a_whole_question_is_not_a_phone_box():
    # Workable: "mobile" in a question about mobile apps once got the phone number.
    q = "Describe any experience you have developing, maintaining, testing, or supporting mobile applications on iOS"
    assert profile_value(f(q), PROFILE) is None
    assert profile_value(f("Mobile number"), PROFILE) == "+91 9876543210"
    assert profile_value(f("What is your email address?"), PROFILE) == "a@example.com"


def test_a_long_question_asking_for_a_link_still_gets_it():
    q = "Please provide a link to your GitHub profile, portfolio, or a software project you have built. If you have"
    assert profile_value(f(q), PROFILE) == "https://github.com/me"


def test_an_echoed_question_is_cut_from_the_answer():
    q = "Have you worked in the hospitality, hotel or restaurant industry?"
    assert tidy(f(q), f"{q} NO", False) == "NO"
    assert tidy(f("Notice period"), "Notice period is 30 days", False) == "Notice period is 30 days"  # too short to cut


def test_your_phone_left_in_a_question_box_by_an_old_draft_is_answered_again():
    from jobforge.apply.answers import _misplaced

    q = "Describe any experience you have developing mobile applications on iOS or Android, with frameworks"
    assert _misplaced(Field("r", "textarea", q, True, value="+91 9876543210"), PROFILE)
    assert not _misplaced(Field("r", "tel", "Phone", True, value="+91 9876543210"), PROFILE)
    assert not _misplaced(Field("r", "textarea", q, True, value="Built a Flutter app"), PROFILE)


def test_boxes_sharing_one_label_get_their_own_names():
    from jobforge.apply.fields import _tell_apart

    boxes = [Field(str(i), "text", "Address*", True, name=n) for i, n in
             enumerate(["resumator-address-value", "resumator-city-value", "resumator-state-value", "resumator-zip-value"])]
    _tell_apart(boxes)
    assert [b.label for b in boxes] == ["address: Address*", "city: Address*", "state: Address*", "zip: Address*"]
    plain = [Field("a", "text", "Name", True), Field("b", "text", "Name", True)]
    _tell_apart(plain)
    assert [b.label for b in plain] == ["Name (1 of 2)", "Name (2 of 2)"]


def test_address_boxes_find_your_saved_answers(tmp_path):
    from jobforge import db as dbm

    db = dbm.DB(tmp_path / "t.db")
    db.remember("Street Number", "Phase 1", "user")  # saved first: order must not decide
    db.remember("Address Line 1", "Jain PG, Phase 1", "user")
    db.remember("Postal Code", "411057", "user")
    assert db.recall("address: Address*")["answer"] == "Jain PG, Phase 1"
    assert db.recall("postal: Address*")["answer"] == "411057"
    assert db.recall("Street Number")["answer"] == "Phase 1"


def test_page_furniture_is_dropped_but_questions_mentioning_it_are_kept():
    from jobforge.apply.fields import FURNITURE

    assert all(FURNITURE.search(t) for t in ["Search", "Search jobs", "Language", "Select language", "Sort by"])
    assert not any(FURNITURE.search(t) for t in [
        "Core Programming Languages - Rate your proficiency in Python/Java/Go*", "Languages you speak*"])
