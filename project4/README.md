# TODO: your project title

**Author:** Cameron Berryman
**DS 3022 Data Project 4, Fall 2026**

> There is no interview for this project: this README is where you explain and defend your pipeline. Fill in the title, your name and every italic placeholder, then delete this note. Keep the headings: `kit/check_project.py` looks for them.

## How to run

_(replace: the exact commands, in order, from a fresh clone of your repository. A classmate will follow them on Thu 03 Dec without asking you. Include the virtual environment, the four terminals (emulator, `kit/stack.py create`, `kit/local_lambda.py`, `chalice local`), uploading files with `kit/doors.py`, the check and the tests:)_

**SETUP (Apple Silicon)**
Clone this repository from GitHub.

Set up a virtual environment with project dependencies:
```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Open three new bash windows. You should have four total.  
In the first one (Moto server):
```bash
moto_server -p 9324
```
In the second one (Lambda console):
```bash
cd project4
python kit/stack.py create
python kit/local_lambda.py
```
In the third one (Chalice):
```bash
cd project4/access-events
chalice local --stage local --port 8000 # Make sure port 8000 isn't being used by another application
```
In the fourth one (Workstation):  
Ensure the structure is working correctly by testing first:
```bash
cd project4/access_events
pytest -q
```
The check should return 14 periods on one line followed by `14 passed in #.## seconds` on the next.  

Upload two files to the bucket by using:
```bash
cd ..
python kit/doors.py normal --files 2
```
Read the Lambda terminal to see if the files landed. Each file should display a log like this: 
```log
access-events - INFO - uploads/C03-34/20261201T123433-451d.json: 8 stored, 0 rejected
13:34:33 local-lambda INFO REPORT uploads/C03-34/20261201T123433-451d.json attempt 1: 20 ms -> {'file': 'uploads/C03-34/20261201T123433-451d.json', 'status': 'ok', 'valid': 8, 'rejected': 0}
```
Files that land in the bucket are sent to the `project4/out` folder. 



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

Card 1  
uploads/E05-54/20261130T155522-3d57.json
Building E05, Door 54

| Card | Prediction | What I did | Numbers before → after | Explanation |
|---|---|---|---|---|
| C1 Same file twice | File should land but events shouldn't duplicate, records with the exact same credentials automatically overwrite the existing ones  | Sent a file with doors.py and copied its key, checked counts through API calls and lambda server. Re-sent file, re-checked counts. | Files: 6 -> 6. Records: 7 -> 7. | The file landing in the bucket automatically replaces its old copy since it has the same key and its contents automatically replace the old table values since they have the same keys |
| C4 Broken config, DLQ, redrive | Files should try to go to the table 3 times (max attempts), but fail, since the table they're trying to go to doesn't exist. Files will land in the bucket but their records will go to the dead-letter queue instead. Redriving the files should put them through the pipeline normally and have the records land correctly. | Shut off lambda console. Set the table routing to "acess" instead of "access" in the Amazon Chalice config, then restarted Lambda. Ran redrive without go. Changed the table back to the correct name and rebooted Lambda console. Redrove files to having just arrived. | Files: 7 -> 9. Records for those two buildings: 0 -> 3 and 0 -> 11 | Files tried to land in table but failed, sent to DLQ. Redrive noted the files in the DLQ. After correcting the table name, redriving the records made their records landed correctly. |
| C2 Retry | File should land separately from the old one but its records should replace the old ones and not increase the count since they have the same keys | Retried with doors.py with the same key, then checked file and record counts for that day with API call | Files: 6 -> 7. Records: 7 -> 7 | See previous explanation: file lands with new key so it is kept, but records have the same values and partition/sort keys are based on the values of the file so they replace the old ones with the same values|

![Lambda terminal during card C4](docs/C4-lambda-console.png)

## API

_(replace: one example call and a shortened response for each of the five routes, taken from your own running API.)_

## Tests

There are 14 tests. You run them by using this command from the access-events subfolder:
```bash
pytest -q
```
The test suite is written with pytest and lives in the tests subfolder of access-events (project4/access-events/tests). The test I failed on purpose was test_rules, where I deleted one of the data quality rules (door code out of range) and the test case with an out-of-range door condition failed.

| Test | Function |
|---|---|
| `test_good_file_then_building_route` | |
| `test_same_file_twice_and_duplicate_inside_file` | |
| `test_user_route_newest_first` | |
| `test_event_route_and_404` | |
| `test_after_hours` | |
| `test_broken_json_is_rejected_not_raised` | |
| `test_missing_date_is_400` | |
| `test_rules` | 7 tests combined into one function. These tests are to assert that the data quality rules for incoming records work. For example, a building code that's not part of the complex, a door code that's out of range, an unauthorized user, etc.|

_(replace: how to run them, how many there are, what they cover (one line per test or group), and one test you made fail on purpose to prove it can fail.)_

![check_project.py output](docs/pytest.png)

## Reflection

_(replace: about 150 words, first person. What did you learn about event-driven and serverless systems that you did not know before Thu 19 Nov? Compare this pipeline with Project 2 or Project 3: when would you choose each style?)_

## Acknowledgements

_(replace: everyone who helped you and how (classmates, instructor, online sources), code you reused (for example from s3_lambda/ in this repository), and any AI assistance: what for, and how you checked the result. Write "None" if there is nothing to declare.)_
