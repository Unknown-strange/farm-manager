#!/bin/sh
# Asks the backend if it and its database are working. Cron runs this every 4 minutes.
now=$(date '+%Y-%m-%d %H:%M:%S')
if wget -q -T 10 -O /dev/null http://backend:8000/health; then
  echo "$now OK: backend and database are working"
else
  echo "$now FAILED: backend or database is not answering"
  exit 1
fi
