import os

import redis

# Connect only when a destination was explicitly supplied.
redis_url = os.getenv('FACEAPP_REDIS_URL')
if not redis_url:
    raise SystemExit('Set FACEAPP_REDIS_URL to the intended Redis destination.')
r = redis.StrictRedis.from_url(redis_url)

# Simulated Logs
with open('simulated_logs.txt', 'r') as f:
    logs_text = f.read()

encoded_logs = logs_text.split('\n')

# Push into Redis database
r.lpush('attendance:logs', *encoded_logs)
