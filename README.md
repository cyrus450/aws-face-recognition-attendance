# AWS Face Recognition Attendance

![AWS portfolio banner for Face Recognition Attendance](docs/images/hero.svg)

[![AWS deployment](docs/images/badges/aws.svg)](AWS_DEPLOYMENT.md)
[![Python 3.12](docs/images/badges/python.svg)](SETUP.md)
[![Streamlit](docs/images/badges/streamlit.svg)](ARCHITECTURE.md#technology-decisions)
[![WebRTC](docs/images/badges/webrtc.svg)](ARCHITECTURE.md#recognition)
[![OpenCV](docs/images/badges/opencv.svg)](ARCHITECTURE.md#technology-decisions)
[![MySQL](docs/images/badges/mysql.svg)](ARCHITECTURE.md#storage-model)

Register a profile with a webcam, match live frames against enrolled faces, and review timestamped attendance events in Streamlit. Run a local CPU demo with InsightFace or connect the app to AWS for managed face matching, profile storage and email notifications.

[Local setup](SETUP.md) · [AWS deployment](AWS_DEPLOYMENT.md) · [Architecture](ARCHITECTURE.md) · [Troubleshooting](TROUBLESHOOTING.md)

## Contents

- [Overview](#overview)
- [Application screenshots](#application-screenshots)
- [AWS architecture](#aws-architecture)
- [Application workflows](#application-workflows)
- [Technology stack](#technology-stack)
- [Repository structure](#repository-structure)
- [Run and deploy](#run-and-deploy)
- [Known limitations](#known-limitations)
- [GitHub preparation](#github-preparation)

## Overview

Manual attendance requires repeated roster checks and often leaves event timestamps in a separate record. This project explores a webcam workflow that combines enrollment, recognition and review in one browser application.

| Objective | Current implementation |
| --- | --- |
| Enroll a participant | Capture a webcam still and validate the name and role. AWS saves profile metadata, the JPEG and an indexed face. Local mode stores an embedding. |
| Observe attendance | Annotate live video with the current match and save recognized names in timed batches. |
| Review events | Inspect enrolled names and raw logs, then filter first seen, last seen, duration and absence signals. |
| Notify an operator | In AWS mode, publish a message to the configured SNS topic after writing each accepted event. |

## Application screenshots

Captured from the running app in an isolated local demo. The webcam is off in these images, and the store contains no facial images or embeddings.

**Home**

![Streamlit Home showing mode indicators and navigation](docs/images/app-home.png)

<details>
<summary>Registration Form</summary>

![Registration Form and inactive camera input](docs/images/app-registration.png)

</details>

<details>
<summary>Real Time Prediction</summary>

![Live prediction page in local mode before starting the webcam](docs/images/app-prediction.png)

</details>

<details>
<summary>Attendance Report</summary>

![Attendance report populated with synthetic check-in timestamps](docs/images/app-report.png)

This report uses fictional participant names and timestamps.

</details>

## AWS architecture

![AWS deployment diagram showing the browser, EC2, IAM role, private RDS, S3, Rekognition and SNS](docs/images/aws-architecture.svg)

Streamlit runs on EC2 in the documented deployment. Boto3 calls S3, Rekognition and SNS with the EC2 role. PyMySQL connects to private RDS over verified TLS when the AWS CA path is configured. The AWS resources are provisioned separately. [Deployment guide](AWS_DEPLOYMENT.md) · [AWS Architecture Icons](https://aws.amazon.com/architecture/icons/)

## Application workflows

### Registration and recognition

```mermaid
flowchart TD
    A["Registration Form captures a still"] --> B{"Runtime mode"}
    B -- AWS --> C["Insert profile in MySQL"]
    C --> D["Write JPEG to S3 and index face in Rekognition"]
    B -- Local --> E["Store InsightFace embedding locally"]
    F["Prediction streams frames via WebRTC"] --> G{"Runtime mode"}
    G -- AWS --> H["Search Rekognition every tenth frame"]
    H --> I["Resolve user ID from cache or MySQL"]
    G -- Local --> J["Compare local embeddings"]
    I --> K["Label the frame and buffer the match"]
    J --> K
```

Cloud enrollment derives both the S3 key and Rekognition external image ID from the MySQL profile ID. The live prediction callback can also run on local enrollment data using cosine similarity. [Registration and recognition details](ARCHITECTURE.md#registration)

### Attendance recording and reports

```mermaid
flowchart TD
    A["Buffer live observations"] --> B["Flush about every 10 seconds of incoming video"]
    B --> C["Keep one match per name and skip Unknown"]
    C --> D{"Runtime mode"}
    D -- AWS --> E["Insert RDS attendance event"]
    E --> F["Publish to SNS topic"]
    D -- Local --> G["Append event to Redis or local pickle"]
    E --> H["Build first-seen and last-seen report"]
    G --> H
```

The report uses the earliest and latest observed event for each person, role and date. It derives an observed span and status from those events. [Attendance processing and report rules](ARCHITECTURE.md#attendance-and-reporting)

### Database architecture

MySQL keeps profiles in `users` and observations in `attendance_logs`. Both tables have their own integer primary key. An attendance record stores a name, role and timestamp. The tables have no foreign key, so deleting enrollment does not erase prior events. The local alternative stores embeddings in a key-value hash and timestamps in a list. [Schema diagram and storage details](ARCHITECTURE.md#storage-model)

## Technology stack

| Layer | Components |
| --- | --- |
| UI and streaming | Streamlit, WebRTC, streamlit-webrtc, PyAV |
| Image and face processing | OpenCV, NumPy, Amazon Rekognition or InsightFace with ONNX Runtime and scikit-learn |
| Storage and reports | Amazon S3, Amazon RDS for MySQL, PyMySQL, pandas, Redis or a local pickle |
| Hosting, access and alerts | Amazon EC2, AWS IAM, Boto3, Amazon SNS |

[Technology decisions and trade-offs](ARCHITECTURE.md#technology-decisions)

## Repository structure

```text
.
├── Home.py                  # Streamlit entry point
├── pages/                   # Prediction, registration and reporting
├── face_rec.py               # Recognition, local storage and styling
├── aws_helper.py             # AWS clients, SQL and face operations
├── aws_test.py               # Cloud diagnostic
├── check_rds.py              # Direct database diagnostic
├── auth.py / upload_logs.py   # Standalone legacy utilities
├── assets/                   # Streamlit CSS and background
├── .streamlit/config.toml     # Streamlit settings
├── .env.example              # Safe deployment input template
├── requirements.txt          # Direct dependencies
├── current_packages.txt      # Historical package snapshot
├── SETUP.md                  # Local installation and config
├── AWS_DEPLOYMENT.md          # Provisioning through cleanup
├── ARCHITECTURE.md            # Workflows, schema and technology detail
├── TROUBLESHOOTING.md         # Common startup, camera and cloud issues
└── docs/
    ├── images/               # Banner, badges, screenshots and AWS diagram
    ├── diagrams/             # Editable Mermaid diagram sources
    └── PUBLISHING.md          # Audit and GitHub handoff
```

## Run and deploy

1. Follow [SETUP.md](SETUP.md) to install Python 3.12 dependencies and obtain the local model if you want the CPU demo.
2. For cloud mode, follow [AWS_DEPLOYMENT.md](AWS_DEPLOYMENT.md) to provision EC2, private MySQL, the S3 bucket, face collection, topic and runtime role. Use [.env.example](.env.example) to build the private JSON config.
3. From the repository root, activate the virtual environment and run the app on loopback.

```bash
source .venv/bin/activate
python -m streamlit run Home.py --server.address 127.0.0.1 \
  --server.enableCORS=true --server.enableXsrfProtection=true
```

Open [http://localhost:8501](http://localhost:8501). On EC2, use the documented SSH tunnel and verify the separate WebRTC media path.

## Known limitations

- The app pages have no active authentication or role-based access, and the local Prediction page displays the enrollment embedding column. Use a restricted demo environment with consenting participants.
- There is no liveness detection. The match thresholds are code settings. Accuracy, throughput and operating costs have not been benchmarked.
- Attendance is based on recognition events. Continuous presence can produce recurring events and SNS messages. Stopping the stream can leave a pending batch unsaved.
- A present/absent roster, durable idempotency, timezone normalization and automated retention are future work.
- AWS enrollment and deletion span independent services and can leave partial records. The local pickle fallback cannot delete registered profiles through the Report page.
- Remote WebRTC can need TURN. The supplied page only configures STUN.

## GitHub preparation

[Publishing and audit](docs/PUBLISHING.md) includes the clean-history export, excluded files, verified behavior and exact commands for publishing. The historical checkout contains private artifacts and credential material. Publish from a reviewed clean snapshot.
