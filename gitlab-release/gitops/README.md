# GitOps cluster and demo

- [Application and release pipeline repository](https://gitlab.com/personal-lab-group7375150/flaskapp-k8s-lab)
- [GitOps manifests and live demo repository](https://gitlab.com/personal-lab-group7375150/flaskapp-k8s-gitops)
- [Release MR !2, opened automatically by deploy-gitops](https://gitlab.com/personal-lab-group7375150/flaskapp-k8s-gitops/-/merge_requests/2)

Keep the two charts at the GitOps repository root. Argo CD watches `flaskapp` and `mysql` independently, both in `flaskapp-lab`. Auto-sync and self-heal are enabled. Auto-prune is disabled to avoid automatic cleanup of resources removed from Git. The optional `monitoring` chart is a third Application, described in [Monitoring and alerts](#monitoring-and-alerts-bonus).

## GitLab-hosted two-node demo

After merging the release MR, start the manual `live-demo` job on the protected GitOps default branch. It uses k3d to start one K3s server and one K3s agent in an isolated Linux runner job. It verifies the checked-out release revision through Argo CD, exercises the service, ingress, network policy, self-heal, MySQL persistence, the NodePort and the Flask `/metrics` endpoint, and produces a WebM browser recording and a cluster transcript in the job artifacts. The runner removes the cluster when the job ends.

Create a read-only `read_registry` deploy token in the application project and store its username and token in the GitOps project as protected `REGISTRY_PULL_USER` and masked, protected `REGISTRY_PULL_PASSWORD`. Argo CD uses the job's short-lived GitLab token to read its own repository. The application publish job can use GitLab's built-in registry credentials.

## Bootstrap

1. On a clean Linux control-plane host, install K3s with Traefik disabled. On a second Linux host, use the same K3s release and join as an agent. Use a private network where the agent can reach the server on TCP 6443 and both nodes can exchange Flannel VXLAN traffic. Keep the join token in a protected file on each host. [K3s quick start](https://docs.k3s.io/quick-start) and [network requirements](https://docs.k3s.io/installation/requirements).

   ```bash
   # Server
   curl -fsSL https://get.k3s.io | sh -s - server --disable=traefik
   # Agent, after transferring the server's node-token into this root-only file
   curl -fsSL https://get.k3s.io | K3S_URL=https://CONTROL_PLANE_IP:6443 \
     K3S_TOKEN_FILE=/root/k3s-node-token sh -
   # On the server
   sudo k3s kubectl get nodes -o wide
   ```

2. Using a secured kubeconfig for this cluster, install Argo CD and ingress-nginx. Choose an Argo CD release and an ingress-nginx chart compatible with the Kubernetes version. ingress-nginx is retired upstream, so keep this assignment deployment on an isolated lab network. [Argo CD installation](https://argo-cd.readthedocs.io/en/stable/getting_started/) and [ingress-nginx retirement](https://kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/).

   ```bash
   kubectl create namespace argocd
   kubectl create namespace flaskapp-lab
   : "${ARGO_RELEASE:?Set the Argo CD release tag first}"
   kubectl apply -n argocd -f "https://raw.githubusercontent.com/argoproj/argo-cd/$ARGO_RELEASE/manifests/install.yaml"
   helm repo add ingress-nginx https://kubernetes.github.io/ingress-nginx
   helm repo update
   : "${NGINX_CHART_VERSION:?Set the ingress-nginx chart version first}"
   helm upgrade --install ingress-nginx ingress-nginx/ingress-nginx \
     --version "$NGINX_CHART_VERSION" --namespace ingress-nginx --create-namespace --wait
   kubectl -n argocd get pods
   kubectl -n ingress-nginx get pods,svc
   ```

3. Create the application Secrets before registering the Applications. The following Bash example uses a temporary directory with restricted permissions. Run it with shell tracing off. Use a read-only registry token. The Secret for Argo's GitOps repository uses separate read-only Git credentials.

   ```bash
   set +x
   umask 077
   secret_dir=$(mktemp -d)
   trap 'rm -rf -- "$secret_dir"' EXIT
   openssl rand -hex 32 | tr -d '\n' > "$secret_dir/root"
   openssl rand -hex 32 | tr -d '\n' > "$secret_dir/app"
   kubectl -n flaskapp-lab create secret generic mysql-secret \
     --from-file=MYSQL_ROOT_PASSWORD="$secret_dir/root" \
     --from-file=MYSQL_PASSWORD="$secret_dir/app"

   read -r -p 'Registry host: ' registry
   read -r -p 'Registry user: ' registry_user
   read -rs -p 'Registry read token: ' registry_token; printf '\n'
   printf '%s' "$registry_token" | docker --config "$secret_dir" login "$registry" \
     --username "$registry_user" --password-stdin
   unset registry_token
   kubectl -n flaskapp-lab create secret generic registry-pull \
     --type=kubernetes.io/dockerconfigjson \
     --from-file=.dockerconfigjson="$secret_dir/config.json"
   ```

   Run this first-time setup once. Preserve the MySQL Secret alongside the volume. MySQL's entrypoint applies initialization env vars and SQL only to a fresh data directory. Rotate credentials through MySQL and the Kubernetes Secret together.

4. Replace the placeholder `spec.source.repoURL` in both Application files with the GitOps HTTPS clone URL and commit the change in the GitOps repository. In Argo CD, connect the private repository with a read-only credential. Let the application pipeline publish and open its first MR, then merge the MR to replace both placeholder images.

   ```bash
   kubectl apply -f argocd/
   kubectl -n argocd get applications
   kubectl -n flaskapp-lab rollout status deployment/flaskapp --timeout=5m
   kubectl -n flaskapp-lab rollout status statefulset/mysql --timeout=5m
   ```

## Verify and record

1. Show the GitLab stages and the job output linking to the merged release MR. Show both Argo CD Applications as `Synced` and `Healthy` at the merged revision. Argo CD UI can be reached with `kubectl -n argocd port-forward svc/argocd-server 8443:443`.
2. Open `http://NODE_IP/flask` in the browser using a node reached by the K3s ServiceLB. For a local browser with no route to the nodes, run `kubectl -n ingress-nginx port-forward svc/ingress-nginx-controller 8080:80` and open `http://localhost:8080/flask`. Use a matching host if `ingress.host` is set. Write a uniquely titled wish and confirm it appears.
3. Show readiness, storage, and limits. Check Flask and MySQL logs for unexpected credential output privately before recording.

   ```bash
   kubectl get nodes
   kubectl get all -n flaskapp-lab
   kubectl -n flaskapp-lab get pvc,ingress,networkpolicy,limitrange
   kubectl -n flaskapp-lab logs -l app=flaskapp --tail=20
   kubectl -n flaskapp-lab logs mysql-0 --tail=20
   ```

4. Confirm the service allows the designated debug pod and that MySQL blocks the same pod. MySQL accepts only Flask pods, so `mysql-denied` must time out. The lab values enable the NodePort, which opens Flask's port 8000 to every source, so `flask-denied` only times out after `nodePort.enabled` is set to `false` in Git. A timeout is the expected outcome for a denied connection.

   ```bash
   kubectl -n flaskapp-lab run flask-check --rm -i --restart=Never \
     --image=busybox:1.37 --labels=role=lab-debug -- \
     wget -qO- -T 5 http://flask-service/healthz
   kubectl -n flaskapp-lab run flask-denied --rm -i --restart=Never \
     --image=busybox:1.37 -- wget -qO- -T 5 http://flask-service/healthz
   kubectl -n flaskapp-lab run mysql-denied --rm -i --restart=Never \
     --image=busybox:1.37 -- nc -w 5 db-service 3306
   ```

5. For self-heal, remove the live Ingress and show Argo CD recreates it. For persistence, replace the MySQL pod in the lab and reload the previously saved wish after readiness returns.

   ```bash
   kubectl -n flaskapp-lab delete ingress/flaskapp
   kubectl -n flaskapp-lab get ingress/flaskapp --watch
   # Stop the watch after the Ingress reappears.
   kubectl -n flaskapp-lab delete pod/mysql-0
   kubectl -n flaskapp-lab rollout status statefulset/mysql --timeout=5m
   kubectl -n flaskapp-lab rollout status deployment/flaskapp --timeout=5m
   kubectl -n flaskapp-lab get pvc
   ```

## Storage and NodePort options

- For a static lab PV, set `storage.static.enabled=true`, `storage.static.nodeName` to the node's `kubernetes.io/hostname` label, and `storage.storageClassName=manual` in the MySQL values. Use a fresh deployment when changing the storage backend.
- For dynamic NFS, install an NFS provisioner and configure a StorageClass for a reachable export. Set `storage.storageClassName` to that class and leave `storage.static.enabled=false`. Verify the new PVC is `Bound` and its PV's provisioner matches the class. Use a fresh lab or migrate and restore data before changing an existing claim.
- The NodePort bonus is on in the lab values (`nodePort.enabled: true`, port `30080`). NodePort traffic comes from outside the cluster, so the Flask NetworkPolicy then admits any source on port 8000. Flask is already public through the Ingress, and MySQL stays limited to Flask pods. After Argo sync, run `curl -i http://NODE_IP:30080/flask` from a client outside the cluster. The live demo runs the same check against the k3d agent. Set `nodePort.enabled: false` in Git to close the NodePort and restore the Flask denied-connectivity test.

## Monitoring and alerts (bonus)

The design and its limits are in [the monitoring architecture](docs/monitoring-architecture.md). Flask serves Prometheus metrics on `/metrics`: request counts and latency by status code, summed across the Gunicorn workers. Probe requests are not counted. The `monitoring` chart adds:

- a `ServiceMonitor` that scrapes `flask-service` on `/metrics` every 30 seconds
- a `PrometheusRule` with two alerts:
  - `PodNotReady`: a Pending or Running pod in `flaskapp-lab` has not been ready for 2 minutes, from kube-state-metrics
  - `FlaskHighErrorRate`: more than 5% of Flask requests have returned 5xx for 2 minutes

The Flask NetworkPolicy admits Prometheus pods from the `monitoring` namespace, set by `metrics.prometheusNamespace` in the Flask values.

1. Install kube-prometheus-stack with the release name `monitoring`. Prometheus only selects ServiceMonitors and rules labelled `release: monitoring`, set by `prometheusRelease` in the monitoring values.

   ```bash
   helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
   helm repo update
   : "${KPS_CHART_VERSION:?Set the kube-prometheus-stack chart version first}"
   helm upgrade --install monitoring prometheus-community/kube-prometheus-stack \
     --version "$KPS_CHART_VERSION" --namespace monitoring --create-namespace --wait
   ```

2. Register the third Application. It is in `argocd/optional/`, so `kubectl apply -f argocd/` and the live demo skip it, because its resource kinds exist only after step 1. Replace its placeholder `spec.source.repoURL` as for the other two.

   ```bash
   kubectl apply -f argocd/optional/application-monitoring.yaml
   kubectl -n argocd get applications
   ```

3. Open Prometheus with `kubectl -n monitoring port-forward svc/monitoring-kube-prometheus-prometheus 9090` and browse to `http://localhost:9090`. Under Status > Targets, `serviceMonitor/flaskapp-lab/flaskapp/0` shows one UP target per Flask pod. Under Alerts, both rules are inactive. Run `sum by (status) (rate(flask_http_request_total[5m]))` while using the app.

4. Trigger each alert, then undo the fault. Each alert goes Pending, then Firing after its 2-minute `for:` window plus a scrape.

   ```bash
   # FlaskHighErrorRate: read-only MySQL makes writes return 503 while reads and readiness still work.
   kubectl -n flaskapp-lab exec mysql-0 -- sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -uroot -e "SET GLOBAL read_only = ON"'
   for i in $(seq 1 80); do
     curl -s -o /dev/null -w '%{http_code} ' -d title=alert-test http://NODE_IP:30080/flask
     sleep 3
   done
   kubectl -n flaskapp-lab exec mysql-0 -- sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -uroot -e "SET GLOBAL read_only = OFF"'

   # PodNotReady: an image that does not exist keeps the pod Pending.
   kubectl -n flaskapp-lab run broken --image=busybox:does-not-exist
   # Check Alerts after about 3 minutes, then remove the pod.
   kubectl -n flaskapp-lab delete pod broken
   ```

   Stopping MySQL does not trigger `FlaskHighErrorRate`. Flask readiness checks the database, so both Flask pods leave the Service and stop receiving requests, and `PodNotReady` fires instead.
