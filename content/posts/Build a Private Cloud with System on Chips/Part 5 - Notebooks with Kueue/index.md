---
title: "Part 5 - Stack a Notebook Platform on the Private Cloud with JupyterHub, Kueue and Single Sign-On"
date: 2026-11-29
description: "Run multi-user JupyterHub on a Raspberry Pi Kubernetes cloud, with a Kueue queue per user, GitHub single sign-on and a GPU node."
draft: false
menu:
  sidebar:
    name: Part 5 - Notebooks with Kueue
    identifier: private-cloud-part5
    parent: private-cloud
    weight: 18
tags: ["Kubernetes", "Raspberry Pi", "Private Cloud", "Homelab", "JupyterHub", "Kueue", "Single Sign-On", "GPU"]
categories: ["Private Cloud"]
images: ["hero.png"]
---

The first four parts built a foundation: compute spread across seven Raspberry Pis, distributed block, file and object storage, and a standards-based front door to the Internet with Envoy Gateway. In this part, we will stack a higher-value service on top of it: a notebook platform built on JupyterHub, where each notebook server gets its compute from a Kueue quota, its storage from a Longhorn volume, and its access through GitHub single sign-on.

I use it to run the Manim notebooks behind my [linear algebra posts]({{< relref "posts/Math Foundations for AI/Linear Algebra/_index.md" >}}), which need Manim, LaTeX and ffmpeg. The service is private to me, but it is designed the way you would run one for a team: a quota for each user, a shared pool for bursts, and sign-in through a central identity provider.

Since Part 4, the cluster has also gained a member that isn't a Pi: a Linux desktop with an NVIDIA RTX 4090 GPU. Joining it took one command, which kubeadm prints on the control plane:

```
$ kubeadm token create --print-join-command
```

Running the `kubeadm join` command it prints on the new machine made it a worker node, and it will give the notebook platform we are building an extra-large server size with the GPU.

### What we are building

