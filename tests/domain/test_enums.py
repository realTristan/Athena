from athena.domain.enums import Access, MatchStatus, TeamColour


def test_labels() -> None:
    assert TeamColour.BLUE.label == "Blue"
    assert MatchStatus.ROLLED_BACK.label == "Rolled back"
    assert Access.SERVER_ADMIN.label == "Server admin"
