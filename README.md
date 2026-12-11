# BucketList – DevOps Project

## 1. Project Overview

BucketList is a Flask web application connected to a MySQL database.

The project uses Docker to containerize the application and database, Kubernetes to deploy and manage the containers, GitLab CI/CD to automate validation, building, and publishing, and Argo CD to implement GitOps deployment.

### Verified GitLab release lab

The [GitLab release lab](gitlab-release/README.md) contains the independently deployable Flask/MySQL setup, automated GitOps merge request, and two-node K3s demonstration.

## 2. Project Structure

```text
.
├── flaskapp/
│   ├── app.py
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── static/
│   └── templates/
├── mysql/
│   ├── BucketList.sql
│   └── Dockerfile
├── k8s/
│   ├── flask-deployment.yaml
│   ├── flask-service.yaml
│   ├── mysql-deployment.yaml
│   ├── mysql-service.yaml
│   └── mysql-pvc.yaml
├── gitops/
│   ├── flask-deployment.yaml
│   ├── flask-service.yaml
│   ├── mysql-deployment.yaml
│   ├── mysql-service.yaml
│   └── mysql-pvc.yaml
├── argocd/
│   └── application.yaml
├── flaskapp-chart/          # helm chart: flask deployment, flask-service, ingress, nodeport
│   ├── Chart.yaml
│   ├── values/lab-values.yaml
│   └── templates/
├── monitoring/              # helm chart: ServiceMonitor + PrometheusRule (bonus)
│   ├── Chart.yaml
│   ├── values/lab-values.yaml
│   └── templates/
├── scripts/
│   └── check-secrets-in-logs.sh
├── .gitignore
└── .gitlab-ci.yml
```

## 3. Docker Images

The project uses two Docker images:

- Flask application: `rawanashraf/flaskapp`
- MySQL database: `rawanashraf/mysql-bucketlist`

Build the images locally:

```bash
docker build -t flaskapp:test ./flaskapp
docker build -t mysql-bucketlist:test ./mysql
```

The GitLab pipeline publishes images using the commit SHA as an immutable image tag.

## 4. Kubernetes Deployment

The application is deployed in the `bucketlist` namespace.

### Required Kubernetes Secrets

Create the database password secret:

```bash
kubectl create secret generic bucketlist-db-secret \
  --namespace bucketlist \
  --from-literal=mysql-root-password=<YOUR_DB_PASSWORD>
```

Create the Flask secret:

```bash
kubectl create secret generic bucketlist-flask-secret \
  --namespace bucketlist \
  --from-literal=flask-secret-key=<YOUR_FLASK_SECRET>
```

Create the Docker Hub registry secret for the private Flask image:

```bash
kubectl create secret docker-registry dockerhub-secret \
  --namespace bucketlist \
  --docker-server=https://index.docker.io/v1/ \
  --docker-username=<DOCKERHUB_USERNAME> \
  --docker-password=<DOCKERHUB_TOKEN>
```

Do not commit actual passwords or access tokens to the repository.

### Deploy Kubernetes Resources

```bash
kubectl apply -f k8s/
```

Check the deployments:

```bash
kubectl get deployments -n bucketlist
kubectl get pods -n bucketlist
kubectl get services -n bucketlist
```

### Access the Flask Application

The Flask Service uses ClusterIP. Access it locally using port forwarding:

```bash
kubectl port-forward svc/flask -n bucketlist 5002:5002
```

Open:

`http://localhost:5002`

## 5. GitLab CI/CD Pipeline

The `.gitlab-ci.yml` file defines four stages:

### Validate
- Checks Python syntax using `py_compile`.

### Build
- Builds the Flask Docker image.
- Builds the MySQL Docker image.

### Publish
- Authenticates with Docker Hub.
- Builds both images using `CI_COMMIT_SHA` tags.
- Pushes both images to Docker Hub.

### Deploy GitOps
- Creates a GitOps update branch.
- Updates the image tags in the GitOps deployment manifests.
- Pushes the update branch to GitLab.
- Creates a Merge Request targeting `part1`.

Docker-in-Docker requires a GitLab Runner configured to support privileged execution.

## 6. GitLab CI/CD Variables

Configure the following variables under GitLab Project → Settings → CI/CD → Variables:

| Variable | Purpose |
|---|---|
| `DOCKERHUB_USERNAME` | Docker Hub username |
| `DOCKERHUB_TOKEN` | Docker Hub access token with push permission |
| `GITLAB_TOKEN` | GitLab token with API and repository write permissions |

Store credentials as protected and masked variables where appropriate.

## 7. GitOps with Argo CD

Argo CD monitors the GitLab repository:

