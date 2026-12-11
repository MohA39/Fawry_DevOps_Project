# Verified GitLab release lab

This directory contains the standalone Flask/MySQL release demonstrated in the two-node K3s run. Use the two subdirectories as separate repository roots.

| Directory | Contents |
| --- | --- |
| [app](app/) | Flask and MySQL images, unit tests, GitLab release pipeline, and automated GitOps merge-request job |
| [gitops](gitops/) | Helm charts, Argo CD Applications, and the hosted K3s demo with evidence recording |

The [app README](app/README.md) documents CI variables and publishing. The [GitOps README](gitops/README.md) documents cluster setup and the live checks. The [release pipeline](https://gitlab.com/personal-lab-group7375150/flaskapp-k8s-lab/-/pipelines/3166598483) automatically opened [MR !2](https://gitlab.com/personal-lab-group7375150/flaskapp-k8s-gitops/-/merge_requests/2). The [hosted demo](https://gitlab.com/personal-lab-group7375150/flaskapp-k8s-gitops/-/jobs/18736841290) verified Argo CD sync, ingress, network policy, and MySQL persistence.

In a clone of this GitHub repository, export each directory with git subtree split. See the app README for the two commands and the required CI variables.
