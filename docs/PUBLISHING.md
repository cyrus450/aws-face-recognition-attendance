# GitHub preparation and implementation audit

[README](../README.md) · [Setup](../SETUP.md) · [AWS deployment](../AWS_DEPLOYMENT.md) · [Architecture](../ARCHITECTURE.md)

## Repository profile

- **Name** `aws-face-recognition-attendance`
- **Description** Browser-based face enrollment, live recognition and attendance reporting with Python, Streamlit, Amazon Rekognition, S3, RDS MySQL and SNS.
- **Topics** `aws`, `face-recognition`, `attendance-system`, `streamlit`, `python`, `amazon-rekognition`, `amazon-s3`, `mysql`, `webrtc`, `computer-vision`

The project has no application license file in the inspected checkout. Choose license terms that you are authorized to grant before inviting reuse. The official AWS architecture icons are attributed in the README. The public InsightFace model is obtained separately under its upstream model terms. [InsightFace model zoo](https://github.com/deepinsight/insightface/blob/master/python-package/docs/model_zoo.md)

## Status audit

| Area | Status and evidence |
| --- | --- |
| Home, registration, prediction and reports | Four Streamlit pages in the current working tree. Includes form validation, local inference and AWS branches, raw logs and a day-by-day rollup. |
| AWS integration | S3 upload, collection indexing and searches, RDS schema and records, and SNS publish implemented in source. The review did not connect to the existing AWS account or provision a new one. |
| Local recognition and persistence | InsightFace CPU path and Redis/pickle storage implemented. The pickle adapter lacks the hash operations used for profile deletion. |
| Authorization and operational readiness | The only authentication file is an unused experiment. The checked-in Streamlit config disables CORS and XSRF, while documented launch commands enable them. Authentication, retention, durable scheduling and production operations remain open. |
| User deletion and attendance consistency | Deletion by name is ambiguous for duplicates, scans one page of face records and proceeds with SQL deletion after some cloud cleanup errors. No user foreign key, uniqueness constraint or cross-service transaction protects the flow. |
| Performance and accuracy | No validated metrics or load tests are available. Thresholds and frame intervals are code settings. |
| History and infrastructure | Old notes refer to a domain, IP, DNS and HTTPS setup. Current service ownership and uptime are unverified. The deployment guide provisions a new sandbox. |

## Sensitive-data review

The original working copy contains populated AWS and MySQL credentials and resource identifiers in `aws_config.json`. Reachable Git history contains embedded Redis connection credentials and a sample authentication configuration with password-hash and cookie-signing material. The history also contains an enrollment pickle with a face-embedding-sized buffer, legacy screenshots, attendance fixtures with participant identifiers, and model weights. Treat these assets as private until their ownership and release terms are established. The pickle was inspected without deserializing it. A local scan of the six legacy screenshots found no face candidates. They are excluded because they may show historical accounts, endpoints or logs.

The public snapshot omits local config, historical screenshots, log fixtures, pickle, model files, legacy machine-specific launch notes and Python cache files. The source now reads the optional remote Redis URL from a private environment variable. The AWS helper can use role or profile credentials and can verify the RDS TLS hostname with an AWS CA bundle. The original checkout's Git history still contains the historical files. `.gitignore` only applies to files Git is not already tracking.

Rotate or revoke affected credentials if they remain valid or were shared. If past history was published, coordinate remediation for that repository and its copies. Keep DB and Redis credentials, photos, embeddings, attendance records and captured logs out of public issues and commits. AWS SNS messages include attendance fields, so restrict the subscription to authorized recipients. [GitHub sensitive-data removal](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository)

## Verification record

- A fresh Python 3.12 environment on Apple Silicon macOS installed the unchanged direct manifest and passed `pip check` and runtime imports. The resolver selected Streamlit 1.68.0, streamlit-webrtc 0.79.1, InsightFace 2.1 and ONNX Runtime 1.32.0. The existing package snapshot remains unchanged.
- The isolated browser run opened all four pages in local mode, checked Streamlit health, exercised missing-photo validation, and displayed and filtered a report from synthetic attendance events. The loopback WebRTC test decoded video from Chromium's synthetic camera with mDNS ICE obfuscation disabled for the test. Local ONNX inference ran on a blank frame and the empty attendance batch produced no events.
- The environment-to-JSON command, AWS credential fallback and RDS certificate and hostname verification were checked with local fixtures and mocked clients. The AWS CLI was used for offline schema checks of key provisioning operations.
- The documentation checks covered Bash syntax, relative links and anchors, Mermaid rendering, image integrity, and local GitHub-style previews at desktop and mobile widths in both color schemes.
- Gitleaks found a historical credential pattern. The staged clean snapshot and its working directory passed Gitleaks, and staged files were checked separately against the extracted private values.
- macOS emitted an Objective-C warning about duplicate video-capture classes from the PyAV and OpenCV wheels. The Report page also emitted a Streamlit component deprecation warning. These are documented rather than changing the dependency manifest or rewriting page code.
- Live AWS IAM, EC2, S3, face indexing and matching, RDS, SNS delivery, trusted HTTPS and remote ICE were outside the local verification. Platform tests on Ubuntu and Windows remain open.

## Create a clean local snapshot

Run the following from the documented project root if you need to regenerate the export. It copies an explicit allowlist to a new sibling directory. It takes the current working copy, including the current pages, and initializes fresh Git history. Choose a new destination if the sibling directory already exists.

```bash
(
  set -eo pipefail
  SOURCE_DIR="$(pwd -P)"
  EXPORT_DIR="$(dirname "$SOURCE_DIR")/FaceApp-github"
  test -f "$SOURCE_DIR/docs/PUBLISHING.md"
  mkdir "$EXPORT_DIR"
  tar -C "$SOURCE_DIR" -cf - -- \
    .env.example .gitignore .streamlit/config.toml \
    Home.py auth.py aws_helper.py aws_test.py check_rds.py face_rec.py upload_logs.py \
    pages/1_Real_Time_Prediction.py pages/2_Registration_form.py pages/3_Report.py \
    assets/style.css assets/tech_bg.png requirements.txt current_packages.txt \
    README.md SETUP.md AWS_DEPLOYMENT.md ARCHITECTURE.md TROUBLESHOOTING.md \
    docs/PUBLISHING.md docs/diagrams/*.mmd docs/images/hero.svg docs/images/aws-architecture.svg \
    docs/images/badges/*.svg docs/images/app-*.png | tar -xf - -C "$EXPORT_DIR"
  cd "$EXPORT_DIR"
  git init -b main
  git add -- .
  git status --short
  git diff --cached --check -- '*.md' .gitignore .env.example docs/
)
```

## Publish the reviewed snapshot

From the clean export, review the staged file list and commit. Run the GitHub commands when you are ready to create a public repository. Use a new repository name if GitHub shows it already exists.

```bash
cd ../FaceApp-github
git diff --cached --stat
git diff --cached --name-only
git commit -m "Publish AWS face recognition attendance portfolio"
git log --oneline -1

gh auth login --hostname github.com --git-protocol https
gh repo create aws-face-recognition-attendance --public --source=. --remote=origin \
  --description "Browser-based face enrollment, live recognition and attendance reporting with Python, Streamlit and AWS."
git push -u origin main
gh repo edit --add-topic aws,face-recognition,attendance-system,streamlit,python,amazon-rekognition,amazon-s3,mysql,webrtc,computer-vision
```

If you already created an empty GitHub repository in your browser, replace `gh repo create` with the following. Enter that new repository's HTTPS clone URL.

```bash
printf 'New empty GitHub repository HTTPS clone URL: '
read -r GITHUB_REPO_URL
git remote add origin "$GITHUB_REPO_URL"
git push -u origin main
```
