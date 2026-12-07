#!/bin/bash
# Reads the real secret values from the cluster and makes sure none of them
# show up in the logs of the pods in the namespace. Nothing secret is printed.
#
# usage: ./scripts/check-secrets-in-logs.sh [namespace]

NS=${1:-flaskapp-lab}

DB_PASS=$(kubectl -n "$NS" get secret mysql-secret -o jsonpath='{.data.MYSQL_ROOT_PASSWORD}' | base64 -d)
FLASK_KEY=$(kubectl -n "$NS" get secret flask-secret -o jsonpath='{.data.FLASK_SECRET_KEY}' | base64 -d)

if [ -z "$DB_PASS" ] || [ -z "$FLASK_KEY" ]; then
  echo "could not read mysql-secret / flask-secret in namespace $NS"
  exit 1
fi

failed=0
for pod in $(kubectl -n "$NS" get pods -o name); do
  if kubectl -n "$NS" logs "$pod" --all-containers | grep -q -F -e "$DB_PASS" -e "$FLASK_KEY"; then
    echo "FAIL  $pod  (secret value found in logs)"
    failed=1
  else
    echo "OK    $pod"
  fi
done

exit $failed
