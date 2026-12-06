from orchestrator.inbox import classify_message, should_alert


def test_actionable_messages_alert():
    samples = {
        "offer": "We are pleased to offer you the role",
        "assessment": "Please complete this coding challenge",
        "interview": "Can you do a phone screen next week",
        "recruiter_reply": "A recruiter wrote about the team",
    }
    for category, text in samples.items():
        assert classify_message(text) == category
        assert should_alert(category) is True


def test_offer_wins_when_a_note_also_mentions_an_interview():
    text = "We are pleased to offer the role and would like to schedule a quick interview"
    assert classify_message(text) == "offer"


def test_assessment_wins_when_the_interview_is_only_context():
    text = "Finish the take-home before the onsite interview"
    assert classify_message(text) == "assessment"


def test_routine_mail_stays_quiet():
    quiet = (
        "Your application was received",
        "Newsletter: roles you might like",
        "Thanks for applying. We will write if there is a match.",
        "",
    )
    for text in quiet:
        assert classify_message(text) == "other"
        assert should_alert("other") is False
