# You're In - An Event-Driven Door Security Log Pipeline

**Author:** Cameron Berryman
**DS 3022 Data Project 4, Fall 2026**

## How to run

**SETUP (Apple Silicon)**  
Clone this repository from GitHub.
```bash
git clone https://github.com/CB12354/ds3022-events.git
# If you have the GitHub CLI (gh) you can alternatively clone it this way:
# gh repo clone CB12354/ds3022-events
cd ds3022-events
```

*It is recommended that you open `ds3022-events` in Visual Studio Code, as future terminals assume that new terminals you open will start from `ds3022-events` and not the root directory.*

Set up a virtual environment with project dependencies:
```bash
python3 -m venv .venv # If python3 doesn't work try python with the same arguments
source .venv/bin/activate
pip install -r requirements.txt
```

Open three new bash windows. You should have four total.  
In the first one (Moto server):
```bash
source .venv/bin/activate
moto_server -p 9324
```
In the second one (Lambda console):
```bash
source .venv/bin/activate
cd project4
python kit/stack.py create
python kit/local_lambda.py
```
In the third one (Chalice):
```bash
source .venv/bin/activate
cd project4/access-events
chalice local --stage local --port 8000 # Make sure port 8000 isn't being used by another application
```
In the fourth one (Workstation):  
Ensure the structure is working correctly by testing first:
```bash
source .venv/bin/activate
cd project4/access-events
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

To check the project for completion: 
```bash
python kit/check_project.py
```

## Architecture

![Architecture diagram](docs/architecture.png)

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
   - Original design comparison: Before the code pack merge, I made a design where each problem had its own table (access for P3, tbl_bldg_day for P1, tbl_user for P2) and the partition and sorting keys didn't use a prefix since they had their own tables and didn't need one. I also didn't use a sorting key for P3, since the partition key was already unique and the sorting key adds unnecessary steps to search. The items for each event are the same, they're just put in different tables.
2. **Hot partitions.** Only one partitioning key changes by time of day, which is the one that already has a unique key per event and will spread evenly among its partitions. For the other two that do not change partitioning based on time of day (P1 and P2), there are far fewer buildings than there are registered users, as there are a fixed 10 buildings but 40 allowed users. As such, the partition(s) with the highest density is/are the one(s) that hash(es) the most frequently used building(s). Assuming that the new card readers that make the volume 100x larger are added to existing buildings, this remains true, and the number of records in those few building partitions would skyrocket. If the volume was that large, you could spread the volume by requiring that search times be by hour instead of by day and adding the UTC time hour as part of the partitioning key for building-day, turning it into building-day-hour. This would allow up to 24x more partitions per day if needed and let the volume spread across the day.
3. **Idempotency.** An event is considered "the same" if it has the same partition and sort keys. A re-uploaded file replaces its old version in the bucket, as they have the same filename. That file's valid values land in the tables, 3 entries in `access` per valid entry, and also replace their old versions since the partition and sort keys of each entry are built from the data. A repeated event in the same file has the same result: same values, same keys, replaces old version without issue. A retry has the new file land separately from its old version without replacing it, but its contents replace the old version's table entries, as they are still the same.
4. **Data errors vs infrastructure errors.** Data structure errors pass through to the file log, simply saying they are rejected, allowing the pipeline to continue if receiving a poisoned message. Non-JSON poison messages are rejected by this pipeline `{"file_key":"uploads/H08-38/20261201T183840-ba69.json","processed_at":"2026-12-01T18:38:40+00:00","status":"rejected","valid":0,"rejected":1,"reasons":["not JSON: Unterminated string starting at: line 23 column 7 (char 593)"]}` and JSON poison events with invalid arguments are ignored `{"file_key":"uploads/J10-16/20261201T183819-8f1c.json","processed_at":"2026-12-01T18:38:19+00:00","status":"partial","valid":10,"rejected":6,"reasons":["R5access_time in the future","R6 result not granted/denied","R4 bad user_identity","R3 door not 10-69","R2 unknown building","R1 missing user_identity"]}`. Infrastructure errors, such as a wrongly named table or a connection failure, raise an error and are retried, passing non-transient failures with 3 attempts to the dead letter queue so they are saved for later. This was seen in Card C4, where the table was misspelled and no data could reach it, so the incoming files were sent to the DLQ until the error was fixed, preventing data loss from the infrastructure failure.
5. **Time.** UTC time allows events across different time zones to be comparable by moving them to the same time zone, so if this company has security events in different complexes across the world then they can be stored under one time zone. Events are adjusted by their time zone to match UTC+0 (Z), so 12:30am at +1 hour is stored as 11:30pm the *previous day* (2026-11-16T00:30+01:00 -> 2026-11-15T23:30:00Z). Late events are logged correctly because they have two different time fields, one for when the swipe actually happened (access_time) and the other for when the message arrived (uploaded_at), and storage is done by access_time. Running `doors.py late --hours 30` on December 1 had this outut: `Uploaded s3://ds3022-access-events/uploads/D04-20/20261201T185833-df18.json  events=8  bad=0  after-hours granted=0 \These events happened on 2026-11-30, about 30 hours before this upload.` landed 8 events that happened on the 31st: `{"building_code":"D04","date":"2026-11-30","count":8,"events":[{"event_id":"D04-20-20261130122857-84b2","building_code":"D04","building_door_id":"20","user_identity":"nr8b","access_time":"2026-11-30T12:28:57Z","result":"granted"},{"event_id":...`
6. **Cost and limits.** (Pricing taken from [AWS Lambda Pricing website](https://aws.amazon.com/lambda/pricing/) and [AWS DynamoDB Pricing website](https://aws.amazon.com/dynamodb/pricing/)) The Lambda requests aren't enough to leave the free tier, but if they did, here are the calculations: Event functions in the US East and Europe Spain regions cost 20 cents per million requests. There are 1,000,000/50 = 20,000 files per day, which means 20,000 Lambda calls per day. For a month with 31 days, that makes 620,000 requests * 0.2/1,000,000 = $0.124 per month. The cost to run the server (duration) is $0.0000166667 per gigabyte-second, and the memory for the lambda server is 128MB -> 0.125 GB. Assuming a per-file runtime of 20ms -> 0.02s per file (see How to Run section for a file log with this time) that makes 620,000 files * 0.02 seconds/file * 0.125 GB = 1550 GB-s, or $0.0258. When combined with the request cost, that makes a grand total of... about 15 cents. The main cost comes when running Dynamo. For the access table which holds all the records, it needs to make 3 writes per event, so that's 3 million writes per day, where each million writes costs $0.78 in US East NoVA and $0.89 in Spain. That's 3,000,000 writes/day * (\$cost per million writes)/1,000,000 writes * 31 days = $72.54 in the US and $82.77 in Spain. The file log table is much less taxing, with only as many writes per month as files (620,000), which results in \$0.48 in the US and \$0.55 in Spain. Lambda itself is cheapest while making high-speed-execution requests in low volumes, since it is pay by request and pay by usage time. If the pipeline changed to where files were uploaded immediately every time the card reader was used, where each file contained a single record, then the file volume would cause costs to inflate and potentially reach the cap of function instances that can run. In that case, a permanent server may be more suited to tackling that workflow.

## Chaos round

Card 1  
uploads/E05-54/20261130T155522-3d57.json
Building E05, Door 54

| Card | Prediction | What I did | Numbers before → after | Explanation |
|---|---|---|---|---|
| C1 Same file twice | File should land but events shouldn't duplicate, records with the exact same credentials automatically overwrite the existing ones  | Sent a file with doors.py and copied its key, checked counts through API calls and lambda server. Re-sent file, re-checked counts. | Files: 6 -> 6. Records: 7 -> 7. | The file landing in the bucket automatically replaces its old copy since it has the same key and its contents automatically replace the old table values since they have the same keys. Handled automatically by put_item(Item=item) |
| C4 Broken config, DLQ, redrive | Files should try to go to the table 3 times (max attempts), but fail, since the table they're trying to go to doesn't exist. Files will land in the bucket but their records will go to the dead-letter queue instead. Redriving the files should put them through the pipeline normally and have the records land correctly. | Shut off lambda console. Set the table routing to "acess" instead of "access" in the Amazon Chalice config, then restarted Lambda. Added two new door files to the bucket, then ran redrive without go after retries exhausted. Changed the table back to the correct name and rebooted Lambda console. Ran redrive with go to send messages back to main queue. | Files: 7 -> 9. Records for those two buildings: 0 -> 3 and 0 -> 11 | Files tried to land in table 3 times but gave up after failing each time, as the batch writer was trying to write to a table that did not exist (dynamodb.Table(ACCESS_TABLE) was trying to get the table 'access' when the actual table name was 'acess' and raised an error). The 2 messages were sent to the DLQ. Redrive noted the files in the DLQ. After correcting the table name, redriving the records made their records landed correctly. |
| C2 Retry | File should land separately from the old one but its records should replace the old ones and not increase the count since they have the same keys | Retried with doors.py with the same key, then checked file and record counts for that day with API call | Files: 6 -> 7. Records: 7 -> 7 | See previous explanation: file lands with new key so it is kept, but records have the same values and partition/sort keys are based on the values of the file so they replace the old ones with the same values|

![Lambda terminal during card C4](docs/C4-lambda-console.png)

## API

Route 1: Building C03 (all valid)
```bash
curl -s "localhost:8000/buildings/C03/access?date=2026-11-23" | jq | head -n 15
```
```json
{
  "building_code": "C03",
  "date": "2026-11-23",
  "count": 74,
  "events": [
    {
      "event_id": "C03-19-20261123031436-1fcd",
      "building_code": "C03",
      "building_door_id": "19",
      "user_identity": "rz0p",
      "access_time": "2026-11-23T03:14:36Z",
      "result": "granted"
    },
    {
      "event_id": "C03-69-20261123051148-e35a",
      ...
```
Route 2: Building D04 (After-hours only)
```bash
curl -s "localhost:8000/buildings/D04/after-hours?date=2026-11-23" | jq | head -n 15
```
```json
{
  "building_code": "D04",
  "date": "2026-11-23",
  "count": 8,
  "events": [
    {
      "event_id": "D04-61-20261123000548-d52a",
      "building_code": "D04",
      "building_door_id": "61",
      "user_identity": "fof7qs",
      "access_time": "2026-11-23T00:05:48Z",
      "result": "granted"
    },
    {
      "event_id": "D04-44-20261123013619-d663",
      ...
```
Route 3: Latest swipes of user kul7d
```bash
curl -s "localhost:8000/users/kul7d/access?limit=5" | jq | head -n 15
```
```json
{
  "user_identity": "kul7d",
  "count": 5,
  "events": [
    {
      "event_id": "F06-23-20261123213828-44b3",
      "building_code": "F06",
      "building_door_id": "23",
      "user_identity": "kul7d",
      "access_time": "2026-11-23T21:38:28Z",
      "result": "granted"
    },
    {
      "event_id": "A01-39-20261123194527-b8ad",
      "building_code": "A01",
      ...
```
Route 4: Get one event specifically
```bash
curl -s "localhost:8000/events/A01-12-20261123082352-58b5" | jq
```
```json
{
  "event_id": "A01-12-20261123082352-58b5",
  "building_code": "A01",
  "building_door_id": "12",
  "user_identity": "utj5qz",
  "access_time": "2026-11-23T08:23:52Z",
  "result": "denied"
}
```
Route 5: File log
```bash
curl -s "localhost:8000/files" | jq | head -n 11
```
```json
[
   {
      "file_key": "uploads/A01-12/20261201T155753-35d3.json",
      "processed_at": "2026-12-01T15:57:54+00:00",
      "status": "ok",
      "valid": 13,
      "rejected": 0,
      "reasons": []
   },
   {
      "file_key": "uploads/A01-64/20261201T155753-e9a4.json",
      ...
```
## Tests

There are 14 tests. You run them by using this command from the access-events subfolder:
```bash
pytest -q
```
The test suite is written with pytest and lives in the tests subfolder of access-events (project4/access-events/tests). The test I failed on purpose was test_rules, where I commented out one of the data quality rules (Door ID is not a number or out of range):
```python
    if not door.isdigit() or not 10 <= int(door) <= 69:                     # R3
        return None, "R3 door not 10-69"
```

The test case with an out-of-range door condition failed. Uncommenting the rule and running `pytest` again made all of the tests pass. Here is the test failure output followed by re-adding the rule and passing the tests:
![pytest output](docs/pytest.png)


| Test | Function |
|---|---|
| `test_good_file_then_building_route` | Tests a properly formatted file lands, is processed, and that the route can reach its contents |
| `test_same_file_twice_and_duplicate_inside_file` | Tests idempotency at both the bucket level (duplicate file replaces old + retried file lands alongside) and the table level (no duplicates in table from duplicate file or retried file) |
| `test_user_route_newest_first` | Tests that the user route properly fetches the contents of a properly formatted file |
| `test_event_route_and_404` | Tests that the event route properly fetches the contents of a specific event key from the tables, and that a non-existent route returns a 404 error |
| `test_after_hours` | Tests that the after-hours route properly fetches the contents of a building after hours on a specific day from the tables |
| `test_broken_json_is_rejected_not_raised` | Tests that poisoned files pass through into the file log as rejected instead of stopping the pipeline |
| `test_missing_date_is_400` | Tests that the building route with a missing query string returns status 400 |
| `test_rules` | 7 tests combined into one function. These tests are to assert that the data quality rules for incoming records work. For example, a building code that's not part of the complex, a door code that's out of range, an unauthorized user, etc. The tests are a missing and a malformed user ID, building code, door ID, an access time that is in the future or a malformed time string, and a result that is not granted or denied. |

Check project pre-tagging:
![](docs/check_submission.png)

## Reflection

Though we were on a local emulator, I learned a lot about cloud infrastructure through this project. It made me realize that in pipeline projects, the setup is almost as important as the function. AWS CloudFormation's template file (`template.yaml`) is similar to Docker Compose in how it creates the infrastructure for the services to function together. There are several terminals open, all running servers at once, and they need to be started in a specific order. Overall, you need a strong handle on the infrastructure of the project to make them work right.

Comparing to the stream vs. batch ingestion pipelines, they serve different use cases. Batch is best when you have known schedules for your result or your inputs, such as a monthly report that is updated on the 1st or analyzing a quarterly-released dataset. Stream is best if you have a consistent bombardment of records that would overload a scheduler for event-driven pipelines, such as collecting thousands of Bluesky posts that pass through the firehose every minute. Event-driven pipelines are helpful if you have sporadic, infrequent events, like this project does. The card readers send their information at random, so you have to be ready, but the number of requests is low enough to where having an always-on server would be wasteful.

## Acknowledgements

Instructor: Alfonso Pons. In-class questions. Provided the given code for the project through slides, course platform, and GitHub repo.

Peers: Rachel Earl. Ran my README how-to-run section and helped me find potential issues with the order of how servers are hosted.

**AI assistance: Claude Code (Anthropic, model Claude Opus 5.5).** Used in one working session (30 Nov – 1 Dec) for the following:

*Changes it made to the repository*
- **Merging the code pack:** My original strategy before the code pack was different than the pack's implementations and I was unsure what to keep from the pack. As such, I asked it to reconcile the code pack with my Session 1 edits. It used the initial commit as the common ancestor and took the pack's versions of `app.py`, `model.py`, `validate.py`, `template.yaml`, the tests, `policy-dev.json`, `check_project.py`, `BRIEF.md` and `RUBRIC.md`. It kept my `README.md` and `.gitignore`, and carried my progress into the new `CHECKPOINTS.md`. I verified the results by running pytest (`pytest -q`) and having it pass all 14 tests after the merge, and making sure every file from both folders was still present so nothing was lost in the merge.
- **Data model:** My original design pre-merge used 3 tables instead of 1, which is the one that was saved into README.md pre-merge. Post-merge, I rewrote the key-design docstring myself to implement the single-table design inside of README.md. Claude moved my edited key-design docstring into `model.py`, rewrote the README "Data model" section (tables and example items) for the single-table design using the docstring as the guide, and removed the old 3-table code block from the README. I also used it to look through the codebase and find sentences that still described the 3-table design; I rewrote those myself to accommodate the new design.
- **Tests table:** I hate formatting tables in Markdown. I asked it to add the table in "Tests" with the 8 test function names from test_app.py without their description. I wrote the descriptions myself so I would have to read the code and understand them.

*Explanations and debugging (no code written)*
- **Concepts:** single-table design with overloaded `PK`/`SK` keys; what Chalice is and how `chalice local` and `kit/local_lambda.py` split the work; why re-uploading a file overwrites rather than duplicates (S3 key, `file_log` key, `PK`/`SK`); what redrive does (moves the event message from `access-file-dlq` back to `access-file-events`, not the file).
- **Stack restart file history:** I didn't realize that the `out` folder wasn't the same thing as the S3 bucket and that files in it were ignored after recreating the stack with `kit/stack.py recreate`, which emptied the bucket and tables. Claude explained how that system works and how to recover an old file from the out bin using `doors.py again`.
- **Incorrect Method of Running Tests:** I incorrectly tried to run the test suite manually with `test_app.py` instead of running `pytest -q`, it explained the difference to me. 
- **Chaos-round Clarification:** It explained how to use the Chalice endpoint to get counts of files and events with the `jq` module. It did not run the chaos cards or supply any of my numbers, I ran each card manually in my own workstation and collected the results myself.
- **Architecture diagram:** It helped me better understand the full structure of this app so I could have an accurate architecture diagram. It helped me understand where the event queue and dead-letter queue are created (`kit/local_lambda.py`, `wire()`) and the path for each file on its path between landing in the bucket and reaching the table, for both error and normal path. It reviewed my hand-drawn diagram and suggested corrections for accuracy. I drew and edited the diagram by hand.
- **Design decisions 2, 5 and 6:**
  - **2 (hot partitions):** it explained how to reason about partitions from the key design and ran a simulated day (`doors.py day`) with a table scan. I chose not to use those results directly and used a logic-based approach instead.
  - **5 (time):** I asked it to find where UTC is handled in the code, without answering the question.
  - **6 (cost):** it checked my arithmetic and pointed out what I had left out (Lambda duration charges, the free tier, `file_log` writes).
- **Reproducing How to run:** I wrote the initial how to run instructions. In lieu of another student, I asked it to act as my tester, where it followed my README in a sandboxed clone of the project (with different ports so the process didn't conflict with my own) and listed the flaws it hit, such as a typo in the folder name `access_events`, a duplicate `cd project4`, and the missing venv activation in new terminals, which I didn't realize was an issue that I wasn't encountering because of working in VSCode. I fixed the errors manually.

*How I checked:* I re-ran `pytest -q` and `python kit/check_project.py` myself, compared every explanation against the code it pointed to, and wrote the design decisions, chaos round, reflection and diagram in my own words with my own numbers.