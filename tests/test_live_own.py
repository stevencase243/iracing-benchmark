""""My settings" follows the person's iRacing file while the app is open, without losing edits made here."""
import os

from irbench import gui


def test_rows_not_edited_here_take_the_new_values():
    old = {"SSAO": "0", "MaxCarsToDraw": "20", "ShadowDetail": "1"}
    rows = {"SSAO": "0", "MaxCarsToDraw": "20", "ShadowDetail": "3"}          # Shadows edited in the app
    new = {"SSAO": "1", "MaxCarsToDraw": "30", "ShadowDetail": "0"}           # all three changed in iRacing
    merged, moved = gui.merge_own(old, rows, new)
    assert merged == {"SSAO": "1", "MaxCarsToDraw": "30", "ShadowDetail": "3"}
    assert moved == ["SSAO", "MaxCarsToDraw"]


def test_nothing_moves_when_the_file_is_the_same():
    old = {"SSAO": "0"}
    assert gui.merge_own(old, {"SSAO": "1"}, dict(old)) == ({"SSAO": "1"}, [])


def test_file_signature_changes_when_the_file_is_saved(tmp_path):
    p = tmp_path / "x.ini"
    assert gui.file_sig(p) is None
    p.write_text("a=1\n")
    s1 = gui.file_sig(p)
    p.write_text("a=10\n")
    os.utime(p, ns=(s1[0] + 10**9, s1[0] + 10**9))
    assert gui.file_sig(p) != s1
