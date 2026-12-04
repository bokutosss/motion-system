# Signwise — FSL Fingerspelling

Signwise is a responsive web app for learning and recognizing FSL fingerspelled
letters. It includes a live camera view, a hand-sign guide, and word
transcription. In local mode, frames are processed on this computer; a
separately hosted static frontend sends frames to its configured recognition
backend.

The model recognizes letters and combines them into spelled words. It does not
recognize whole-word signs or translate sign-language grammar. Its baseline
uses the public Filipino Sign Language alphabet dataset linked below, combined
with locally recorded examples.

## Install

Use Python 3.9–3.12:

```powershell
python -m pip install -e .
```

## Start the website

```powershell
python m.py
```

The app opens at <http://127.0.0.1:5000>. Allow camera access in the browser,
then select **Start camera**.

## Improve the model with the public FSL dataset

The public [FSL Dataset on Kaggle](https://www.kaggle.com/datasets/japorton/fsl-dataset)
contains 450 images per letter and is marked CC0 / public domain. Build the
landmark cache and train the model with:

```powershell
python scripts\train_public_fsl_model.py
```

The archive is processed locally and removed afterward. Compressed landmark
features and one CC0 example image per letter are kept for training and the
in-app A–Z copy guide. Training validates on held-out source images and
combines your personal samples with the public examples. Later retraining with
`python m.py --train` reuses the saved features. You can pass `--archive` to
use an already downloaded Kaggle zip.

## Train the model

The website no longer includes controls for collecting examples or training.
Train or retrain the model from the terminal:

```powershell
python m.py --train
```

Public landmark features are stored in `fsl_alphabet_public_features.npz`, and
the trained model is stored in `fsl_alphabet_model.joblib`. Existing personal
examples in `fsl_alphabet_samples_v2.csv` are used during retraining.

## Read letters and spell words

Hold each letter sign until it is recognized. Sign consecutive letters to build
the current word, then choose **Finish word** to add it to the transcript.
Briefly remove your hand between identical consecutive letters. Use **Undo**
to remove the last character and **Clear** to reset the text.

Whole-word FSL signs need a separate labeled word dataset and are not recognized
by the alphabet model.

## Accounts and learning progress

The web app includes account registration, sign-in, profile editing, password
changes, alphabet lessons, and FSL alphabet quizzes. Local runs use
`sqlite:///signwise.db`; Render uses PostgreSQL through `DATABASE_URL`.
Passwords are hashed and account progress is scoped to the signed-in user.

Render applies checked-in Alembic migrations and seeds the initial learning
content before starting the web server. Render's Free web services do not
provide Shell access, so create the first Super Admin from an interactive local
terminal using the deployed PostgreSQL database's **External Database URL**.
In the Render Dashboard, open `signwise-db` and choose **Connect** to copy that
URL. From the project root in PowerShell, enter it without putting it in the
command history:

```powershell
$secureUrl = Read-Host "Render External Database URL" -AsSecureString
$ptr = [IntPtr]::Zero
try {
    $ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureUrl)
    $env:DATABASE_URL = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr)
    python create_super_admin.py
}
finally {
    Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
    if ($ptr -ne [IntPtr]::Zero) {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr)
    }
    $secureUrl.Dispose()
}
```

Install the project first if needed with `python -m pip install -e .`. The
standalone command uses ordinary terminal prompts rather than Click's Windows
console wrapper, requires an external PostgreSQL URL (never local SQLite), and
verifies that production migrations are current. It refuses repeat
initialization, validates the name, username, email, and password, asks for
final confirmation, and hashes the password before saving it. The URL and
password are not printed by the command. Do not paste the database URL or
password into chat or source files.

The Render Blueprint currently provisions a **free testing database**. Render
states that free Postgres expires 30 days after creation and is deleted after
the additional grace period unless upgraded. Upgrade it or migrate the data
before the deadline for long-term persistence.

Password recovery by email and uploads require external email/storage
configuration and are not enabled. Current lesson and quiz content is limited
to the existing public FSL alphabet guide; this system does not claim whole-word
recognition or provide invented FSL vocabulary.

## Options

The web server binds to `127.0.0.1` by default. Change its port or suppress
automatic browser launch with:

```powershell
python m.py --port 5050 --no-browser
```
