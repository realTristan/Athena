from athena.domain.enums import MatchStatus, TeamColour


def test_labels() -> None:
    assert TeamColour.BLUE.label == "Blue"
    assert MatchStatus.ROLLED_BACK.label == "Rolled back"
