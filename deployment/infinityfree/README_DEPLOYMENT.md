# InfinityFree Deployment Package

## What this package contains

This package contains the responsive frontend, camera preview, recognition UI,
manual word actions, styles, scripts, and FSL guide images. The frontend calls
the separately hosted Flask API when `static/config.js` contains its HTTPS URL.
Without that backend it can show the guide and camera preview, but cannot
recognize signs.

The full application in `m.py` is a Python/Flask application that depends on
OpenCV, MediaPipe, NumPy, and scikit-learn. InfinityFree does not run Python
applications or background services, so the recognition API and model training
cannot be deployed there without moving them to a Python-capable host.

## Files and configuration

- Upload `index.html` and the `static/` directory to the domain's `htdocs/`.
- Keep the relative `./static/...` paths and directory structure unchanged.
- Set `window.SIGNWISE_API_BASE_URL` in `static/config.js` to the backend's
  HTTPS origin before creating the upload ZIP.
- No PHP application, database, SQL schema, or `.htaccess` file is required.
- There are no hosting credentials or secrets in this package.

There is no SQL export: the project does not use a database. The trained model
belongs on the Flask host, not in the public `htdocs/` folder.

## Manual deployment checklist

1. Create or select an active domain in the InfinityFree control panel.
2. Open that domain's `htdocs/` directory in FTP or File Manager.
3. Upload `index.html` and the complete `static/` directory from this package.
   FTP is recommended; if you extract the ZIP in File Manager, verify all files
   were extracted before testing.
4. Confirm `htdocs/index.html` and `htdocs/static/guide/A.jpg` through
   `htdocs/static/guide/Z.jpg` exist.
5. Visit the site's HTTPS URL and verify the guide images and stylesheet load.
6. Confirm the configured backend URL responds at `/healthz`.
7. Allow camera permission and test recognition; both frontend and backend
   must use HTTPS.

Do not upload the Python source, model, datasets, or development files to
`htdocs/`; InfinityFree cannot run the backend.

## Settings you must provide locally

- The new or active InfinityFree domain name.
- The hosting account's File Manager or FTP login, entered only on InfinityFree.

Do not send account passwords or FTP credentials in chat.