* **[JupyterHub](https://jupyter.org/hub)** starts a JupyterLab server per user, as a pod in the cluster, with the Manim image and the blog notebooks.
* **[Kueue](https://kueue.sigs.k8s.io/)** is the elastic compute layer: it decides when a server may start, from a guaranteed quota per user and a shared pool that absorbs bursts.
* **[Dex](https://dexidp.io/)** handles sign-in with GitHub, for the notebooks and for every admin console, with one sign-in.
* **Longhorn** from Part 2 gives each user a 5 GiB home volume that survives restarts.
* **[nbviewer](https://github.com/jupyter/nbviewer)** publishes read-only copies of the same notebooks at [nbviewer.pradeepr.cloud](https://nbviewer.pradeepr.cloud), for anyone, with no sign-in and no kernel.

Everything this part adds is in colour with a green outline. The front door from Part 4 and its other sites are greyed out: they don't change.

![Solution architecture: notebooks with Kueue](/images/content/solution_arch_notebooks.gif)

Here is the finished platform in use: notebooks.pradeepr.cloud, a GitHub sign-in through Dex OpenID Connect provider along with a choice of notebook servers which get their compute from a Kueue quota.

<video src='/mysite/public/files/private-cloud/notebooks_demo.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

*Launch notebooks: Single signon with GitHub, and notebooks are ready to use in JupyterLab.*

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

The complete [`kueue-values.yaml`](https://github.com/Pradeep39/hugo_personalsite/blob/main/notebooks/install/kueue-values.yaml) also sets the controller's resources and turns on KueueViz (Step 7). Install Kueue with it:

```
$ helm upgrade --install kueue oci://registry.k8s.io/kueue/charts/kueue --version 0.21.0 \
    -n kueue-system --create-namespace -f kueue-values.yaml --wait
```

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

In a team setup, nobody wants to create queues by hand for every new user, so the hub does it. Three pieces work together:

1. **A small Python module, [`kueue_queues.py`](https://github.com/Pradeep39/hugo_personalsite/blob/main/notebooks/install/kueue_queues.py),** whose main function is `ensure(username)`: it creates the user's ClusterQueue and LocalQueue if they don't exist yet (an "already exists" answer is fine) and returns their names. The names come from the username, lower-cased and made DNS-safe, so `pradeep39` gets `jhub-user-pradeep39` and `user-pradeep39`. If a username has to change to fit, a short hash is added, so two users never share a queue.
2. **Two JupyterHub hooks that call it.** The *pre-spawn hook* runs every time a server is about to start: it makes sure the queues exist, then labels the server pod with its LocalQueue, which is how Kueue knows where to charge it. The *post-auth hook* runs at sign-in, so a new user's queues are ready before they press **Start**.
3. **A managed service, [`kueue-sync`](https://github.com/Pradeep39/hugo_personalsite/blob/main/notebooks/install/kueue_sync.py),** for what the hooks never see: every 15 seconds it lists the hub's users, creates missing queues (for users added in the admin panel) and removes the queues of deleted users.

All of this lives in `jupyterhub-values.yaml`, the Helm values file that installs JupyterHub in Step 4, under two keys. `hub.extraFiles` mounts the module into the hub pod, and `hub.extraConfig` adds Python to the hub's `jupyterhub_config.py`, where `c` is JupyterHub's configuration object. Registering a hook is just assigning a function to it:

```
# jupyterhub-values.yaml (excerpt)
hub:
  extraFiles:
    kueue-queues:
      mountPath: /usr/local/etc/jupyterhub/kueue/kueue_queues.py
      stringData: |
        # the source of kueue_queues.py:
        # https://github.com/Pradeep39/hugo_personalsite/blob/main/notebooks/install/kueue_queues.py
    kueue-sync:
      mountPath: /usr/local/etc/jupyterhub/kueue/kueue_sync.py
      stringData: |
        # the source of kueue_sync.py:
        # https://github.com/Pradeep39/hugo_personalsite/blob/main/notebooks/install/kueue_sync.py
  extraConfig:
    kueue: |
      import os
      import sys
      sys.path.insert(0, "/usr/local/etc/jupyterhub/kueue")
      import kueue_queues

      async def kueue_pre_spawn_hook(spawner):
          names = await kueue_queues.ensure(spawner.user.name)
          spawner.extra_labels = {**spawner.extra_labels,
                                  "kueue.x-k8s.io/queue-name": names["local_queue"]}
      c.KubeSpawner.pre_spawn_hook = kueue_pre_spawn_hook

      async def kueue_post_auth_hook(authenticator, handler, authentication):
          if authentication:
              await kueue_queues.ensure(authentication["name"])
          return authentication
      c.Authenticator.post_auth_hook = kueue_post_auth_hook

      # kueue-sync: a managed service, started by the hub inside the hub pod
      c.JupyterHub.services.append({
          "name": "kueue-sync",
          "command": ["python3", "/usr/local/etc/jupyterhub/kueue/kueue_sync.py"],
          "environment": {"PYTHONPATH": "/usr/local/etc/jupyterhub/kueue", "KUEUE_SYNC_INTERVAL": "15",
                          **{k: os.environ[k] for k in ("KUBERNETES_SERVICE_HOST", "KUBERNETES_SERVICE_PORT")}},
      })
      c.JupyterHub.load_roles.append({
          "name": "kueue-sync",
          "services": ["kueue-sync"],
          "scopes": ["list:users", "read:users:name"],
      })
```

Both hooks are `async`, and JupyterHub waits for them. If `ensure()` fails, the server doesn't start, and the error shows on the spawn page, instead of leaving a pod that no queue would ever admit. The post-auth hook must return `authentication`, or the sign-in fails.

The last two statements provision `kueue-sync`. A service with a `command` is a *managed* service: the hub starts it as a process inside its own pod when the hub starts, restarts it if it exits, and hands it an API token for the hub's REST API (`JUPYTERHUB_API_TOKEN`). The role limits that token to listing users and reading their names, which is all `kueue-sync` needs.

The hub also needs permission to create these objects. Its ServiceAccount gets a ClusterRole for `clusterqueues`, which are cluster-wide, and a Role in `jupyter-users` for `localqueues`.

One catch: `kueue-sync` runs as a JupyterHub managed service, and the hub starts managed services with a filtered environment. That drops `KUBERNETES_SERVICE_HOST` and `KUBERNETES_SERVICE_PORT`, which the Kubernetes client needs to find the API server from inside a pod, so the service definition passes those two through explicitly.
The full files are on GitHub: [`kueue_queues.py`](https://github.com/Pradeep39/hugo_personalsite/blob/main/notebooks/install/kueue_queues.py), [`kueue_sync.py`](https://github.com/Pradeep39/hugo_personalsite/blob/main/notebooks/install/kueue_sync.py) and the complete [`jupyterhub-values.yaml`](https://github.com/Pradeep39/hugo_personalsite/blob/main/notebooks/install/jupyterhub-values.yaml) with everything from Steps 3 and 4 in place. I wrote them for this setup, so treat them as an example to adapt: the namespaces, hostnames and allowed GitHub account are mine.

### Step 4: Install JupyterHub

The single-user servers use the `manimcommunity/manim` image, a 5 GiB Longhorn volume per user, and two sizes on the spawn page:

| Size | Requests | Limits | Admitted from |
|---|---|---|---|
| Standard | 1 CPU, 2 GiB | 2 CPU, 4 GiB | the user's own quota |
| Large | 2 CPU, 4 GiB | 4 CPU, 6 GiB | own quota plus 1 CPU and 2 GiB borrowed from the pool |

Kueue charges the requests, the guarantees, so the limits can be larger.

The servers are configured under the `singleuser` key of the same `jupyterhub-values.yaml` as Step 3:

```
# jupyterhub-values.yaml (excerpt)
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

A few more settings in that file make a stock image work in a separate namespace. Two of them are added to the **same `extraConfig.kueue` block as Step 3**, right after `import kueue_queues`: `KubeSpawner.namespace` puts the servers in `jupyter-users`, the only namespace Kueue manages, and because the short name `hub` doesn't resolve there, `hub_connect_url` points them at the hub's full Service name. The third goes under `hub.config`: the Manim image ships JupyterLab but not JupyterHub's single-user package, so the start script installs it into `~/.local` on the user's volume the first time. On a Pi, that first start takes about a minute, so the spawner gets more time than its default:

```
# jupyterhub-values.yaml (excerpt)
hub:
  config:
    KubeSpawner:
      http_timeout: 300
  extraConfig:
    kueue: |
      # Step 3's block: these lines go right after "import kueue_queues"
      # Notebook servers run in their own namespace, the only one Kueue manages.
      c.KubeSpawner.namespace = kueue_queues.USER_NAMESPACE
      # ...so they must reach the hub by its full Service name ("hub" only resolves in jupyterhub)
      c.KubeSpawner.hub_connect_url = "http://hub.jupyterhub.svc.cluster.local:8081"
```

Then install the chart with the values file ([the complete `jupyterhub-values.yaml`](https://github.com/Pradeep39/hugo_personalsite/blob/main/notebooks/install/jupyterhub-values.yaml)):

```
$ helm upgrade --install jupyterhub ./jupyterhub-4.4.4.tgz -n jupyterhub -f jupyterhub-values.yaml --wait
```

My blog notebooks, the ones behind my [Linear Algebra series]({{< relref "posts/Math Foundations for AI/Linear Algebra/_index.md" >}}), live in a `notebooks/` folder of the site's GitHub repository, their single source of truth. Each server's start script copies any notebook it doesn't have yet into `~/blog-notebooks`, so every user works on their own copy, and a new notebook shows up on the next start without a redeploy. In other multi-user environments, the same folder would serve as a gallery of example notebooks that every user starts from. Anyone can also read them, without a kernel, at [nbviewer.pradeepr.cloud](https://nbviewer.pradeepr.cloud) (Step 8).

### Step 5: Watch Kueue admit a server

Press **Start** and follow the pod:

```
$ kubectl -n jupyter-users get pods,workloads
```

The pod is created `SchedulingGated`, Kueue creates a Workload for it in the user's LocalQueue, and as soon as the ClusterQueue has room, Kueue admits it and removes the gate. A Large server shows the cohort at work: it is admitted with 1 CPU and 2 GiB borrowed from the shared pool.

Expect the very first start on a node to be slow: the Manim image is about 1 GB, and a Pi takes a few minutes to pull it. Later starts on the same node skip the pull.
<!-- TODO: screenshot of KueueViz showing the borrowed quota; time from Start to ready -->

### Step 6: Sign in with GitHub through Dex

GitHub sign-in means no passwords on the cluster and GitHub's two-factor authentication for free. JupyterHub could talk to GitHub directly, but a GitHub OAuth App accepts only one callback URL, and I want the same sign-in for my admin consoles too. So **Dex**, an OpenID Connect identity broker, sits in between: it is GitHub's only client, and every site on the cluster is a client of Dex with its own exact callback.

[Dex](https://dexidp.io/) is an open-source OpenID Connect provider, a CNCF project that started at CoreOS. It keeps no user accounts of its own: it hands the sign-in to a *connector*, GitHub here, but GitLab, Google, LDAP or SAML work the same way, and then issues its own standard OIDC tokens to the apps. To the apps, Dex is the identity provider, so swapping GitHub for another provider later changes only Dex's configuration. It runs as a single small pod and keeps its state in Kubernetes custom resources, so it needs no database.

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

KueueViz is Kueue's web dashboard: ClusterQueues, cohorts and workloads, updated live over websockets. It is part of the Kueue chart (`enableKueueViz: true`). KueueViz has no login of its own, so it is secured through Dex like the admin consoles: an Envoy Gateway SecurityPolicy on its route sends every request to oauth2-proxy first, and oauth2-proxy signs you in through Dex and GitHub.

**Note:** the same Dex sign-in also protects the MinIO console, the Longhorn console and the sites portal where I write this blog. One GitHub sign-in opens all of them. The sites portal keeps its own password login behind it as a second lock.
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

There is no ready-made image for the Pis. The official `jupyter/nbviewer` image is amd64-only and was last built in 2022, and the nbviewer package on PyPI dates from 2017. So an init container builds the current source in the stock Python image, once, into a volume that later restarts reuse. One trap on the way: nbviewer's `setup.py` decides which files to package before its own build step generates the CSS and JavaScript, so a single `pip install .` gives you pages without styles. Running `python setup.py build` first, as the upstream Dockerfile does, fixes it.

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

Congratulations! If you have followed along, your private cloud now runs a notebook platform on its own elastic compute, persistent storage and single sign-on, with read-only copies for everyone else: the same building blocks you would use to offer it to a team. Keep watching this space!
