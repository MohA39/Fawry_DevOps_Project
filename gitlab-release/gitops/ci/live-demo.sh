#!/usr/bin/env bash
set -euo pipefail

: "${REGISTRY_PULL_USER:?Set the read_registry deploy-token username from the app project}"
: "${REGISTRY_PULL_PASSWORD:?Set its token in a masked, protected variable}"
grep -Eq 'digest: .*sha256:[0-9a-f]{64}' flaskapp/values/lab-values.yaml
grep -Eq 'digest: .*sha256:[0-9a-f]{64}' mysql/values/lab-values.yaml

tools_dir=$(mktemp -d)
trap 'rm -rf -- "$tools_dir"' EXIT
export PATH="$tools_dir:$PATH"
export KUBECONFIG="$tools_dir/kubeconfig"
install_binary() {
  curl -fsSL --retry 3 "$2" -o "$tools_dir/$1"
  chmod +x "$tools_dir/$1"
}
install_binary k3d https://github.com/k3d-io/k3d/releases/download/v5.8.3/k3d-linux-amd64
install_binary kubectl https://dl.k8s.io/release/v1.34.5/bin/linux/amd64/kubectl
curl -fsSL --retry 3 https://get.helm.sh/helm-v3.17.3-linux-amd64.tar.gz |
  tar -xz -C "$tools_dir" --strip-components=1 linux-amd64/helm

k3d cluster create fawry --servers 1 --agents 1 --image rancher/k3s:v1.34.5-k3s1 \
  --api-port 0.0.0.0:6550 --k3s-arg '--tls-san=docker@server:0' \
  --k3s-arg '--disable=traefik@server:0' --port '30080:30080@agent:0' --timeout 180s
kubectl config set-cluster k3d-fawry --server=https://docker:6550
kubectl wait --for=condition=Ready nodes --all --timeout=180s
test "$(kubectl get nodes -o name | wc -l)" -eq 2
kubectl get nodes -o wide

kubectl create namespace argocd
kubectl create namespace flaskapp-lab
kubectl apply --server-side --force-conflicts -n argocd \
  -f https://raw.githubusercontent.com/argoproj/argo-cd/v3.5.4/manifests/install.yaml
helm upgrade --install ingress-nginx ingress-nginx \
  --repo https://kubernetes.github.io/ingress-nginx --version 4.15.1 \
  --namespace ingress-nginx --create-namespace --wait --timeout 5m

repo_url="$CI_PROJECT_URL.git"
kubectl -n argocd create secret generic gitops-repo \
  --from-literal=type=git --from-literal=url="$repo_url" \
  --from-literal=username=gitlab-ci-token --from-literal=password="$CI_JOB_TOKEN"
kubectl -n argocd label secret gitops-repo argocd.argoproj.io/secret-type=repository
kubectl -n flaskapp-lab create secret generic mysql-secret \
  --from-literal=MYSQL_ROOT_PASSWORD="$(openssl rand -hex 32)" \
  --from-literal=MYSQL_PASSWORD="$(openssl rand -hex 32)"
registry_host=$(awk '/^  repository: / {split($2, path, "/"); print path[1]; exit}' flaskapp/values/lab-values.yaml)
kubectl -n flaskapp-lab create secret docker-registry registry-pull \
  --docker-server="$registry_host" --docker-username="$REGISTRY_PULL_USER" \
  --docker-password="$REGISTRY_PULL_PASSWORD"

for application in argocd/application-*.yaml; do
  sed "s|https://gitlab.example.invalid/lab/flaskapp-k8s-gitops.git|$repo_url|g" "$application" |
    kubectl apply -f -
done
apps=(application/flaskapp-lab application/mysql-lab)
kubectl -n argocd wait --for="jsonpath={.status.sync.revision}=$CI_COMMIT_SHA" "${apps[@]}" --timeout=420s
kubectl -n argocd wait --for='jsonpath={.status.sync.status}=Synced' "${apps[@]}" --timeout=180s
kubectl -n argocd wait --for='jsonpath={.status.health.status}=Healthy' "${apps[@]}" --timeout=180s
kubectl -n argocd get applications
kubectl -n ingress-nginx get pods
kubectl get all -n flaskapp-lab
kubectl -n flaskapp-lab get ingress,limitrange,networkpolicy,pvc
kubectl -n flaskapp-lab wait --for='jsonpath={.status.phase}=Bound' pvc/mysql-data-mysql-0 --timeout=60s
kubectl -n flaskapp-lab exec mysql-0 -- sh -ec '
  export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"
  mysql -uroot --batch --skip-column-names BucketList -e "SHOW TABLES; SELECT ROUTINE_NAME FROM information_schema.ROUTINES WHERE ROUTINE_SCHEMA = DATABASE() AND ROUTINE_TYPE = \"PROCEDURE\";" |
  sort
' > "$tools_dir/mysql-schema.txt"
for name in tbl_user tbl_wish sp_addWish sp_createUser sp_GetWishByUser sp_validateLogin; do
  grep -Fxq "$name" "$tools_dir/mysql-schema.txt"
