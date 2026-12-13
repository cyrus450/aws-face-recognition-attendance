from aws_helper import aws

def test_aws():
    print("==================================================")
    print("         AWS INTEGRATION TEST SCRIPT             ")
    print("==================================================")
    
    if not aws.is_configured():
        print("[!] Configure aws_config.json before running AWS diagnostics.")
        return

    config = aws.config

    # 1. Test S3
    print("\n[1/4] Testing Amazon S3 Connection...")
    try:
        s3 = aws.s3
        bucket_name = config['s3_bucket_name']
        s3.head_bucket(Bucket=bucket_name)
        print(f"[+] SUCCESS: Connected to S3 bucket '{bucket_name}' successfully.")
    except Exception as e:
        print(f"[-] FAILED: S3 Connection failed. Error: {e}")

    # 2. Test Rekognition
    print("\n[2/4] Testing Amazon Rekognition...")
    try:
        rekognition = aws.rekognition
        collection_id = config['rekognition_collection_id']
        try:
            rekognition.describe_collection(CollectionId=collection_id)
            print(f"[+] SUCCESS: Rekognition collection '{collection_id}' exists and is accessible.")
        except rekognition.exceptions.ResourceNotFoundException:
            rekognition.create_collection(CollectionId=collection_id)
            print(f"[+] SUCCESS: Created Rekognition collection '{collection_id}' successfully.")
    except Exception as e:
        print(f"[-] FAILED: Rekognition Connection failed. Error: {e}")

    # 3. Test RDS MySQL
    print("\n[3/4] Testing Amazon RDS MySQL Connection...")
    try:
        conn = aws.get_db_connection(connect_timeout=5)
        print("[+] SUCCESS: Connected to RDS MySQL Database server.")
        
        # Test query
        cursor = conn.cursor()
        cursor.execute(f"CREATE DATABASE IF NOT EXISTS {config['rds_db_name']}")
        cursor.execute(f"USE {config['rds_db_name']}")
        cursor.execute("SELECT VERSION()")
        version = cursor.fetchone()
        print(f"[+] SUCCESS: Running MySQL Version: {version[0]}")
        cursor.close()
        conn.close()
    except Exception as e:
        print(f"[-] FAILED: RDS MySQL Connection failed. Error: {e}")
        print("    (Run inside the application VPC and check the RDS security group and TLS settings.)")

    # 4. Test SNS
    print("\n[4/4] Testing Amazon SNS Alert...")
    try:
        sns = aws.sns
        topic_arn = config['sns_topic_arn']
        response = sns.publish(
            TopicArn=topic_arn,
            Subject="AWS Integration Test",
            Message="This is a test notification from your local Face Recognition Attendance System script."
        )
        print(f"[+] SUCCESS: Message published to SNS Topic. MessageId: {response['MessageId']}")
    except Exception as e:
        print(f"[-] FAILED: SNS publish failed. Error: {e}")

    print("\n==================================================")
    print("                 TEST COMPLETED                   ")
    print("==================================================")

if __name__ == '__main__':
    test_aws()
