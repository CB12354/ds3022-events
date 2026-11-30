"""Your key design: how one event becomes DynamoDB item(s), and the keys each route queries.

The three access patterns (BRIEF.md) must each be answered by a Query or a GetItem,
never a Scan:
  P1  every access to building B on UTC day D, oldest first
  P2  the latest N accesses of user U, newest first
  P3  one event by its event_id

Write your design here first (it becomes "Data model" in your README):
  One table (access), three writes per event
  Keys to solve P1 with Query:
    PK = BLDG#<building_code>#<YYYY-MM-DD>
    SK = <access_time>#<event_id>
  Keys to solve P2 with Query:
    PK = USER#<user_identity>
    SK = <access_time>#<event_id>
  Keys to solve P3 with GetItem:
    PK = EVENT#<event_id>
    SK = EVENT
"""
FIELDS = ["event_id", "building_code", "building_door_id", "user_identity", "access_time", "result"]


def building_pk(code, date):
    return f"BLDG#{code}#{date}"


def user_pk(user):
    return f"USER#{user}"


def event_pk(event_id):
    return f"EVENT#{event_id}"


def items_for(event):
    """The items to write for one valid, normalised event. Same event -> same keys (idempotent)."""
    sk = f"{event['access_time']}#{event['event_id']}"
    date = event["access_time"][:10]
    return [
        {"PK": building_pk(event["building_code"], date), "SK": sk, **event},
        {"PK": user_pk(event["user_identity"]), "SK": sk, **event},
        {"PK": event_pk(event["event_id"]), "SK": "EVENT", **event},
    ]


def public(item):
    """Strip the keys: return the event as the API contract describes it."""
    return {f: item[f] for f in FIELDS if f in item}
