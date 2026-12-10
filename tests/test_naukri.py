from jobforge.apply import naukri

URL = "https://www.naukri.com/job-listings-full-stack-developer-java-react-js-coforge-noida-5-to-10-years-261126033639"
QUESTIONS = [
    {"questionId": "q1", "questionName": "How many years of experience do you have in Java?", "questionType": "Text Box",
     "answerOption": {"0": "", "1": ""}},
    {"questionId": "q2", "questionName": "Are you willing to relocate to Noida?", "questionType": "Radio Button",
     "answerOption": {"0": "Yes", "1": "No"}},
    {"questionId": "q3", "questionName": "Skills you know", "questionType": "Check Box",
     "answerOption": {"0": "Java", "1": "React", "2": "Go"}},
]


def test_job_id_and_host():
    assert naukri.job_id(URL) == "261126033639"
    assert naukri.job_id("https://www.naukri.com/job-listings?jobId=123456789012&x=1") == "123456789012"
    assert naukri.job_id("https://www.naukri.com/mnjuser/homepage") == ""
    assert naukri.is_naukri(URL) and not naukri.is_naukri("https://naukri.com.evil.example/x")


def test_questions_become_fields_and_answers_go_back_in_naukris_form():
    fields = naukri.to_fields(QUESTIONS)
    assert [(f.ref, f.kind, f.required) for f in fields] == [("q1", "text", True), ("q2", "select", True),
                                                               ("q3", "checkboxes", True)]
    assert fields[0].options == [] and fields[1].option_labels == ["Yes", "No"]
    out = naukri.to_answers(fields, {"q1": "4", "q2": "Yes", "q3": "Java; React"})
    assert out == {"q1": "4", "q2": ["Yes"], "q3": ["Java", "React"]}


def test_reading_replies():
    jid = "261126033639"
    assert naukri.read_reply(200, {"jobs": [{"jobId": jid, "status": 200, "message": "Applied"}]}, jid)[0] == "applied"
    kind, _, qs = naukri.read_reply(200, {"jobs": [{"jobId": jid, "questionnaire": QUESTIONS}]}, jid)
    assert kind == "questions" and len(qs) == 3
    assert naukri.read_reply(401, {"message": "expired"}, jid)[0] == "login"
    assert naukri.read_reply(200, {"message": "You have already applied to this job"}, jid)[0] == "already"
    assert naukri.read_reply(200, {"jobs": [{"jobId": jid, "status": 500}]}, jid)[0] == "error"


def test_apply_body():
    details = {"jobDetails": {"keySkills": {"preferred": [{"label": "Java"}], "other": [{"label": "AWS"}, {}]}}}
    body = naukri.apply_body("1", details, {"1": {"answers": {"q": "x"}}})
    assert body["strJobsarr"] == ["1"] and body["applyData"] == {"1": {"answers": {"q": "x"}}}
    assert body["mandatory_skills"] == ["Java"] and body["optional_skills"] == ["AWS"]
    assert "applyData" not in naukri.apply_body("1", None)