- Repository: `fawry-group6410349/fawry-devops-project`
- Branch: `part1`
- Manifest path: `gitops`
- Destination namespace: `bucketlist`

The Argo CD Application is defined in:

`argocd/application.yaml`

Apply it using:

```bash
kubectl apply -f argocd/application.yaml
```

Check the application:

```bash
kubectl get applications -n argocd
```

Argo CD uses automated synchronization, pruning, and self-healing to maintain the desired Kubernetes state.

## 8. Deployment Workflow

1. Changes are pushed to the `part1` branch.
2. GitLab CI/CD validates the Flask application.
3. Docker images are built.
4. Images are pushed to Docker Hub with immutable commit SHA tags.
5. The GitOps manifests are updated in a separate branch.
6. GitLab CI/CD creates a Merge Request targeting `part1`.
7. After the Merge Request is merged, Argo CD detects the updated manifests and synchronizes the Kubernetes deployment.

## 9. Services, Ingress & NodePort (Helm)

These are in the `flaskapp-chart/` chart. It is not called `flaskapp/` because that folder already has the app code, and Flask's `templates/` folder would clash with Helm's `templates/` folder.

| Resource | Name | Notes |
|---|---|---|
| Service (ClusterIP) | `flask-service` | port 5002, used inside the cluster and by the Ingress |
| Service (ClusterIP) | `db-service` | in the `mysql/` chart, Flask connects to it with `MYSQL_DATABASE_HOST=db-service` |
| Ingress | `flask-ingress` | host `flaskapp.local`, path `/flask` |
| Service (NodePort) | `flask-nodeport` | bonus, node port `30080` |

The Ingress does not rewrite the path. The app gets the request as `/flask/...` and strips the prefix itself (small `PrefixMiddleware` in `app.py`, prefix comes from the `URL_PREFIX` env var). Because of that the same Ingress works with ingress-nginx and with Traefik (k3s default), only `ingress.className` in the values file needs to change.

Tested on k3s v1.37 with both Traefik and ingress-nginx 1.15 (Helm 3.22): all the tests below passed on both, plus sign up, sign in and add wish from the browser through the Ingress.

### Secrets

The charts only reference secrets, the values are created by hand and are not in Git:

```bash
kubectl create namespace flaskapp-lab

kubectl create secret generic mysql-secret -n flaskapp-lab \
  --from-literal=MYSQL_ROOT_PASSWORD=<DB_PASSWORD>

kubectl create secret generic flask-secret -n flaskapp-lab \
  --from-literal=FLASK_SECRET_KEY=<FLASK_SECRET>
```

Both the MySQL StatefulSet and the Flask Deployment read the password with `secretKeyRef`, so it never shows up in the manifests. The Flask image is in a private repo, so also create `dockerhub-secret` in `flaskapp-lab` the same way as in section 4.

### Install (manual test before Argo CD)

```bash
helm install mysql-lab ./mysql -n flaskapp-lab -f mysql/values/lab-values.yaml \
  --set image.repository=<REGISTRY>/mysql-bucketlist --set image.tag=<TAG>

helm install flaskapp-lab ./flaskapp-chart -n flaskapp-lab -f flaskapp-chart/values/lab-values.yaml \
  --set image.repository=<REGISTRY>/flaskapp --set image.tag=<TAG> \
  --set imagePullSecretName=dockerhub-secret

kubectl get pods,svc,ingress -n flaskapp-lab
```

The Flask image has to be built from this version of `flaskapp/` (it needs the prefix middleware and `prometheus-flask-exporter`), an older image will open on `/flask` but the links will be broken.

### Test 1: flask-service from a debug pod

```bash
kubectl run debug -n flaskapp-lab --rm -it --restart=Never --image=curlimages/curl -- \
  curl -s -o /dev/null -w "%{http_code}\n" http://flask-service:5002/
```

Should print `200`. The full DNS name `flask-service.flaskapp-lab.svc.cluster.local` also works from other namespaces. If a NetworkPolicy only allows traffic from the ingress controller, the debug pod will time out, so test this before the policy or allow it.

### Test 2: Ingress on /flask

Add the node IP to the hosts file (`/etc/hosts` or `C:\Windows\System32\drivers\etc\hosts`):

```text
<NODE_IP>  flaskapp.local
```

Then open `http://flaskapp.local/flask` in the browser, sign up, sign in and add a wish to check the DB connection. If the ingress controller is exposed as a NodePort (normal for ingress-nginx on bare metal), add its port: `kubectl get svc -n ingress-nginx`.

Tip for a cluster running on your own machine: install with `--set ingress.host=flaskapp.localhost`. Browsers send any `*.localhost` name to 127.0.0.1, so there is no need to edit the hosts file.

