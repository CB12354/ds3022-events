from datetime import datetime
"""Your key design: how one event becomes DynamoDB item(s), and the keys each route queries.

The three access patterns (BRIEF.md) must each be answered by a Query or a GetItem,
never a Scan:
  P1  every access to building B on UTC day D, oldest first
  P2  the latest N accesses of user U, newest first
  P3  one event by its event_id

Write your design here first (it becomes "Data model" in your README):
  3 tables, one write per table per event
  Table 1: Access (access) (Solves P3 with GetItem)
    PK: event_id = <event_id>
    SK: N/A
  Table 2: BuildingDailyEntries (tbl_building_daily_entries) (Solves P1 with Query)
    PK: bldg_date = <building_code>#<YYYY-MM-DD>
    SK: time_id = <access_time>#<event_id>
  Table 3: UserEntries (tbl_user_entries) (Solves P2 with Query)
    PK: user_identity = <user_identity>
    SK: time_id = <access_time>#<event_id>
"""
FIELDS = ["event_id", "building_code", "building_door_id", "user_identity", "access_time", "result"]

def building_pk(event):
  bc = event["building_code"]
  utc_time = datetime.fromisoformat(event["access_time"])
  date = str(utc_time.date())
  return f"{bc}#{date}"
  

def items_for(event):
    """TODO A2: the item(s) to write for one valid, normalised event.
    Writing the same event again must produce exactly the same keys (idempotent)."""
    sk = f"{event["access_time"]}#{event["event_id"]}"
    return [
      {"PK" : event["event_id"]},       # Access table
      {"PK" : building_pk(event), "SK" : sk}, # Building entries table
      {"PK" : f"{event["user_identity"]}", "SK" : sk}  # User entries table
    ]


def public(item):
    """The event as the API returns it: the six FIELDS only, without your key attributes."""
    return {f: item[f] for f in FIELDS if f in item}
