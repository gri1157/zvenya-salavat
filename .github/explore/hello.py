import sys
sys.path.insert(0, ".github/server"); import api
print("se_name:", api.se_name("Динамо СПб СПб"))
print("toros next:", api.team_next("toros", __import__("time").time()))
