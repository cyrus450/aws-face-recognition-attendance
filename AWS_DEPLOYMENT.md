# Deploy on AWS

[README](README.md) · [Local setup](SETUP.md) · [Architecture](ARCHITECTURE.md) · [Troubleshooting](TROUBLESHOOTING.md)

Deploy an operator-only portfolio demo on Ubuntu 24.04 EC2 with private RDS MySQL 8.4, S3, Rekognition and SNS. The current Streamlit pages have no active login. Use the private SSH-forwarded access path for the demo. Choose a Region that supports all services and use a dedicated AWS account or sandbox. Verify prices for EC2, public IPv4, EBS, RDS, storage, Rekognition calls and SNS before provisioning. [AWS Pricing](https://aws.amazon.com/pricing/)

## 1. Set up the operator shell

**Workstation.** Use a federated operator profile. For a new sandbox, enable an IAM Identity Center organization instance with AWS account access, add a user to your identity source and assign that user a provisioning permission set for the sandbox account. Use the access portal URL and the Identity Center Region when configuring SSO. The provisioning principal needs permissions for the resources created here, including `iam:PassRole` for the EC2 role and access to read the RDS-managed master secret. The application role is created in step 4. [Enable IAM Identity Center](https://docs.aws.amazon.com/singlesignon/latest/userguide/enable-identity-center.html) · [Assign account access](https://docs.aws.amazon.com/singlesignon/latest/userguide/useraccess.html)

Install Git via [SETUP.md](SETUP.md#prerequisites) and [AWS CLI v2](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html). Start a Bash shell and keep it open for the workstation blocks. Replace the example deployment Region if needed.

```bash
bash
aws configure sso --profile faceapp-operator
aws sso login --profile faceapp-operator
export AWS_PROFILE=faceapp-operator AWS_REGION=us-east-1 AWS_DEFAULT_REGION=us-east-1 AWS_PAGER=
aws sts get-caller-identity

AWS_ACCOUNT_ID="$(aws sts get-caller-identity --query Account --output text)"
NAME="faceapp-demo"
BUCKET="$NAME-$AWS_ACCOUNT_ID-$AWS_REGION"
COLLECTION="$NAME"
ROLE="$NAME-ec2"
PROFILE="$ROLE"
DB_INSTANCE="$NAME"
DB_SUBNET_GROUP="$NAME-private"
DB_PARAMETER_GROUP="$NAME-mysql84"
KEY_NAME="$NAME"
KEY_PATH="$HOME/.ssh/$KEY_NAME-ed25519"
RUN_DIR="$(mktemp -d)"
chmod 700 "$RUN_DIR"
read -r -p 'Your workstation public IPv4 CIDR (single IP ending in /32): ' OPERATOR_CIDR
read -r -p 'Destination email address for demo alerts: ' ALERT_EMAIL
read -r AZ1 AZ2 _ <<< "$(aws ec2 describe-availability-zones \
  --filters Name=state,Values=available \
  --query 'AvailabilityZones[0:2].ZoneName' --output text)"
printf 'Region %s. Availability Zones %s and %s. Working files %s\n' "$AWS_REGION" "$AZ1" "$AZ2" "$RUN_DIR"
```

These commands expect unused resource names in the account and Region. If a step fails, inspect the error and resume at that step. The walkthrough uses a dedicated VPC and the standard commercial AWS partition.

## 2. Create the VPC and security groups

**Workstation.** EC2 uses a public subnet for outbound AWS API access and SSH from the operator IP. RDS gets a subnet group spanning two private subnets in distinct Availability Zones. RDS accepts TCP 3306 from the application security group only. Leave TCP 8501 closed at the EC2 security group.

```bash
VPC_ID="$(aws ec2 create-vpc --cidr-block 10.42.0.0/16 \
  --tag-specifications "ResourceType=vpc,Tags=[{Key=Name,Value=$NAME}]" \
  --query Vpc.VpcId --output text)"
aws ec2 wait vpc-available --vpc-ids "$VPC_ID"
aws ec2 modify-vpc-attribute --vpc-id "$VPC_ID" --enable-dns-support '{"Value":true}'
aws ec2 modify-vpc-attribute --vpc-id "$VPC_ID" --enable-dns-hostnames '{"Value":true}'
PUBLIC_SUBNET="$(aws ec2 create-subnet --vpc-id "$VPC_ID" \
  --availability-zone "$AZ1" --cidr-block 10.42.1.0/24 --query Subnet.SubnetId --output text)"
PRIVATE_SUBNET_1="$(aws ec2 create-subnet --vpc-id "$VPC_ID" \
  --availability-zone "$AZ1" --cidr-block 10.42.11.0/24 --query Subnet.SubnetId --output text)"
PRIVATE_SUBNET_2="$(aws ec2 create-subnet --vpc-id "$VPC_ID" \
  --availability-zone "$AZ2" --cidr-block 10.42.12.0/24 --query Subnet.SubnetId --output text)"
IGW_ID="$(aws ec2 create-internet-gateway --query InternetGateway.InternetGatewayId --output text)"
aws ec2 attach-internet-gateway --internet-gateway-id "$IGW_ID" --vpc-id "$VPC_ID"
PUBLIC_ROUTE="$(aws ec2 create-route-table --vpc-id "$VPC_ID" --query RouteTable.RouteTableId --output text)"
aws ec2 create-route --route-table-id "$PUBLIC_ROUTE" --destination-cidr-block 0.0.0.0/0 --gateway-id "$IGW_ID"
PUBLIC_ASSOC="$(aws ec2 associate-route-table --route-table-id "$PUBLIC_ROUTE" \
  --subnet-id "$PUBLIC_SUBNET" --query AssociationId --output text)"
APP_SG="$(aws ec2 create-security-group --vpc-id "$VPC_ID" --group-name "$NAME-app" \
  --description 'Face attendance EC2' --query GroupId --output text)"
DB_SG="$(aws ec2 create-security-group --vpc-id "$VPC_ID" --group-name "$NAME-db" \
  --description 'Face attendance RDS' --query GroupId --output text)"
aws ec2 authorize-security-group-ingress --group-id "$APP_SG" --protocol tcp --port 22 --cidr "$OPERATOR_CIDR"
aws ec2 authorize-security-group-ingress --group-id "$DB_SG" --protocol tcp --port 3306 --source-group "$APP_SG"
```

## 3. Create storage, face collection and email topic

**Workstation.** S3 uses blocked public access and server-side encryption. Rekognition indexes the enrollment photo by S3 object reference, so it must use the bucket's Region. Confirm the SNS subscription from the recipient inbox before testing. [AWS face indexing API](https://docs.aws.amazon.com/rekognition/latest/APIReference/API_IndexFaces.html) · [SNS email subscriptions](https://docs.aws.amazon.com/sns/latest/dg/sns-email-notifications.html)

```bash
if [ "$AWS_REGION" = us-east-1 ]; then
  aws s3api create-bucket --bucket "$BUCKET"
else
  aws s3api create-bucket --bucket "$BUCKET" \
    --create-bucket-configuration "LocationConstraint=$AWS_REGION"
fi
aws s3api put-public-access-block --bucket "$BUCKET" \
  --public-access-block-configuration BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
aws s3api put-bucket-encryption --bucket "$BUCKET" \
  --server-side-encryption-configuration '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}'
aws rekognition create-collection --collection-id "$COLLECTION"
TOPIC_ARN="$(aws sns create-topic --name "$NAME" --query TopicArn --output text)"
aws sns subscribe --topic-arn "$TOPIC_ARN" --protocol email --notification-endpoint "$ALERT_EMAIL"
aws sns list-subscriptions-by-topic --topic-arn "$TOPIC_ARN" --query 'Subscriptions[].SubscriptionArn'
```

## 4. Attach the least-privilege application role

**Workstation.** The runtime needs only the photo-key prefix, the pre-created collection and the topic. S3 read permission allows indexing by object reference. The app tries to create a missing collection during lazy setup. Create it with the operator as in step 3, so the instance role can omit `rekognition:CreateCollection`. The existing `aws_test.py` runs `HeadBucket`, which requires bucket-level `s3:ListBucket`. Use the provisioning principal for that probe or use the runtime verification steps in step 8. [Rekognition IAM actions and resources](https://docs.aws.amazon.com/service-authorization/latest/reference/list_rekognition.html) · [EC2 instance roles](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/attach-iam-role.html)

```bash
cat > "$RUN_DIR/ec2-trust.json" <<'JSON'
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Principal": {"Service": "ec2.amazonaws.com"},
    "Action": "sts:AssumeRole"
  }]
}
JSON
cat > "$RUN_DIR/app-policy.json" <<JSON
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"],
      "Resource": "arn:aws:s3:::$BUCKET/user_*.jpg"
    },
    {
      "Effect": "Allow",
      "Action": ["rekognition:DescribeCollection", "rekognition:IndexFaces",
                 "rekognition:SearchFacesByImage", "rekognition:ListFaces", "rekognition:DeleteFaces"],
      "Resource": "arn:aws:rekognition:$AWS_REGION:$AWS_ACCOUNT_ID:collection/$COLLECTION"
    },
    {
      "Effect": "Allow",
      "Action": "sns:Publish",
      "Resource": "$TOPIC_ARN"
    }
  ]
}
JSON
aws iam create-role --role-name "$ROLE" --assume-role-policy-document "file://$RUN_DIR/ec2-trust.json"
aws iam put-role-policy --role-name "$ROLE" --policy-name FaceAttendanceRuntime \
  --policy-document "file://$RUN_DIR/app-policy.json"
aws iam create-instance-profile --instance-profile-name "$PROFILE"
aws iam add-role-to-instance-profile --instance-profile-name "$PROFILE" --role-name "$ROLE"
aws iam wait instance-profile-exists --instance-profile-name "$PROFILE"
```

## 5. Provision private MySQL and EC2

**Workstation.** Start RDS. Its master password is managed in Secrets Manager. The app uses a separate SQL account created in the next section. Choose a currently offered MySQL 8.4 minor version for your account and Region. [Create an RDS instance](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_CreateDBInstance.html) · [Require RDS MySQL TLS](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/mysql-ssl-connections.require-ssl.html)

```bash
aws rds create-db-subnet-group --db-subnet-group-name "$DB_SUBNET_GROUP" \
  --db-subnet-group-description 'Private Face Attendance subnets' \
  --subnet-ids "$PRIVATE_SUBNET_1" "$PRIVATE_SUBNET_2"
aws rds create-db-parameter-group --db-parameter-group-name "$DB_PARAMETER_GROUP" \
  --db-parameter-group-family mysql8.4 --description 'Face Attendance with TLS required'
aws rds modify-db-parameter-group --db-parameter-group-name "$DB_PARAMETER_GROUP" \
  --parameters 'ParameterName=require_secure_transport,ParameterValue=1,ApplyMethod=immediate'
aws rds describe-db-engine-versions --engine mysql --query "DBEngineVersions[?starts_with(EngineVersion, '8.4.')].EngineVersion"
read -r -p 'An available MySQL 8.4 version from the list: ' MYSQL_VERSION
aws rds create-db-instance --db-instance-identifier "$DB_INSTANCE" \
  --engine mysql --engine-version "$MYSQL_VERSION" --db-instance-class db.t4g.micro \
  --allocated-storage 20 --storage-type gp3 --storage-encrypted \
  --db-subnet-group-name "$DB_SUBNET_GROUP" --db-parameter-group-name "$DB_PARAMETER_GROUP" \
  --vpc-security-group-ids "$DB_SG" --no-publicly-accessible --no-multi-az \
  --master-username faceapp_admin --manage-master-user-password --backup-retention-period 1
```

**Workstation.** Launch an Ubuntu Server 24.04 x86-64 EC2 instance with IMDSv2. If the profile has just been created and EC2 returns an invalid profile error, wait for IAM propagation and retry the launch. [Canonical Ubuntu AMI guidance](https://documentation.ubuntu.com/aws/aws-how-to/instances/find-ubuntu-images/) · [EC2 instance metadata options](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/configuring-instance-metadata-options.html)

```bash
mkdir -p "$HOME/.ssh"
test -f "$KEY_PATH" || ssh-keygen -t ed25519 -f "$KEY_PATH" -C "$KEY_NAME"
aws ec2 import-key-pair --key-name "$KEY_NAME" --public-key-material "fileb://$KEY_PATH.pub"
AMI_ID="$(aws ssm get-parameter \
  --name /aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id \
  --query Parameter.Value --output text)"
ROOT_DEVICE="$(aws ec2 describe-images --image-ids "$AMI_ID" --query 'Images[0].RootDeviceName' --output text)"
INSTANCE_ID="$(aws ec2 run-instances --image-id "$AMI_ID" --instance-type t3.medium \
  --key-name "$KEY_NAME" --iam-instance-profile "Name=$PROFILE" \
  --metadata-options HttpTokens=required,HttpEndpoint=enabled --count 1 \
  --network-interfaces "DeviceIndex=0,SubnetId=$PUBLIC_SUBNET,Groups=$APP_SG,AssociatePublicIpAddress=true,DeleteOnTermination=true" \
  --block-device-mappings "DeviceName=$ROOT_DEVICE,Ebs={VolumeSize=20,VolumeType=gp3,Encrypted=true,DeleteOnTermination=true}" \
  --tag-specifications "ResourceType=instance,Tags=[{Key=Name,Value=$NAME}]" \
  --query 'Instances[0].InstanceId' --output text)"
aws ec2 wait instance-status-ok --instance-ids "$INSTANCE_ID"
PUBLIC_IP="$(aws ec2 describe-instances --instance-ids "$INSTANCE_ID" \
  --query 'Reservations[0].Instances[0].PublicIpAddress' --output text)"
aws rds wait db-instance-available --db-instance-identifier "$DB_INSTANCE"
RDS_HOST="$(aws rds describe-db-instances --db-instance-identifier "$DB_INSTANCE" \
  --query 'DBInstances[0].Endpoint.Address' --output text)"
aws rds describe-db-instances --db-instance-identifier "$DB_INSTANCE" \
  --query 'DBInstances[0].MasterUserSecret.SecretArn' --output text
```

Save resource identifiers for cleanup. Keep this generated file on the workstation.

```bash
(
  umask 077
  for var in AWS_PROFILE AWS_REGION AWS_DEFAULT_REGION BUCKET COLLECTION TOPIC_ARN ROLE PROFILE \
    DB_INSTANCE DB_SUBNET_GROUP DB_PARAMETER_GROUP INSTANCE_ID KEY_NAME KEY_PATH PUBLIC_IP RDS_HOST VPC_ID \
    PUBLIC_SUBNET PRIVATE_SUBNET_1 PRIVATE_SUBNET_2 IGW_ID PUBLIC_ROUTE PUBLIC_ASSOC APP_SG DB_SG OPERATOR_CIDR; do
    printf 'export %s=%q\n' "$var" "${!var}"
  done > "$RUN_DIR/resources.env"
)
printf 'Cleanup state file: %s/resources.env\n' "$RUN_DIR"
ssh -i "$KEY_PATH" "ubuntu@$PUBLIC_IP"
```

## 6. Install and initialize on EC2

**Inside EC2.** Enter the clone URL of your reviewed snapshot or upload that snapshot over SSH. Install from the repository root.

```bash
sudo apt-get update
sudo apt-get install -y git curl ca-certificates python3.12 python3.12-venv \
  python3.12-dev build-essential pkg-config libgl1 libglib2.0-0t64 mysql-client
printf 'Repository HTTPS clone URL: '
read -r REPO_URL
git clone "$REPO_URL" "$HOME/faceapp"
cd "$HOME/faceapp"
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip check

install -d -m 700 "$HOME/.local/share/faceapp"
curl -fLsS https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem \
  -o "$HOME/.local/share/faceapp/rds-global-bundle.pem"
```

**Workstation, in a second terminal with the saved state loaded.** Transfer only configuration identifiers. The DB password is collected on EC2.

```bash
printf 'Path to the workstation resources.env produced above: '
read -r RESOURCE_STATE
. "$RESOURCE_STATE"

ssh -i "$KEY_PATH" "ubuntu@$PUBLIC_IP" \
  'cd "$HOME/faceapp" && umask 077 && cat > .env' <<EOF_REMOTE
AWS_REGION=$AWS_REGION
AWS_PROFILE=
FACEAPP_S3_BUCKET=$BUCKET
FACEAPP_REKOGNITION_COLLECTION=$COLLECTION
FACEAPP_SNS_TOPIC_ARN=$TOPIC_ARN
FACEAPP_RDS_HOST=$RDS_HOST
FACEAPP_RDS_USER=faceapp_app
FACEAPP_RDS_DB=faceapp
FACEAPP_RDS_CA_FILE=\$HOME/.local/share/faceapp/rds-global-bundle.pem
FACEAPP_REDIS_URL=
EOF_REMOTE
```

Retrieve the generated master password via the RDS instance's linked secret in the Secrets Manager console, using your provisioning identity. Choose and store a strong, random hex password of at least 32 characters for the application user. On EC2 paste that app password at the first hidden prompt and the **master** password at MySQL's prompt. The grant includes `CREATE` on the dedicated database because the app runs `CREATE DATABASE IF NOT EXISTS` and `CREATE TABLE IF NOT EXISTS` at lazy initialization. MySQL account authentication is separate from IAM.

**Inside EC2.**

```bash
cd "$HOME/faceapp"
set -a
. ./.env
set +a
unset AWS_PROFILE AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN

(
  set -eu
  read -r -s -p 'New application SQL password (32+ hex characters): ' APP_SQL_PASSWORD
  printf '\n'
  if ! [[ "$APP_SQL_PASSWORD" =~ ^[[:xdigit:]]{32,}$ ]]; then
    printf 'Use a random password with at least 32 hexadecimal characters.\n' >&2
    exit 1
  fi
  mysql --host="$FACEAPP_RDS_HOST" --port=3306 --user=faceapp_admin --password \
    --ssl-mode=VERIFY_IDENTITY --ssl-ca="$FACEAPP_RDS_CA_FILE" <<SQL
CREATE DATABASE IF NOT EXISTS faceapp;
CREATE USER 'faceapp_app'@'%' IDENTIFIED BY '$APP_SQL_PASSWORD' REQUIRE SSL;
GRANT SELECT, INSERT, DELETE, CREATE ON faceapp.* TO 'faceapp_app'@'%';
SQL
)
```

On EC2, run the [JSON generation block in SETUP.md](SETUP.md#configure-aws-mode) with the application SQL password. Then initialize the tables and start the app. The setup process can import `simulated_logs.txt` if it is present and the log table is empty. Use the clean export for a new deployment.

```bash
cd "$HOME/faceapp"
source .venv/bin/activate
python -c 'from aws_helper import aws; aws.create_tables()'
python -m streamlit run Home.py --server.address 127.0.0.1 \
  --server.enableCORS=true --server.enableXsrfProtection=true \
  --browser.gatherUsageStats=false
```

## 7. Connect and test the webcam

**Workstation.** With Streamlit running in the EC2 terminal, open a second workstation Bash terminal and keep the port forward running.

```bash
printf 'Path to resources.env: '
read -r RESOURCE_STATE
. "$RESOURCE_STATE"
ssh -i "$KEY_PATH" -o ExitOnForwardFailure=yes -N -L 8501:127.0.0.1:8501 "ubuntu@$PUBLIC_IP"
```

Open [http://localhost:8501](http://localhost:8501) on the workstation. The loopback page is a secure browser context and the SSH tunnel protects the UI and camera-form upload across the network. The separate WebRTC media path requires viable ICE candidates. The application supplies a STUN server. SSH port forwarding carries HTTP/WebSocket traffic and does not relay WebRTC media. If a network blocks peer media, test on localhost or configure an authorized TURN relay and supply it in the page's `rtc_configuration`. This version does not expose TURN settings in `.env`. [streamlit-webrtc deployment requirements](https://github.com/whitphx/streamlit-webrtc#serving-from-remote-host)

### Optional trusted HTTPS

For a remote browser URL, terminate TLS at a reverse proxy with a certificate the browser trusts for the hostname and keep Streamlit on loopback. Put an access boundary in front of all pages. For a restricted HTTPS demo, the following example uses Apache on Ubuntu and a certificate already issued for your DNS hostname. Create the DNS A record to the EC2 IP with your DNS provider, put the certificate chain and key on EC2 through your approved certificate workflow and restrict inbound HTTPS to your operator IP. Use port 443 for the application and keep 8501 private. WebSocket signaling and WebRTC media are separate. [Streamlit HTTPS guidance](https://docs.streamlit.io/develop/concepts/configuration/https-support)

**Inside EC2**, while keeping the app running in its own terminal.

```bash
sudo apt-get install -y apache2
sudo a2enmod ssl proxy proxy_http proxy_wstunnel
read -r -p 'DNS hostname for the trusted certificate: ' APP_DOMAIN
read -r -p 'Absolute path to the certificate full chain: ' TLS_CHAIN
read -r -p 'Absolute path to the private key: ' TLS_KEY
sudo tee /etc/apache2/sites-available/faceapp.conf >/dev/null <<APACHE
<VirtualHost *:443>
  ServerName $APP_DOMAIN
  SSLEngine on
  SSLCertificateFile "$TLS_CHAIN"
  SSLCertificateKeyFile "$TLS_KEY"
  ProxyRequests Off
  ProxyPreserveHost On
  ProxyPass /_stcore/stream ws://127.0.0.1:8501/_stcore/stream
  ProxyPassReverse /_stcore/stream ws://127.0.0.1:8501/_stcore/stream
  ProxyPass / http://127.0.0.1:8501/
  ProxyPassReverse / http://127.0.0.1:8501/
</VirtualHost>
APACHE
sudo a2ensite faceapp
sudo apache2ctl configtest && sudo systemctl reload apache2
```

**Workstation**, using the saved state variables.

```bash
aws ec2 authorize-security-group-ingress --group-id "$APP_SG" --protocol tcp --port 443 --cidr "$OPERATOR_CIDR"
read -r -p 'Application DNS hostname: ' APP_DOMAIN
curl -fsS "https://$APP_DOMAIN/_stcore/health"
```

## 8. Verify the deployment

**Inside EC2**, in a separate SSH session from the running Streamlit process.

```bash
cd "$HOME/faceapp"
source .venv/bin/activate
curl -fsS http://127.0.0.1:8501/_stcore/health
python - <<'PY'
from aws_helper import aws

assert aws.is_configured(), "AWS config is missing"
print("Caller:", aws.session.client("sts").get_caller_identity()["Arn"])
print("Collection:", aws.rekognition.describe_collection(
    CollectionId=aws.config["rekognition_collection_id"]
)["StatusCode"])
with aws.get_db_connection() as connection:
    with connection.cursor() as cursor:
        cursor.execute("SHOW SESSION STATUS LIKE 'Ssl_cipher'")
        _, cipher = cursor.fetchone()
        assert cipher, "MySQL TLS is inactive"
        print("Database TLS:", cipher)
PY
```

Check that the role ARN is an assumed instance role. Enroll a consenting demo participant, verify the authorized operator can see a profile row and designated S3 key, then run prediction and look for a new attendance row and email to the confirmed SNS subscription. A local camera smoke test can pass while remote ICE negotiation fails. Run `python aws_test.py` only when you intend to create a missing collection or DB schema and send a test SNS email. Run `python check_rds.py` only in a private terminal because it prints database contents.

## 9. Clean up demo resources

**Workstation.** These commands permanently remove the demo resources and data. Confirm resource names and retain required records or a final RDS snapshot before deletion. The example assumes the walkthrough's unversioned bucket. If versioning was enabled later, remove object versions and delete markers before removing the bucket. [Emptying an S3 bucket](https://docs.aws.amazon.com/AmazonS3/latest/userguide/empty-bucket.html)

```bash
printf 'Path to resources.env: '
read -r RESOURCE_STATE
. "$RESOURCE_STATE"
aws sts get-caller-identity

aws ec2 terminate-instances --instance-ids "$INSTANCE_ID"
aws ec2 wait instance-terminated --instance-ids "$INSTANCE_ID"
aws rds delete-db-instance --db-instance-identifier "$DB_INSTANCE" \
  --skip-final-snapshot --delete-automated-backups
aws rds wait db-instance-deleted --db-instance-identifier "$DB_INSTANCE"
aws s3 rb "s3://$BUCKET" --force
aws rekognition delete-collection --collection-id "$COLLECTION"
aws sns delete-topic --topic-arn "$TOPIC_ARN"

aws rds delete-db-subnet-group --db-subnet-group-name "$DB_SUBNET_GROUP"
aws rds delete-db-parameter-group --db-parameter-group-name "$DB_PARAMETER_GROUP"
aws iam remove-role-from-instance-profile --instance-profile-name "$PROFILE" --role-name "$ROLE"
aws iam delete-instance-profile --instance-profile-name "$PROFILE"
aws iam delete-role-policy --role-name "$ROLE" --policy-name FaceAttendanceRuntime
aws iam delete-role --role-name "$ROLE"
aws ec2 delete-key-pair --key-name "$KEY_NAME"

aws ec2 delete-security-group --group-id "$DB_SG"
aws ec2 delete-security-group --group-id "$APP_SG"
aws ec2 disassociate-route-table --association-id "$PUBLIC_ASSOC"
aws ec2 delete-route-table --route-table-id "$PUBLIC_ROUTE"
aws ec2 delete-subnet --subnet-id "$PUBLIC_SUBNET"
aws ec2 delete-subnet --subnet-id "$PRIVATE_SUBNET_1"
aws ec2 delete-subnet --subnet-id "$PRIVATE_SUBNET_2"
aws ec2 detach-internet-gateway --internet-gateway-id "$IGW_ID" --vpc-id "$VPC_ID"
aws ec2 delete-internet-gateway --internet-gateway-id "$IGW_ID"
aws ec2 delete-vpc --vpc-id "$VPC_ID"
```

Check the account for retained snapshots, unattached volumes, Secrets Manager items, separately allocated IPs and any optional DNS or TURN resources you created. Remove the local demo artifacts according to your retention policy.
