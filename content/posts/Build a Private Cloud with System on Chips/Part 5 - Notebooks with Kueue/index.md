---
title: "Part 5 - Stack a Notebook Platform on the Private Cloud with JupyterHub, Kueue and Single Sign-On"
date: 2026-11-29
description: Build a personal private cloud with palm sized system on chips (SoCs)
draft: true
menu:
  sidebar:
    name: Part 5 - Notebooks with Kueue
    identifier: private-cloud-part5
    parent: private-cloud
    weight: 18
tags: ["Basic", "Multi-lingual"]
categories: ["Basic"]
---

<!-- EARLY DRAFT (2026-11-29): based on the running setup (JupyterHub 5.5.4, Kueue v0.21.0-rc.3). TODOs mark screenshots and results to add. -->

The first four parts built a foundation: compute spread across seven Raspberry Pis, distributed block, file and object storage, and a standards-based front door to the Internet with Envoy Gateway. In this part, we will stack a higher-value service on top of it: a notebook platform built on JupyterHub, where each notebook server gets its compute from a Kueue quota, its storage from a Longhorn volume, and its access through GitHub single sign-on.

I use it to run the Manim notebooks behind my linear algebra posts, which need Manim, LaTeX and ffmpeg. The service is private to me, but it is designed the way you would run one for a team: a quota for each user, a shared pool for bursts, and sign-in through a central identity provider.

### What we are building

