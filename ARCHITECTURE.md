# Architecture

[README](README.md) · [Local setup](SETUP.md) · [AWS deployment](AWS_DEPLOYMENT.md) · [Troubleshooting](TROUBLESHOOTING.md)

## Runtime and trust boundaries

![AWS deployment topology showing the browser, Streamlit on EC2, IAM, private RDS MySQL, S3, Rekognition and SNS](docs/images/aws-architecture.svg)

The Python process runs Streamlit and owns storage calls, model inference and video callbacks. The browser uses Streamlit HTTP and WebSocket signaling, sends a single registration photo with the Streamlit form, and uses WebRTC for live video. PyAV converts decoded frames to NumPy arrays for processing. In AWS mode, OpenCV encodes sampled frames to JPEG and the server sends the bytes to Rekognition. In local mode, the server runs InsightFace on CPU. The server sends annotated WebRTC frames back to the browser.

The topology shows the documented EC2 deployment. The code also runs on a workstation. EC2 is a host, and IAM credentials come from the Boto3 provider chain when JSON credential keys are omitted. The enrollment bucket and collection must share a Region. RDS lives on private subnets in the app VPC. The browser never needs IAM credentials or direct database access. Service icons come from the [AWS Architecture Icons package](https://aws.amazon.com/architecture/icons/).

Startup reads `aws_config.json` adjacent to `aws_helper.py`. An absent file or the legacy placeholders select local mode. AWS setup is lazy and describes the collection before running SQL schema DDL. Home status cards indicate configuration, and a service failure can still occur later. A configured AWS failure does not switch recognition to InsightFace. The registered-user lookup alone may fall back to local storage on an AWS read error. Redis initialization currently runs in both modes.

## Registration

```mermaid
flowchart TD
    A["Enter name and role, capture one webcam still"] --> B{"AWS config enabled?"}
    B -- Yes --> C["Insert profile into RDS users"]
    C --> D["Upload user_ID.jpg to private S3"]
    D --> E["Index one face with Rekognition"]
    E --> F{"Face indexed?"}
    F -- Yes --> G["Show registration success"]
    F -- "Empty face records" --> H["Delete inserted row and S3 object"]
    B -- No --> I["Decode image and extract one InsightFace embedding"]
    I --> J{"Embedding available?"}
    J -- Yes --> K["Store float32 bytes under name@role"]
    K --> G
    J -- No --> L["Show no-face or model error"]
```

The camera form validates a nonblank name, selected role and captured photo. AWS mode keeps the profile fields and original JPEG. The S3 key `user_<id>.jpg` and Rekognition external image ID `user_<id>` are derived from the new MySQL ID. `IndexFaces` requests one face. An empty response triggers compensating deletion. An exception after writing to MySQL can leave partial state in MySQL or S3. The local path saves one 512-element embedding under `name@role`, and discards the additional profile fields. The older multi-sample `RegistrationForm` class remains in [face_rec.py](face_rec.py).

## Recognition

```mermaid
flowchart TD
    A["Browser webcam streams video via WebRTC"] --> B["PyAV converts each frame to BGR"]
    B --> C{"AWS config enabled?"}
    C -- Yes --> D["JPEG-encode and search every 10th frame"]
    D --> E["Rekognition returns at most one match using threshold 80"]
    E --> F["Resolve user_ID from the cache or RDS"]
    C -- No --> G["InsightFace extracts local face embeddings on CPU"]
    G --> H["Compare against enrolled embeddings using cosine similarity"]
    F --> I["Draw box and label and buffer observations"]
    H --> I
    I --> J["Return annotated frames to the browser"]
```

AWS recognition uses `SearchFacesByImage` for the largest face in the input frame, with one returned match and a threshold of `80.0`. The callback queries every tenth frame and retains the last box and label between samples. Each prediction session builds an ID-to-profile cache and queries RDS on a cache miss. The independent `AWSHelper.search_face()` method uses the same API and the live callback calls it directly via the Rekognition client. Local matching selects the highest cosine similarity at or above `0.5`. The local Prediction page renders the enrollment table, including the embedding column. These thresholds are application settings. [AWS SearchFacesByImage API](https://docs.aws.amazon.com/rekognition/latest/APIReference/API_SearchFacesByImage.html)

## Attendance and reporting

```mermaid
flowchart TD
    A["Recognition callback buffers observations"] --> B["Flush after approximately 10 seconds of active frames"]
    B --> C["Deduplicate by name within the batch and skip Unknown"]
    C --> D{"AWS config enabled?"}
    D -- Yes --> E["Insert name, role and server timestamp into RDS"]
    E --> F["Attempt SNS publish to the configured topic"]
    D -- No --> G["Push name, role and frame timestamp to Redis or pickle"]
    E --> H["Read attendance events in Report"]
    G --> H
    H --> I["Group by date, name and role"]
    I --> J["Calculate first seen, last seen, duration and status"]
```

A continuous session can write one event per person per batch, and the final batch can remain buffered when the stream stops. AWS records the server's current time at insertion. Local mode writes frame time. SNS publishes after a successful insert and includes name, role and time. It sends to subscribers of the configured topic, regardless of the enrolled profile email. A failed publish does not remove the SQL row. The report groups by calendar date, name and role and displays earliest and latest observations and their difference. Dates and people are derived from observed logs, so the report can omit entirely unobserved people and dates. The page includes a browser print control labeled **Print Report / Save PDF**.

| Observed span | Report status |
| --- | --- |
| Missing on an observed date | Absent |
| Under 1 hour | Absent (Less than 1 hr) |
| 1 to under 4 hours | Half Day (less than 4 hours) |
| 4 to under 6 hours | Half Day |
| At least 6 hours | Present |

## Storage model

```mermaid
erDiagram
    USERS {
        INT id PK
        VARCHAR name
        VARCHAR role
        VARCHAR course
        VARCHAR year_level
        TEXT address
        VARCHAR contact
        VARCHAR email
        TIMESTAMP registered_at
    }
    ATTENDANCE_LOGS {
        INT id PK
        VARCHAR name
        VARCHAR role
        DATETIME timestamp
    }
```

| Store | Contents and keys |
| --- | --- |
| RDS MySQL `users` | Profile identified by autoincrementing `id`. Name and role are required. Names may repeat. |
| RDS MySQL `attendance_logs` | Independent event rows with an autoincrementing ID, name, role and timestamp. The schema has no user foreign key. Deletion of a profile leaves prior events. |
| Amazon S3 | Enrollment JPEG stored as `user_<id>.jpg`. |
| Amazon Rekognition | Indexed face records associated with `user_<id>`. |
| Redis or local pickle | `academy:register` hash maps `name@role` to embedding bytes. `attendance:logs` list stores `name@role@timestamp` values. |

Deletion looks up an AWS user by name, tries the first page of Rekognition faces and deletes the S3 object before deleting the SQL row. Failures in the two remote cleanup steps are logged and SQL deletion still continues. Local deletion uses Redis hash methods that the pickle adapter does not implement. Diagram sources are in [docs/diagrams](docs/diagrams).

## Technology decisions

These trade-offs follow from how the current code uses each component.

| Technology | Where it fits and why | Advantages and limitations |
| --- | --- | --- |
| Amazon EC2 | Runs the Streamlit process close to private RDS inside the VPC. | Controls network and OS configuration. The operator manages instances, patching and process availability. |
| Amazon S3 | Boto3 writes enrollment JPEGs. Rekognition reads the object when indexing. | Managed object storage with access and encryption controls. Each image needs an explicit retention and cleanup policy. |
| Amazon Rekognition | Boto3 indexes enrollment images by S3 key and searches the collection with JPEG bytes. | Managed face matching avoids hosting a cloud model runtime. Searches use a regional collection and add latency and request cost. |
| Amazon RDS for MySQL | PyMySQL writes profiles and attendance, and queries them for reports. | Relational queries and managed backups. The current schema and autocommit workflow provide limited cross-operation consistency. |
| Amazon SNS | Boto3 sends an attendance message after SQL insertion. | A topic decouples publishing and email subscription. Delivery requires confirmation, carries personal fields and has no app-level retry. |
| AWS IAM and Boto3 | SDK clients use role or SSO credentials for S3, Rekognition and SNS. | Temporary credentials and resource policies narrow access. MySQL still uses its own account and TLS. |
| Python and Streamlit | `Home.py` and `pages/` provide the UI, form, controls and reports in Python. | Fast UI development and built-in session state. The current app lacks shared auth and durable session state. |
| WebRTC, streamlit-webrtc, aiortc, aioice and PyAV | Stream browser media into Python, negotiate ICE and convert frames between video and BGR arrays. | Interactive bidirectional media. Connection depends on a secure browser context and workable media routes across NAT. |
| OpenCV and NumPy | Decode registration stills, encode AWS search JPEGs, paint overlays and handle float32 embedding buffers. | Efficient CPU array and image operations. Native wheels and system libraries affect portability. |
| InsightFace and ONNX Runtime | Load the `buffalo_sc` detector and embedding model for CPU inference in local mode. | Offline inference once installed. Model terms, native wheels and CPU latency constrain use. |
| scikit-learn | Computes cosine similarity between local face embeddings. | Straightforward vector comparison. The search scans enrollment embeddings and has no calibrated error rates. |
| pandas | Normalizes profiles and logs, deduplicates each flush and calculates report aggregates. | Concise data transformations. Reports load full logs to memory and parse delimited strings. |
| Redis client and Python pickle | Prefer local Redis, then opt-in Redis URL, then a local file. | Redis shares a data store across sessions. Pickle is process-local persistence without access controls and must only load trusted data. |
| streamlit-authenticator and PyYAML | Referenced only in the standalone `auth.py` experiment. | Shows a login prototype. The app pages bypass it, dependencies are absent from the direct requirements and its API compatibility is unverified. |
| Apache | Legacy shell template and the optional [deployment proxy](AWS_DEPLOYMENT.md#optional-trusted-https). | Centralizes TLS and proxying. Requires certificate, WebSocket and access-control management. |

The dependency snapshot includes indirect packages. The implementation uses standard-library modules for time, local config, paths and serialization, and CSS plus the local background image for presentation. There is no checked-in infrastructure automation for Route 53, Cloudflare or a live deployment.

## Source map

| Path | Responsibility |
| --- | --- |
| [Home.py](Home.py) | Streamlit landing page, mode indicators and initialization. |
| [pages/1_Real_Time_Prediction.py](pages/1_Real_Time_Prediction.py) | WebRTC callback, model invocation and timed flush. |
| [pages/2_Registration_form.py](pages/2_Registration_form.py) | Streamlit camera input and local or cloud enrollment. |
| [pages/3_Report.py](pages/3_Report.py) | Registered profiles, deletion, raw logs and aggregated reports. |
| [face_rec.py](face_rec.py) | Local storage adapter, model initialization, matching, buffering, older enrollment helper and UI styling. |
| [aws_helper.py](aws_helper.py) | AWS clients, schema initialization, enrollment, lookup, logging, notification and deletion. |
| [aws_test.py](aws_test.py) and [check_rds.py](check_rds.py) | Cloud diagnostics and direct inspection of database contents. |
| [auth.py](auth.py) and [upload_logs.py](upload_logs.py) | Standalone login experiment and legacy Redis fixture uploader. |
