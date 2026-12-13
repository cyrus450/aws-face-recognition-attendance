# Local setup and configuration

[README](README.md) · [AWS deployment](AWS_DEPLOYMENT.md) · [Architecture](ARCHITECTURE.md) · [Troubleshooting](TROUBLESHOOTING.md)

## Prerequisites

- Start with Python **3.12**, Git, a current Chrome, Edge or Firefox browser, and a webcam for enrollment and live video.
- Use macOS 14 or later on Apple Silicon, or Ubuntu 24.04 LTS on x86-64. The documented EC2 path uses Ubuntu 24.04 LTS. Windows 11 can follow the Ubuntu steps in WSL2 and open the page in a browser on Windows. Native Windows and other OS or CPU combinations depend on available Python wheels.
- Allow 2 CPU cores, 4 GiB RAM and at least 5 GiB free disk for a local demo. These are sizing starting points. The local inference path runs on CPU.
- Package and model downloads require internet access. Local inference can run offline once dependencies and model files are available. Cloud mode needs AWS API and private RDS connectivity.

**macOS — workstation**

```bash
xcode-select -p >/dev/null 2>&1 || xcode-select --install
brew install git python@3.12
git --version
python3.12 --version
```

If required, complete the macOS Command Line Tools prompt and follow the [Homebrew installation instructions](https://brew.sh/) before running `brew`.

**Ubuntu 24.04 — workstation, WSL2, or EC2**

```bash
sudo apt-get update
sudo apt-get install -y git curl unzip ca-certificates python3.12 python3.12-venv \
  python3.12-dev build-essential pkg-config libgl1 libglib2.0-0t64
git --version
python3.12 --version
```

## Clone and install

**Workstation or EC2.** Enter the HTTPS clone URL for the repository once it has been published. For the local working copy, start in the existing project directory and run the second block.

```bash
printf 'Repository HTTPS clone URL: '
read -r REPO_URL
git clone "$REPO_URL" faceapp
cd faceapp
```

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip check
python -c "import av, boto3, cv2, insightface, numpy, onnxruntime, pandas, pymysql, redis, sklearn, streamlit, streamlit_webrtc; print('Runtime imports OK')"
```

[`requirements.txt`](requirements.txt) lists the direct dependencies without version pins. [`current_packages.txt`](current_packages.txt) records a previous environment, including Streamlit 1.59.1, streamlit-webrtc 0.75.0, InsightFace 1.0.1, ONNX Runtime 1.27.0, PyAV 16.1.0, Boto3 1.43.46, PyMySQL 1.2.0 and Redis client 8.0.1. It includes indirect packages and `opencv-python`, while the direct manifest requests `opencv-python-headless`. Use the direct manifest for a fresh install and record the resolved versions for your platform.

```bash
python -m pip freeze > faceapp-install.log
```

## Run locally with InsightFace

Use a clean checkout. Local mode starts when `aws_config.json` is absent. In an existing configured checkout, preserve the file by moving it to a private directory before starting local mode. Use a new pickle file or an isolated Redis database with demo-only data. The pickle path is relative to the working directory and loads persisted Python objects, so only run with a file you created and trust.

Check the `buffalo_sc` model's license and download it from the official model zoo. The public weights are for non-commercial research. Keep any license metadata from the downloaded package. The application resolves the files relative to the repository root and needs `det_500m.onnx` and `w600k_mbf.onnx` in the model directory. [InsightFace model zoo and terms](https://github.com/deepinsight/insightface/blob/master/python-package/docs/model_zoo.md)

```bash
(
  set -eu
  mkdir -p insightface_model/models/buffalo_sc
  model_download="$(mktemp -d)"
  curl -fLsS https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_sc.zip \
    -o "$model_download/buffalo_sc.zip"
  unzip -nq "$model_download/buffalo_sc.zip" -d insightface_model/models/buffalo_sc
)
test -s insightface_model/models/buffalo_sc/det_500m.onnx &&
  test -s insightface_model/models/buffalo_sc/w600k_mbf.onnx
```

For a first run, leave `FACEAPP_REDIS_URL` unset. The app tries address `localhost:6379` before it considers a configured Redis URL and then falls back to `local_redis_db.pkl`. For optional remote Redis, set `FACEAPP_REDIS_URL` in the private `.env` using a `rediss://` URL and source it as shown below. A local Redis server will take precedence. Keep both Redis records and local embedding files private.

```bash
python -m streamlit run Home.py --server.address 127.0.0.1 \
  --server.enableCORS=true --server.enableXsrfProtection=true \
  --browser.gatherUsageStats=false
```

Open [http://localhost:8501](http://localhost:8501). Allow the browser to use the webcam. On Registration Form, use a consenting demo participant, select a role, take one still and submit. On Real Time Prediction, select **START** and let the camera stream for at least one complete flush interval of about ten seconds. Open Report to check the enrolled name and resulting events. One observation has a duration of zero and may be displayed as **Absent (Less than 1 hr)**.

**Second terminal**

```bash
curl -fsS http://127.0.0.1:8501/_stcore/health
source .venv/bin/activate
python -m pip check
python -m compileall -q Home.py aws_helper.py face_rec.py pages aws_test.py check_rds.py auth.py upload_logs.py
```

## Configure AWS mode

Provision the resources in [AWS deployment](AWS_DEPLOYMENT.md) first. On EC2, the instance profile supplies temporary credentials. For a workstation already connected to the application VPC, use an AWS CLI v2 IAM Identity Center profile and set `AWS_PROFILE` to its name in `.env`. The same AWS Region should be used for the bucket, face collection, topic and deployment in this guide. The app reads JSON at startup and does not load dotenv automatically.

**Workstation with private connectivity, or EC2.** On a new checkout, create the environment file once. If the deployment steps already generated your `.env`, use the existing file.

```bash
umask 077
test -f .env || cp .env.example .env
chmod 600 .env
${EDITOR:-vi} .env
```

Enter the Region, bucket name, Rekognition collection, confirmed SNS topic ARN, RDS hostname, application SQL user, database name and absolute path to the AWS RDS CA bundle. Leave `AWS_PROFILE` blank on EC2. The snippet below loads the trusted file, validates the configuration and prompts for the application SQL password without echoing it. It stops if a configuration file already exists.

```bash
(
  set -eu
  umask 077
  set -a
  . ./.env
  set +a
  python - <<'PY'
import getpass
import json
import os
import re
from pathlib import Path

fields = {
    "aws_region": "AWS_REGION",
    "s3_region": "AWS_REGION",
    "rekognition_region": "AWS_REGION",
    "sns_region": "AWS_REGION",
    "s3_bucket_name": "FACEAPP_S3_BUCKET",
    "rekognition_collection_id": "FACEAPP_REKOGNITION_COLLECTION",
    "sns_topic_arn": "FACEAPP_SNS_TOPIC_ARN",
    "rds_host": "FACEAPP_RDS_HOST",
    "rds_user": "FACEAPP_RDS_USER",
    "rds_db_name": "FACEAPP_RDS_DB",
    "rds_ca_file": "FACEAPP_RDS_CA_FILE",
}
cfg = {key: os.environ.get(name, "") for key, name in fields.items()}
missing = sorted({fields[key] for key, value in cfg.items() if not value})
if missing:
    raise SystemExit("Fill in " + ", ".join(missing) + " in .env")
if not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", cfg["rds_db_name"]):
    raise SystemExit("Use a lowercase SQL identifier for FACEAPP_RDS_DB")
ca = Path(cfg["rds_ca_file"]).expanduser().resolve(strict=True)
cfg["rds_ca_file"] = str(ca)

path = Path("aws_config.json")
if path.exists():
    raise SystemExit("aws_config.json exists. Back it up privately before replacing it.")
cfg["rds_password"] = getpass.getpass("Application MySQL password: ")
if not cfg["rds_password"]:
    raise SystemExit("A database password is required.")
with path.open("x", encoding="utf-8") as target:
    json.dump(cfg, target, indent=2)
    target.write("\n")
PY
)
```

**Each shell where you start the app**, load the environment before invoking Streamlit. This exports the optional SSO profile or Redis URL for the process. The runtime can also read older JSON files with explicit AWS keys. For the documented setup, leave those fields absent and use a role or federated profile.

```bash
set -a
. ./.env
set +a
[ -n "${AWS_PROFILE:-}" ] || unset AWS_PROFILE
python -m streamlit run Home.py --server.address 127.0.0.1 \
  --server.enableCORS=true --server.enableXsrfProtection=true \
  --browser.gatherUsageStats=false
```

[Next → Provision or verify the AWS deployment](AWS_DEPLOYMENT.md)
