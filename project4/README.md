# TODO: your project title

**Author:** Cameron Berryman
**DS 3022 Data Project 4, Fall 2026**

> There is no interview for this project: this README is where you explain and defend your pipeline. Fill in the title, your name and every italic placeholder, then delete this note. Keep the headings: `kit/check_project.py` looks for them.

## How to run

_(replace: the exact commands, in order, from a fresh clone of your repository. A classmate will follow them on Thu 03 Dec without asking you. Include the virtual environment, the four terminals (emulator, `kit/stack.py create`, `kit/local_lambda.py`, `chalice local`), uploading files with `kit/doors.py`, the check and the tests:)_

```bash
cd project4
python kit/check_project.py
```

## Architecture

_(replace: a diagram (an image in docs/ or a text diagram) of reader files → bucket → trigger → `on_file` → your table(s) → routes, plus the error path (retries, dead-letter queue, redrive). Use your own names.)_

## Data model

One table, `access`, with a generic partition key `PK` and sort key `SK` (both strings). Each valid event is written as **three items**, one per access pattern. Each item is a full copy of the event's six fields under a different key. The prefixes `BLDG#`, `USER#` and `EVENT#` keep the three kinds of key apart in the same attributes. The `file_log` table (key `file_key`) records one row per uploaded file.

| Pattern | Table | Partition key (`PK`) | Sort key (`SK`) | Operation |
|---|---|---|---|---|
| P1 building + day | access | `BLDG#<building_code>#<YYYY-MM-DD>` | `<access_time>#<event_id>` | Query (ascending) |
| P2 user, newest first | access | `USER#<user_identity>` | `<access_time>#<event_id>` | Query (`ScanIndexForward=False`, `Limit=N`) |
| P3 one event | access | `EVENT#<event_id>` | `EVENT` (constant) | GetItem |

### Example keys and items

```json
{"reader": "A01-23", "uploaded_at": "...Z",
 "events": [{"event_id": "A01-23-20261201081523-7f3a",
   "building_code": "A01", "building_door_id": "23",
   "user_identity": "mst3k",
   "access_time": "2026-12-01T08:15:23Z",
   "result": "granted"}]}
```

The examples use the sample event above (`A01-23-20261201081523-7f3a`: user mst3k, building A01, door 23, 2026-12-01T08:15:23Z). One event becomes three items in the `access` table.

| Pattern | Table | Partition key (`PK`) | Sort key (`SK`) | Operation |
|---|---|---|---|---|
| P1 building + day | access | `BLDG#A01#2026-12-01` | `2026-12-01T08:15:23Z#A01-23-20261201081523-7f3a` | Query |
| P2 user, newest first | access | `USER#mst3k` | `2026-12-01T08:15:23Z#A01-23-20261201081523-7f3a` | Query |
| P3 one event | access | `EVENT#A01-23-20261201081523-7f3a` | `EVENT` | GetItem |

**P1 item (building + day)**
```json
{"PK": "BLDG#A01#2026-12-01",
 "SK": "2026-12-01T08:15:23Z#A01-23-20261201081523-7f3a",
 "event_id": "A01-23-20261201081523-7f3a", "building_code": "A01", "building_door_id": "23",
 "user_identity": "mst3k", "access_time": "2026-12-01T08:15:23Z", "result": "granted"}
```

**P2 item (user)**
```json
{"PK": "USER#mst3k",
 "SK": "2026-12-01T08:15:23Z#A01-23-20261201081523-7f3a",
 "event_id": "A01-23-20261201081523-7f3a", "building_code": "A01", "building_door_id": "23",
 "user_identity": "mst3k", "access_time": "2026-12-01T08:15:23Z", "result": "granted"}
```

**P3 item (one event)**
```json
{"PK": "EVENT#A01-23-20261201081523-7f3a", "SK": "EVENT",
 "event_id": "A01-23-20261201081523-7f3a", "building_code": "A01", "building_door_id": "23",
 "user_identity": "mst3k", "access_time": "2026-12-01T08:15:23Z", "result": "granted"}
```

## Design decisions

1. **Keys.** I cannot answer all of what is asked here in 2-4 sentences. Here's 2-4 for each separate question:
   - Old key insufficient: For each problem, the event_key epoch time plus access_time combination had two issues. Partitioning is only done by time, so a search by building (P1) or user (P2) requires a scan over the entire table. Additionally, two events at the same second in different areas are overwritten, eliminating the earlier legitimate record of the two. 
   - Cost of writing: Since you need 3 different partition and sorting keys per event, writing creates 3 items per event in the same table, but allows far faster searching using a Query or GetItem instead of a scan. 
   - P1 solution: To query over events in the same building on the same day, the partition key must use the building code and date of entry, taken from UTC date of access_time. Sorting needs to be done by age (access time) but should only overwrite true duplicate events (event ID has a hash value so only events that were actually sent twice would be overwritten). 
   - P2 solution: To query over events by the same user, the partition key must be the user id to keep all of the same user's records together. Sorting must happen by age (access time) but shouldn't overwrite events at different doors within the same second by the same user (event ID includes door ID).  
   - P3 solution: Partition by event ID, which is comprised of location, time, and a randomized 2-byte hash to differentiate events at the same time and place. To erase a real event with this partition key, you would need two concurrent real events at the same door and have to roll the exact same hash code out of 2^16 different options for both of them, which is very unlikely. GetItem only retrieves one event but requires the sort key if one exists. Since sorting is unnecessary for this particular problem (always fetch 1), the sorting key is a constant, EVENT.
2. **Hot partitions.** _(replace: which partition gets the most writes at 08:30 on a Monday? What would you change if the university had 100 times more readers?)_
3. **Idempotency.** _(replace: what makes two events "the same"? What happens, item by item, on a re-uploaded file, a reader retry and an event repeated inside one file?)_
4. **Data errors vs infrastructure errors.** _(replace: which problems you record and return, which you let raise, and why. Give one example of each from your chaos round.)_
5. **Time.** _(replace: why you store UTC, what happens to an event at 00:30+01:00, and how late events (card C6) end up on the right day.)_
6. **Cost and limits.** _(replace: at 1 million events a day in files of 50 events, about how many Lambda invocations a month, and what they cost (use the AWS pricing page; cite it). How many DynamoDB writes does your design make, and what do they cost on demand? When would you stop using Lambda for this?)_

## Chaos round

| Card | Prediction | What I did | Numbers before → after | Explanation |
|---|---|---|---|---|
| C1 Same file twice | TODO | TODO | TODO | TODO |
| C4 Broken config, DLQ, redrive | TODO | TODO | TODO | TODO |
| TODO (C2, C3, C5 or C6) | TODO | TODO | TODO | TODO |

![Lambda terminal during card C4](docs/TODO.png)

## API

_(replace: one example call and a shortened response for each of the five routes, taken from your own running API.)_

## Tests

_(replace: how to run them, how many there are, what they cover (one line per test or group), and one test you made fail on purpose to prove it can fail.)_

![check_project.py output](docs/TODO.png)

## Reflection

_(replace: about 150 words, first person. What did you learn about event-driven and serverless systems that you did not know before Thu 19 Nov? Compare this pipeline with Project 2 or Project 3: when would you choose each style?)_

## Acknowledgements

_(replace: everyone who helped you and how (classmates, instructor, online sources), code you reused (for example from s3_lambda/ in this repository), and any AI assistance: what for, and how you checked the result. Write "None" if there is nothing to declare.)_