* **[JupyterHub](https://jupyter.org/hub)** starts a JupyterLab server per user, as a pod in the cluster, with the Manim image and the blog notebooks.
* **[Kueue](https://kueue.sigs.k8s.io/)** is the elastic compute layer: it decides when a server may start, from a guaranteed quota per user and a shared pool that absorbs bursts.
* **[Dex](https://dexidp.io/)** handles sign-in with GitHub, for the notebooks and for every admin console, with one sign-in.
* **Longhorn** from Part 2 gives each user a 5 GiB home volume that survives restarts.
* **[nbviewer](https://github.com/jupyter/nbviewer)** publishes read-only copies of the same notebooks at [nbviewer.pradeepr.cloud](https://nbviewer.pradeepr.cloud), for anyone, with no sign-in and no kernel.

Everything this part adds is in colour with a green outline. The front door from Part 4 and its other sites are greyed out: they don't change.

![Solution architecture: notebooks with Kueue](/images/content/solution_arch_notebooks.gif)

### Kueue primer

Kueue is a Kubernetes-native job queueing system. Its central object is a **ClusterQueue**, a pool of quota, and users submit work through a **LocalQueue** in their namespace. ClusterQueues can join a **Cohort** and lend each other unused quota. When a pod arrives, Kueue holds it back with a scheduling gate until its queue has room, then admits it and lets the scheduler place it. Think of it as a reservation desk in front of the cluster: nothing starts until there is a table for it.

My design gives every user their own pair of queues:

| Object | Quota |
|---|---|
| Cohort `jupyterhub` | A shared pool of 4 CPU and 8 GiB that anyone can borrow from |
| ClusterQueue `jhub-user-<user>` | 1 CPU and 2 GiB of the user's own, never lent to others (`lendingLimit: 0`) |
| LocalQueue `user-<user>` | Points at the user's ClusterQueue |

Preemption is off, so a running notebook is never evicted to make room for someone else. Borrowed capacity comes back when a server stops, and an idle culler stops servers after an hour without activity.

### Step 1: Install Kueue with only the pod integration

JupyterHub's KubeSpawner creates plain pods, so Kueue needs only its `pod` integration. Its pod webhook runs with `failurePolicy: Fail`, so I limit it to namespaces labelled `kueue-managed=true`: pod creation everywhere else in the cluster never depends on Kueue being up.

```
managerConfig:
  mode: structured
  structuredOverrides:
    managedJobsNamespaceSelector:
      matchLabels:
        kueue-managed: "true"
    integrations:
      frameworks:
        - "pod"
```

```
$ helm upgrade --install kueue ./kueue-0.21.0-rc.3.tgz -n kueue-system --create-namespace -f kueue-values.yaml --wait
```
<!-- TODO: switch to the 0.21.0 release (registry.k8s.io) before publishing; the RC images live on the staging registry -->

### Step 2: Namespaces, the cohort and the shared pool

The hub runs in `jupyterhub`, the users' servers in `jupyter-users`, the only namespace Kueue manages:

```
$ cat <<EOF | kubectl apply -f -
apiVersion: v1
kind: Namespace
metadata:
  name: jupyter-users
  labels:
    kueue-managed: "true"
---
apiVersion: kueue.x-k8s.io/v1beta2
kind: ResourceFlavor
metadata:
  name: default-flavor
---
apiVersion: kueue.x-k8s.io/v1beta2
kind: Cohort
metadata:
  name: jupyterhub
spec:
  resourceGroups:
  - coveredResources: ["cpu", "memory"]
    flavors:
    - name: default-flavor
      resources:
      - {name: cpu, nominalQuota: "4"}
      - {name: memory, nominalQuota: 8Gi}
EOF
```

### Step 3: Create every user's queues automatically

In a team setup, nobody wants to create queues by hand for every new user, so a small service inside the hub, `kueue-sync`, lists the hub's users every 15 seconds, creates a ClusterQueue and LocalQueue for anyone who has none, and removes them when a user is deleted. Two JupyterHub hooks make sure the queues exist at the moments that matter, and the spawner labels each server pod with its queue:

```
async def kueue_pre_spawn_hook(spawner):
    names = await kueue_queues.ensure(spawner.user.name)
    spawner.extra_labels = {**spawner.extra_labels,
                            "kueue.x-k8s.io/queue-name": names["local_queue"]}
c.KubeSpawner.pre_spawn_hook = kueue_pre_spawn_hook
```
<!-- TODO: link the full kueue_queues.py / kueue_sync.py (repo) and show the username-to-queue-name rule -->

### Step 4: Install JupyterHub

The single-user servers use the `manimcommunity/manim` image, a 5 GiB Longhorn volume per user, and two sizes on the spawn page:

| Size | Requests | Limits | Admitted from |
|---|---|---|---|
| Standard | 1 CPU, 2 GiB | 2 CPU, 4 GiB | the user's own quota |
| Large | 2 CPU, 4 GiB | 4 CPU, 6 GiB | own quota plus 1 CPU and 2 GiB borrowed from the pool |

Kueue charges the requests, the guarantees, so the limits can be larger.

```
singleuser:
  image: {name: manimcommunity/manim, tag: v0.19.1}
  defaultUrl: /lab/tree/blog-notebooks
  storage:
    type: dynamic
    capacity: 5Gi
    homeMountPath: /manim
    dynamic: {storageClass: longhorn}
  cpu: {guarantee: 1, limit: 2}
  memory: {guarantee: 2G, limit: 4G}
```

```
$ helm upgrade --install jupyterhub ./jupyterhub-4.4.4.tgz -n jupyterhub -f jupyterhub-values.yaml --wait
```

The blog notebooks live in a `notebooks/` folder of the site's GitHub repository, their single source of truth. Each server's start script copies any notebook it doesn't have yet into `~/blog-notebooks`, so users work on their own copies, and a new notebook shows up on the next start without a redeploy.

### Step 5: Watch Kueue admit a server

Press **Start** and follow the pod:

```
$ kubectl -n jupyter-users get pods,workloads
```

The pod is created `SchedulingGated`, Kueue creates a Workload for it in the user's LocalQueue, and as soon as the ClusterQueue has room, Kueue admits it and removes the gate. A Large server shows the cohort at work: it is admitted with 1 CPU and 2 GiB borrowed from the shared pool.
<!-- TODO: screenshot of KueueViz showing the borrowed quota; time from Start to ready -->

### Step 6: Sign in with GitHub through Dex

GitHub sign-in means no passwords on the cluster and GitHub's two-factor authentication for free. JupyterHub could talk to GitHub directly, but a GitHub OAuth App accepts only one callback URL, and I want the same sign-in for my admin consoles too. So **Dex**, an OpenID Connect identity broker, sits in between: it is GitHub's only client, and every site on the cluster is a client of Dex with its own exact callback.

![Single sign-on with GitHub through Dex](/images/content/sso_flow.gif)

There are two kinds of clients. JupyterHub signs users in itself, with the **GenericOAuthenticator** pointed at Dex: your GitHub login becomes your hub username, and only GitHub accounts on the hub's allow list get a server. On my cluster, that's just me. The admin consoles from Part 4 don't know about sign-in at all, so Envoy asks **oauth2-proxy** about every request, and oauth2-proxy signs you in through the same Dex and sets a cookie for the whole domain. One GitHub sign-in opens every gated site.

```
issuer: https://auth.pradeepr.cloud/dex
connectors:
  - type: github
    id: github
    config:
      redirectURI: https://auth.pradeepr.cloud/dex/callback
staticClients:
  - {id: jupyterhub,   redirectURIs: [https://notebooks.pradeepr.cloud/hub/oauth_callback]}
  - {id: oauth2-proxy, redirectURIs: [https://auth.pradeepr.cloud/oauth2/callback]}
```
<!-- TODO: the JupyterHub GenericOAuthenticator snippet (allowed_users, admin_users) -->

### Step 7: Watch the queues with KueueViz

KueueViz is Kueue's web dashboard: ClusterQueues, cohorts and workloads, updated live over websockets. It is part of the Kueue chart (`enableKueueViz: true`), and it sits behind the same GitHub sign-in with an Envoy Gateway SecurityPolicy, as in Part 4.
<!-- TODO: screenshot -->

### Step 8: Share read-only notebooks with nbviewer

JupyterHub is for me. Visitors of the blog only need to read the notebooks, and [nbviewer](https://github.com/jupyter/nbviewer), the Jupyter project's notebook renderer, does exactly that: it turns a notebook into a static web page with its code, text, math and saved outputs. There is no kernel behind the page, so there is nothing a visitor can run.

Out of the box, nbviewer renders any notebook you give it a link to, on GitHub, in a gist or anywhere on the web. On a public hostname, that makes it an open proxy: anyone could make the cluster fetch whatever they like. Mine serves one folder and nothing else:

```
c.NBViewer.providers = []            # no URL, GitHub or gist fetching
c.NBViewer.provider_rewrites = []
c.NBViewer.localfiles = "/notebooks"
```

A small sidecar copies the same GitHub folder into `/notebooks` every 10 minutes, so pushing a notebook publishes it. The HTTPRoute is the second lock. It routes only the read-only paths, and everything else, including the front page's "paste a URL" form, gets a 404 from Envoy before it reaches nbviewer. Unlike the admin consoles, this route has no SecurityPolicy: it is meant to be public.

```
rules:
- matches:
  - path: {type: Exact, value: /}
  filters:
  - type: RequestRedirect
    requestRedirect:
      path: {type: ReplaceFullPath, replaceFullPath: /localfile/}
      statusCode: 302
- matches:
  - path: {type: PathPrefix, value: /localfile}
  - path: {type: PathPrefix, value: /static}
  backendRefs:
  - {name: nbviewer, port: 8080}
```

The notebooks are saved with their outputs, with one exception: the Manim videos are too big to embed (a single notebook would pass GitHub's 100 MB file limit), so each video output is a player for the 1080p render already published with its post.
<!-- TODO: screenshot of a notebook on nbviewer.pradeepr.cloud -->

### Lessons from the Pis
<!-- TODO: pick the best 3-4: RC images not on registry.k8s.io; managed services get a filtered environment (pass KUBERNETES_SERVICE_HOST/PORT); first start installs jupyterhub into ~/.local (http_timeout 300); servers in another namespace need hub_connect_url; the ~1 GB Manim image takes minutes to pull on a Pi; the official nbviewer image is amd64-only (last built 2022) and PyPI's nbviewer is from 2017, so an init container builds it from source on the Pi, and its setup.py only packages the CSS and JS on a second run -->

Congratulations! If you have followed along, your private cloud now runs a notebook platform on its own elastic compute, persistent storage and single sign-on, with read-only copies for everyone else: the same building blocks you would use to offer it to a team. Keep watching this space!