done
echo 'Verified both MySQL tables and all four stored procedures.'

kubectl -n ingress-nginx port-forward svc/ingress-nginx-controller 8080:80 > /dev/null 2>&1 &
kubectl -n argocd rollout status deployment/argocd-server --timeout=180s
kubectl -n argocd port-forward svc/argocd-server 8443:443 > /dev/null 2>&1 &
for attempt in {1..45}; do
  if curl -fsS --max-time 5 http://localhost:8080/flask > /dev/null &&
     curl -kfsS --max-time 5 https://localhost:8443/healthz > /dev/null; then break; fi
  sleep 2
done
node ci/record-demo.cjs
before=$(kubectl -n flaskapp-lab get ingress flaskapp -o jsonpath='{.metadata.uid}')
kubectl -n flaskapp-lab delete ingress flaskapp
for attempt in {1..75}; do
  after=$(kubectl -n flaskapp-lab get ingress flaskapp --ignore-not-found -o jsonpath='{.metadata.uid}')
  if [[ -n "$after" && "$after" != "$before" ]]; then break; fi
  sleep 2
done
[[ -n "$after" && "$after" != "$before" ]]
echo 'Argo CD recreated the Ingress after deletion.'
kubectl -n flaskapp-lab logs -l app=flaskapp --tail=-1 > "$tools_dir/workload-logs.txt"
kubectl -n flaskapp-lab logs mysql-0 >> "$tools_dir/workload-logs.txt"
for key in MYSQL_ROOT_PASSWORD MYSQL_PASSWORD; do
  value=$(kubectl -n flaskapp-lab get secret mysql-secret -o "jsonpath={.data.$key}" | base64 -d)
  if [[ -z "$value" ]] || grep -Fq -- "$value" "$tools_dir/workload-logs.txt"; then
    echo "Secret check failed for $key" >&2
    exit 1
  fi
done
echo 'Checked workload logs for both MySQL passwords. Neither value appeared.'
kubectl get all -n flaskapp-lab

kubectl -n flaskapp-lab get endpointslice -l kubernetes.io/service-name=flask-service -o wide
flask_image=$(kubectl -n flaskapp-lab get deployment flaskapp -o jsonpath='{.spec.template.spec.containers[0].image}')
mysql_ip=$(kubectl -n flaskapp-lab get pod mysql-0 -o jsonpath='{.status.podIP}')
kubectl -n flaskapp-lab exec deployment/flaskapp -- python -c '
from socket import create_connection
from sys import argv
with create_connection((argv[1], 3306), timeout=5):
    print("Flask pod reached the MySQL endpoint on TCP 3306")
' "$mysql_ip"
kubectl -n flaskapp-lab run network-check --image="$flask_image" --image-pull-policy=IfNotPresent \
  --overrides='{"spec":{"imagePullSecrets":[{"name":"registry-pull"}]}}' \
  --restart=Never --labels=role=lab-debug --command -- python -u -c '
from socket import create_connection
from sys import argv
from time import sleep
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener

http = build_opener(ProxyHandler({}))
for attempt in range(10):
    try:
        with http.open("http://flask-service.flaskapp-lab.svc.cluster.local/healthz", timeout=5) as response:
            print("Flask returned", response.read().decode())
        break
    except URLError as error:
        print("Flask service attempt", attempt + 1, error)
        sleep(3)
else:
    raise SystemExit("Flask service never responded from the debug pod")

try:
    with create_connection((argv[1], 3306), timeout=5):
        raise SystemExit("MySQL unexpectedly reachable from the debug pod")
except (TimeoutError, ConnectionRefusedError) as error:
    print("NetworkPolicy denied the debug pod access to the same MySQL endpoint:", type(error).__name__)
' "$mysql_ip"
for attempt in {1..45}; do
  phase=$(kubectl -n flaskapp-lab get pod/network-check -o jsonpath='{.status.phase}')
  if [[ "$phase" == Succeeded || "$phase" == Failed ]]; then break; fi
  sleep 2
done
kubectl -n flaskapp-lab logs pod/network-check
[[ "$phase" == Succeeded ]]

# NodePort bonus: k3d publishes the agent node's port 30080 on the Docker service host.
for attempt in {1..15}; do
  if curl -fsS --max-time 5 -o /dev/null http://docker:30080/flask; then break; fi
  sleep 2
done
curl -fsS --max-time 5 -o /dev/null -w 'NodePort 30080 on the k3d agent returned HTTP %{http_code}\n' \
  http://docker:30080/flask

kubectl -n flaskapp-lab exec deployment/flaskapp -- python -c '
from urllib.request import urlopen
urlopen("http://localhost:8000/flask", timeout=5).read()
body = urlopen("http://localhost:8000/metrics", timeout=5).read().decode()
assert "flask_http_request_total{method=\"GET\",status=\"200\"}" in body, body
print("Flask exposes request counters on /metrics for Prometheus")
'
