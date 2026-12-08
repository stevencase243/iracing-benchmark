from irbench import irsdk

QUOTED = '''WeekendInfo:
 TrackDisplayName: "Daytona International Speedway"
 TimeOfDay: 12:00 am
CameraInfo:
 Groups:
 - GroupNum: 1
   GroupName: "Nose"
 - GroupNum: 9
   GroupName: "Cockpit"
'''


def test_quoted_values_since_december_2026_update():
    assert irsdk.cockpit_group(QUOTED) == 9
    assert irsdk.info_value(QUOTED, "TrackDisplayName") == "Daytona International Speedway"
    assert irsdk.info_value(QUOTED, "TimeOfDay") == "12:00 am"


def test_unquoted_values_still_read():
    old = QUOTED.replace('"', "")
    assert irsdk.cockpit_group(old) == 9
    assert irsdk.info_value(old, "TrackDisplayName") == "Daytona International Speedway"