From the terminal:

```bash
curl -i http://flaskapp.local/flask/
curl -i http://flaskapp.local/flask/static/js/signUp.js
```

### Test 3: secrets not in logs

```bash
./scripts/check-secrets-in-logs.sh flaskapp-lab
```

The script reads the real values from `mysql-secret` and `flask-secret` and greps every pod's logs for them, without printing them. Every pod should say `OK`. Things that keep them out of the logs:

- passwords come from `secretKeyRef`, never as plain `value:` in the YAML
- Flask runs without debug mode, so an error never shows the debugger page with tracebacks and local variables
- on DB errors the app logs the exception only, and PyMySQL's message just says `using password: YES`
- login and signup use POST, so the password is not in the URL or in the ingress access log

### Test 4 (bonus): NodePort

```bash
kubectl get svc flask-nodeport -n flaskapp-lab
curl -i http://<NODE_IP>:30080/
```

Should return the home page. The app also answers on `/` (without the prefix), which is what the probes, the debug pod and the NodePort use.

## 10. Monitoring and alerts (bonus)

The Flask app exposes Prometheus metrics on `/metrics` using `prometheus-flask-exporter` (request count and duration by status code). The `monitoring/` chart has:

- `ServiceMonitor` that scrapes `flask-service` on `/metrics` every 30s
- `PrometheusRule` with two alerts:
  - `PodNotReady`: a pod in `flaskapp-lab` is not ready for 2 minutes (uses kube-state-metrics)
  - `FlaskHighErrorRate`: more than 5% of Flask requests return 5xx for 2 minutes

Install kube-prometheus-stack first. The release name must be `monitoring` because Prometheus only picks up ServiceMonitors and rules with the label `release: <release name>` (it is `prometheusRelease` in the values file if you use another name).

```bash
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm install monitoring prometheus-community/kube-prometheus-stack -n monitoring --create-namespace

helm install flaskapp-monitoring ./monitoring -n flaskapp-lab -f monitoring/values/lab-values.yaml

kubectl -n monitoring port-forward svc/monitoring-kube-prometheus-prometheus 9090
```

In `http://localhost:9090`:

- Status > Targets: `serviceMonitor/flaskapp-lab/flask/0` should be UP
- Alerts: both rules listed as inactive
- query `flask_http_request_total` to see the numbers go up while using the app

Testing the alerts:

```bash
# FlaskHighErrorRate: stop MySQL so signups fail with 500
# (if Argo CD manages mysql-lab, turn off auto-sync first or self-heal scales it back up)
kubectl scale statefulset mysql -n flaskapp-lab --replicas=0
for i in $(seq 1 50); do
  curl -s -o /dev/null -w "%{http_code} " -X POST \
    -d "inputName=test&inputEmail=test@test.com&inputPassword=test" \
    http://flaskapp.local/flask/signUp
  sleep 3
done
kubectl scale statefulset mysql -n flaskapp-lab --replicas=1

# PodNotReady: a pod with an image that does not exist never becomes ready
kubectl run broken -n flaskapp-lab --image=busybox:does-not-exist
# wait ~2 minutes, check the Alerts page, then
kubectl delete pod broken -n flaskapp-lab
```

The alerts go Pending first and then Firing after the 2 minutes in `for:`. In our test it took about 3.5 minutes from breaking things to Firing (time to scrape the new numbers + the 2 minutes), and the error rate showed around 30% because the probe requests to `/` still return 200. Alertmanager is at `kubectl -n monitoring port-forward svc/monitoring-kube-prometheus-alertmanager 9093`.

## 11. Issues faced (part 3)

- Links broken under /flask: The templates had hard coded paths like `/showSignUp`, `/static/...` and `redirect('/userHome')`. Behind the Ingress the browser went to `/showSignUp`, which is not routed, so it got a 404. A rewrite annotation alone does not fix this because the HTML still points to the root. Fixed by using `url_for()` in the templates and redirects plus the `PrefixMiddleware`, so all links get `/flask` in front when the request comes through the Ingress. In `signUp.js` the AJAX URL was changed to the relative `signUp`.
- Chart folder name: The assignment uses `flaskapp/` for the Helm chart, but in this repo that folder is the app source, and Helm would try to render Flask's HTML templates. The chart is in `flaskapp-chart/` instead.
- node-exporter not starting: when testing on k3s running inside Docker Desktop, the node-exporter pod from kube-prometheus-stack failed with `path "/" is mounted on "/" but it is not a shared or slave mount`. This comes from running Kubernetes inside a container. It does not affect our alerts (they use kube-state-metrics and the Flask metrics).
