"""Drive new/changed detection + post-sync rule matching (the pure helpers inside the
operator/action codeblocks)."""

import runpy
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3] / "onboarding_setup"


def _codeblock(rel: str) -> dict:
    ns: dict = {}
    exec(runpy.run_path(str(_ROOT / rel))["codeblock"]["main.py"], ns)
    return ns


def test_drive_classify_and_tags():
    d = _codeblock("operators/Drive/DriveToLeastActionKnowledge.py")
    assert d["_classify"](None, "a", "t1") == "baseline"
    assert d["_classify"]({}, "a", "t1") == "new"
    assert d["_classify"]({"a": "t1"}, "a", "t1") == "unchanged"
    assert d["_classify"]({"a": "t1"}, "a", "t2") == "changed"
    assert d["_type_tag"]("application/vnd.google-apps.spreadsheet") == "type-sheet"
    assert d["_type_tag"]("text/markdown") == "type-text"
    assert d["_type_tag"]("image/png") == "type-file"
    assert d["_slug"]("Daily  Standups") == "daily-standups"


def test_rule_matching():
    m = _codeblock("actions/LeastActionLabs/LeastActionInvokeAgent.py")["_matches"]
    hay = "daily standup notes by gemini type-doc folder-standups drive-new"
    assert m("*", hay)
    assert m("standup", hay)
    assert m("folder-standups + type-doc + drive-new", hay)
    assert not m("type-sheet + drive-new", hay)
    assert not m("drive-changed", hay)
    assert not m("+", hay)


def test_github_pr_card():
    g = _codeblock("operators/Github/GithubToLeastActionRequests.py")
    tags, text = g["_pr_card"](
        {
            "user": {"login": "Amogha"},
            "state": "open",
            "merged": False,
            "head": {"ref": "feat", "sha": "abcdef123"},
            "base": {"ref": "main"},
            "changed_files": 2,
            "additions": 5,
            "deletions": 1,
            "commits": 3,
            "body": "adds x",
        },
        [
            {
                "filename": "a.py",
                "status": "modified",
                "additions": 5,
                "deletions": 1,
                "patch": "@@ -1 +1 @@ -x +y",
            },
            {"filename": "b.py"},
        ],
    )
    assert tags == ["author-amogha", "state-open"]
    assert (
        "+y" in text
        and "--- b.py" in text
        and "feat -> main" in text
        and "a.py, b.py" in text
        and "abcdef1" in text
    )


def test_slack_mention_cards():
    import time

    s = _codeblock("operators/Slack/SlackToLeastActionRequests.py")
    now = str(time.time())
    old = str(time.time() - 7200)
    summary = {
        "ts": old,
        "bot_id": "B1",
        "text": "*Weekly Project Summary* ...",
        "reply_count": 2,
        "latest_reply": now,
    }
    thread = [
        summary,
        {"ts": now, "user": "UG", "thread_ts": old, "text": "<@UBOT> which sheet and tab?"},
        {"ts": now, "user": "US", "thread_ts": old, "text": "no mention here"},
    ]
    calls = {
        "auth.test": {"ok": True, "user_id": "UBOT", "user": "desk-agent"},
        "conversations.replies": {"ok": True, "messages": thread},
    }
    s["_slack_get"] = lambda bot, method, params: calls[method]
    msgs = [
        summary,
        {"ts": now, "user": "UG", "text": "<@UBOT> status?"},
        {"ts": now, "bot_id": "B1", "text": "<@UBOT> my own reply"},
        {"ts": old, "user": "UG", "text": "<@UBOT> too old"},
    ]
    cards = s["_mention_cards"]("xoxb", "C1", msgs)
    assert [c[1].split("Question: ")[1].split("\n")[0] for c in cards] == [
        "which sheet and tab?",
        "status?",
    ]
    assert (
        "thread_ts: " + old in cards[0][1]
        and "you (the agent): *Weekly Project Summary*" in cards[0][1]
    )
    assert cards[0][2] == ["slack", "mention"]
    assert not s["_human"]({"bot_id": "B1"}) and not s["_human"]({"subtype": "channel_join"})
