from email.message import EmailMessage

from jobforge.mail import parse

HOST = "postman.wd108.myworkdayjobs.com"


def _msg(subject: str, html: str, sender: str = "Postman <postman@myworkday.com>") -> EmailMessage:
    m = EmailMessage()
    m["Subject"], m["From"] = subject, sender
    m.set_content(html, subtype="html")
    return m


def test_finds_the_link_on_the_company_host():
    m = _msg("Verify your candidate account",
             f'<a href="https://{HOST}/en-US/External/activate/abc123?redirect=x&amp;y=1">Verify Account</a>'
             '<a href="https://www.workday.com/privacy">Privacy</a>')
    found = parse(m, HOST, "postman")
    assert found and found.link == f"https://{HOST}/en-US/External/activate/abc123?redirect=x&y=1"


def test_finds_a_code_when_there_is_no_link():
    m = _msg("Workday verification code", "<p>Your verification code is: <b>482913</b></p><p>postman careers</p>")
    found = parse(m, HOST, "postman")
    assert found and found.code == "482913" and not found.link


def test_ignores_other_companies_and_non_workday_mail():
    other = _msg("Verify your account", '<a href="https://adobe.wd5.myworkdayjobs.com/x/activate/1">go</a>')
    assert parse(other, HOST, "postman") is None
    news = _msg("Postman newsletter", "<p>postman news, verify nothing</p>", sender="news@postman.com")
    assert parse(news, HOST, "postman") is None
