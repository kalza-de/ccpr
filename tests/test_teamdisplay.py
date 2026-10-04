from ccpr.teamdisplay import format_team


def test_empty_phase_team_still_shows_the_always_available_core_pack():
    assert format_team([]) == "(none) + core pack"


def test_phase_team_is_listed_before_the_core_pack_marker():
    assert format_team(["debugger", "senior-developer"]) == "debugger, senior-developer + core pack"
