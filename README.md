# BucketList – DevOps Project

## 1. Project Overview

BucketList is a Flask web application connected to a MySQL database.

The project uses Docker to containerize the application and database, Kubernetes to deploy and manage the containers, GitLab CI/CD to automate validation, building, and publishing, and Argo CD to implement GitOps deployment.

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