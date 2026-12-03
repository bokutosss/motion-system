# Flask Recognition Backend

## Status

This backend package is prepared for Render. It has not been deployed: Render
requires an account and a connected Git repository, neither of which is
available in this workspace. The project folder is not a Git repository.

## Deployment configuration

The root `render.yaml` uses the Dockerfile and starts one Gunicorn worker. The
image includes the trained model file. `GET /healthz` reports backend/model
readiness. Set `SIGNWISE_ALLOWED_ORIGIN` to the exact HTTPS origin of the
InfinityFree frontend, for example `https://your-site.infinityfreeapp.com`.

The browser assigns each tab a random session ID. The backend keeps recognition
state isolated by session and limits the free instance to one active session to
bound MediaPipe memory use. Idle state expires after 15 minutes. CORS is limited
to the configured frontend origin; CORS is not authentication.

Model collection and training endpoints are disabled by default in production.
Local CLI training remains available with `python m.py --train`. Online
collection/training requires an explicit server-side token and durable storage;
Render's free filesystem is ephemeral, so the production manifest does not
enable it.

## Host comparison

- **Render (recommended for a first backend test):** supports Flask and Docker,
  provides HTTPS, and can deploy this project's Python stack. Its free web
  service has 0.1 CPU and 512 MB RAM, spins down after 15 minutes idle, and has
  an ephemeral filesystem. The first request after idle can be slow; real-time
  MediaPipe performance on this plan is not verified. See
  [Render free services](https://render.com/docs/free),
  [compute plans](https://render.com/docs/compute-plans), and
  [Flask deployment](https://render.com/docs/deploy-flask).
- **Railway:** its free plan currently includes $1/month usage, 1 vCPU and
  0.5 GB RAM; free services sleep after 5–10 minutes without outbound activity.
  Continuous camera frames keep the service active and consume usage, so the
  free allowance may be exhausted. See
  [Railway Free plan](https://docs.railway.com/pricing/free-plan).
- **PythonAnywhere:** supports Flask/WSGI, but its free Beginner plan is limited
  to one `pythonanywhere.com` web app, restricted outbound internet, and
  100 CPU-seconds per day. That CPU allowance is unsuitable for continuous
  frame-by-frame recognition. The paid Developer plan is listed at $10/month
  with 5,000 CPU-seconds/day. See
  [PythonAnywhere pricing](https://www.pythonanywhere.com/pricing/).

For stable real-time recognition, use a paid instance with more than 512 MB
RAM and adequate CPU. The model file is about 23 MB on disk; runtime memory and
recognition latency must be measured after deployment.

## Connect the frontend

1. Deploy the static package to InfinityFree over HTTPS.
2. Deploy this project from a Git repository in Render.
3. Set `SIGNWISE_ALLOWED_ORIGIN` in Render to the exact InfinityFree origin.
4. Copy the Render service's HTTPS URL into
   `deployment/infinityfree/static/config.js`:

   ```js
   window.SIGNWISE_API_BASE_URL = "https://your-service.onrender.com";
   ```

5. Rebuild `InfinityFree-htdocs.zip`, upload its contents to `htdocs/`, and
   verify `/healthz` and the browser recognition flow.

No database is used. Do not put backend secrets in the static `config.js`.
