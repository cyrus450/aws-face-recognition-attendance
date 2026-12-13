# Troubleshooting

[README](README.md) · [Local setup](SETUP.md) · [AWS deployment](AWS_DEPLOYMENT.md) · [Architecture](ARCHITECTURE.md)

## App startup and dependencies

| Symptom | Check |
| --- | --- |
| `ModuleNotFoundError` | Activate the Python 3.12 virtual environment and run `python -m pip install -r requirements.txt`. Launch with `python -m streamlit` to use the same interpreter. |
| Package build fails for a native wheel | Confirm your OS, architecture and Python version. Install the OS packages in [SETUP.md](SETUP.md). If PyAV must build from source, install matching FFmpeg development libraries for your OS. |
| `ImportError: libGL.so.1`, missing GLib, or a `cv2` import error | Install the Ubuntu prerequisites. Inspect `python -m pip list` for both OpenCV variants if InsightFace pulled in its own dependency. They share the `cv2` namespace. A fresh venv is the safest first retry. |
| Home fails at InsightFace initialization | Confirm the model path, both ONNX files, the model license metadata where supplied, and CPU ONNX Runtime availability. Run from the repository root. |
| Port 8501 already in use | Use `--server.port 8502` and update the health URL and any proxy or tunnel target. |
| AWS indicators appear but operations fail | Home checks config values. Verify the AWS caller, collection, database TLS and SNS subscription separately. |
| Cloud mode starts unexpectedly during local development | Use a clean copy with no `aws_config.json`. Changing that file requires a process restart. |

```bash
source .venv/bin/activate
python --version
python -m pip check
python -c 'import cv2, onnxruntime; print(cv2.__version__, onnxruntime.get_available_providers())'
curl -fsS http://127.0.0.1:8501/_stcore/health
```

## Camera and live video

- Verify camera permission in the browser and OS. Try another browser tab or a single camera client if the device is busy.
- Count the camera-form still and the real-time stream as separate checks. The still goes through Streamlit. The stream negotiates a peer connection with ICE.
- Open loopback locally, or use trusted HTTPS for a real remote hostname. For EC2 via SSH, the tunneled page has a loopback origin. WebRTC still needs a separate reachable media route.
- If **START** stays on connecting, inspect the browser's ICE state, such as Chromium's `chrome://webrtc-internals`. STUN-only networks can fail under restrictive NAT or blocked UDP. Restrict demo access and use a TURN relay when needed. [streamlit-webrtc remote hosting](https://github.com/whitphx/streamlit-webrtc#serving-from-remote-host)
- A reverse proxy must forward Streamlit's WebSocket upgrade. Health can pass even if the WebSocket or media path fails.
- Keep the stream open for one or more complete flush intervals. Stopping too early can leave observations buffered.

## AWS services

AWS commands below assume the authorized operator profile and variables from [AWS deployment](AWS_DEPLOYMENT.md) are loaded in the workstation shell.

| Symptom | Check |
| --- | --- |
| `NoCredentialsError`, expired SSO, unexpected caller | Run the caller check below. Renew the workstation SSO session or verify the EC2 instance profile and clear static credential overrides. |
| S3 `403` in `aws_test.py` | Its `HeadBucket` requires `s3:ListBucket`. The instance role has explicit object-level permissions for the app. Use the operator to check the bucket and examine exact app operations separately. |
| `InvalidS3ObjectException` when enrolling | Confirm S3 and Rekognition are in the same Region and the runtime role can read `user_*.jpg`. Check the object key and registration photo. |
| Collection not found | Verify the collection ID, Region and account. Create the collection as operator before starting with the runtime role. |
| MySQL times out | Run on EC2. Confirm the endpoint resolves and RDS accepts TCP 3306 from the application security group. Keep RDS private. |
| MySQL TLS or hostname verification fails | Use the RDS endpoint hostname as `FACEAPP_RDS_HOST`, the official CA bundle and an absolute readable file path. An IP address or custom alias may fail identity verification. |
| SQL permission errors | Verify the application's database-scoped grant includes `SELECT`, `INSERT`, `DELETE` and `CREATE`. Keep app and master accounts separate. |
| No email after an event | Check the SQL row first, confirm the SNS subscription, verify the runtime role can publish to that ARN, and check the subscriber's spam folder. The enrolled profile email is independent of SNS. |
| Display shows a user after an incomplete deletion | Check S3, the face collection and the SQL row separately. The old in-memory prediction session may also retain cached metadata. |

```bash
aws sts get-caller-identity
aws s3api get-bucket-location --bucket "$BUCKET"
aws rekognition describe-collection --collection-id "$COLLECTION"
aws rds describe-db-instances --db-instance-identifier "$DB_INSTANCE" \
  --query 'DBInstances[0].[DBInstanceStatus,PubliclyAccessible,Endpoint.Port]'
aws sns list-subscriptions-by-topic --topic-arn "$TOPIC_ARN" \
  --query 'Subscriptions[].SubscriptionArn'
```

## Local storage and reports

- If Home describes a local pickle but Redis is present, inspect startup logs. Local Redis takes precedence over the optional URL and pickle.
- To start a fresh pickle demo, stop the app and move the old pickle to a private directory. Keep inherited or downloaded pickles out of the runnable checkout.
- The pickle adapter lacks Redis hash deletion methods. Use a dedicated Redis instance to exercise local deletion, or create a fresh isolated demo store.
- Names with the `@` delimiter can break log parsing. Use demo names without it. Empty or malformed legacy logs can affect parsing.
- To see short observations in the filter tab, set duration to zero. The initial filter is greater than six hours. A visible check-in and a **Present** classification represent different conditions.
- The report has no independent roster or scheduled-day data. A missing person in the display may have no source events for any date.
