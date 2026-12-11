# GitOps cluster and demo

- [Application and release pipeline repository](https://gitlab.com/personal-lab-group7375150/flaskapp-k8s-lab)
- [GitOps manifests and live demo repository](https://gitlab.com/personal-lab-group7375150/flaskapp-k8s-gitops)
- [Release MR !2, opened automatically by deploy-gitops](https://gitlab.com/personal-lab-group7375150/flaskapp-k8s-gitops/-/merge_requests/2)

Keep the two charts at the GitOps repository root. Argo CD watches `flaskapp` and `mysql` independently, both in `flaskapp-lab`. Auto-sync and self-heal are enabled. Auto-prune is disabled to avoid automatic cleanup of resources removed from Git.

## GitLab-hosted two-node demo

After merging the release MR, start the manual `live-demo` job on the protected GitOps default branch. It uses k3d to start one K3s server and one K3s agent in an isolated Linux runner job. It verifies the checked-out release revision through Argo CD, exercises the service, ingress, network policy, self-heal and MySQL persistence, and produces a WebM browser recording and a cluster transcript in the job artifacts. The runner removes the cluster when the job ends.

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

4. Confirm the service allows the designated debug pod and that MySQL blocks the same pod. Repeat the Flask test without the debug label to verify that it also blocks unwanted traffic. A timeout is the expected outcome for a denied connection.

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
- For the NodePort bonus, enable `nodePort.enabled` in the Flask values in Git. The chart adds an ingress policy rule for external traffic to port 8000 in that profile. After Argo sync, run `curl http://NODE_IP:30080/flask` from a client outside the cluster. Use the default profile for the Flask denied-connectivity test.
