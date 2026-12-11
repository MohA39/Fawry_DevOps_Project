# Flask Bucket List on Kubernetes

The Flask app serves a shared Bucket List at `/flask`. It uses the MySQL stored procedures from the [MySQL starter branch](https://github.com/MohA39/Fawry_DevOps_Project/tree/mysql-part). GitLab builds and publishes both images, then opens an MR against the separate GitOps repository. Argo CD deploys the merged changes. Flask also serves Prometheus request metrics on `/metrics`. The [GitOps README](../gitops/README.md#monitoring-and-alerts-bonus) covers scraping and alerts.

## Repository setup

The submitted repositories are [flaskapp-k8s-lab](https://gitlab.com/personal-lab-group7375150/flaskapp-k8s-lab) and [flaskapp-k8s-gitops](https://gitlab.com/personal-lab-group7375150/flaskapp-k8s-gitops).

The [passing release pipeline](https://gitlab.com/personal-lab-group7375150/flaskapp-k8s-lab/-/pipelines/3166598483) published both images. Its [deploy-gitops job](https://gitlab.com/personal-lab-group7375150/flaskapp-k8s-lab/-/jobs/18736527368) opened [GitOps MR !2](https://gitlab.com/personal-lab-group7375150/flaskapp-k8s-gitops/-/merge_requests/2), which pins both image digests.

### Reproduce in a new GitLab namespace

- **Application repository:** create a private GitLab project named `flaskapp-k8s-lab` and push this checkout to its default branch.
- **GitOps repository:** create an empty GitLab project named `flaskapp-k8s-gitops`. Export the committed `gitops/` directory as shown below. Its [README](../gitops/README.md) covers the cluster and demo.

Create both projects first. Replace the example GitLab paths and set both projects' default branches to `main`. Seed the GitOps project before starting the application release pipeline.

```bash
git subtree split --prefix=gitlab-release/gitops -b gitops-bootstrap
git remote add gitops https://gitlab.com/YOUR_GROUP/flaskapp-k8s-gitops.git
git remote add gitlab https://gitlab.com/YOUR_GROUP/flaskapp-k8s-lab.git
git push gitops gitops-bootstrap:main
# Configure CI variables and runner before the application push.
git subtree split --prefix=gitlab-release/app -b app-bootstrap
git push gitlab app-bootstrap:main
```

Protect the default branches. The application pipeline runs validation on MRs and releases only from the protected application default branch. Use a Docker executor runner configured for privileged Docker-in-Docker with the shared `/certs/client` volume described in [GitLab's TLS Docker-in-Docker setup](https://docs.gitlab.com/ci/docker/docker_in_docker/). The build job passes an image archive to publish. A runner or GitLab artifact size limit must accommodate both compressed images.

## GitLab CI/CD variables

| Variable | Value |
| --- | --- |
| `IMAGE_REGISTRY` | Image path prefix without a scheme or trailing slash, such as `registry.gitlab.com/group/flaskapp-k8s-lab`. Defaults to `CI_REGISTRY_IMAGE`. |
| `REGISTRY_USER`, `REGISTRY_PASSWORD` | Publisher credentials with registry pull and push access. Store the password as masked and protected. |
| `FLASK_IMAGE_NAME`, `MYSQL_IMAGE_NAME` | Optional image path suffixes. Defaults are `flaskapp` and `flask-mysql`. |
| `GITOPS_REPO_URL` | Credential-free HTTPS Git clone URL on the same GitLab instance as the application project. |
| `GITOPS_PROJECT_ID` | Numeric GitOps project ID. |
| `GITOPS_TOKEN` | Masked and protected token with `write_repository` and `api` scopes and permission to push an MR branch and open an MR. |
| `GITOPS_VALUES_FILE` | Path relative to each chart. Default is `values/lab-values.yaml`. |
| `GITOPS_TARGET_BRANCH` | Target GitOps branch, default `main`. Keep both Argo Applications' `targetRevision` in sync with this setting. |

Use a private registry repository and enable an [immutable-tag rule](https://docs.gitlab.com/user/packages/container_registry/immutable_container_tags/) matching `^sha-[0-9a-f]{40}$` where the registry supports it. Both images use the input commit's full SHA. The MR also pins each image by registry digest, so the deployed image stays fixed even on a registry without immutable-tag rules.

On a successful pipeline, open the URL printed by `deploy-gitops`. Review the two image references and merge the MR. After sync, confirm the running workloads use the same release tag.

## Local checks

```bash
python -m pip install -r flaskapp/requirements.txt pytest
python -m pytest flaskapp
hadolint flaskapp/Dockerfile database/Dockerfile
helm lint gitops/flaskapp -f gitops/flaskapp/values/lab-values.yaml
helm lint gitops/mysql -f gitops/mysql/values/lab-values.yaml
helm lint gitops/monitoring -f gitops/monitoring/values/lab-values.yaml
```

## Issues and fixes

- The starter SQL seeded a plaintext demo account. Removed the seed and kept the Bucket List tables and procedures. The application uses a dedicated MySQL user created by the upstream entrypoint.
- The starter probes passed a password as a command argument. MySQL now uses TCP probes, and Flask readiness checks the schema through a DB connection. Flask logs a generic database error.
- The starter hostPath volume could be mounted against different local disks after rescheduling. The default uses K3s `local-path`. The optional static volume binds to an explicitly named node.
- Each Flask pod runs two Gunicorn workers, so a plain metrics registry would report whichever worker answered the scrape. The image sets `PROMETHEUS_MULTIPROC_DIR`, and `gunicorn.conf.py` removes an exited worker's live gauges, so `/metrics` reports totals across both workers.
- The existing GitHub repository provides the starter history. A GitLab app project, GitOps project, registry, and runner are required for the supplied GitLab pipeline to open a live MR.
